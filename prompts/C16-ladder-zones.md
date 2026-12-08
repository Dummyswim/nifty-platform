# C16 – Ladder zones & pivots engine (originally "GTI"; build brief for Claude in VS Code)

> **Renamed by the user (2026-12-05): "GTI" → "ladder".** Engine `pine.ladder_zones`, package
> `engines/ladder/`, strategy rows `ladder …`. Below, read `gti` as `ladder`; the evidence files now
> live at `docs/engines/ladder-evidence.md` / `ladder-notes.md` and the Pine draft at
> `reference/pine/ladder_replica_draft.pine`. Results: `docs/engines/ladder.md`.

> Hand this file to Claude in VS Code, working in `/home/balaji/projects/sunrise/nifty-platform-dev` (branch `main2`).
> Follow the repo's `AGENTS.md` (read it and `docs/STATE.md` first). This brief is written as a chunk prompt, so you can save it
> as `prompts/C16-gti-zones.md` and the normal chunk workflow applies (log deviations, update STATE, commit `C16: …` locally, never push).

## 0. Attach these alongside this brief
| File (from the Claude project files) | Why | Put it at |
|---|---|---|
| `research/gti/GTI_build_brief.md` (this file) | the spec | `prompts/C16-gti-zones.md` |
| `research/gti/GTI_reassessment.md` | scorecard: what is confirmed vs inferred, dated evidence | `docs/engines/gti-evidence.md` |
| `research/gti/GTI_reverse_engineering.md` | full notes (§3, §11–13 are the relevant parts) | `docs/engines/gti-notes.md` (reference only) |
| `research/gti/gti_replica.pine` | Pine draft, useful as a **visual** cross-check in TradingView only. **Not** an authority: its candle and signal parts are guesses | `reference/pine/gti_replica_draft.pine` |

Do **not** attach screenshots or transcripts. Everything needed from them is distilled below.

## 1. Goal and scope
Build a read-only engine **`pine.gti_zones`** (or `research.gti_zones_v1` if you prefer the research namespace: pick one and log it) that
reproduces GTI's **zone ladder** and **pivot lines**. Then test the vendor's zone trading rules with the existing strategy-test statistics.

**In scope (this chunk):** daily zone ladder, optional 4H and weekly ladders, daily and weekly pivot lines, zone-touch events, a strategy-test entry
rule, unit tests, and a parity test against the dated measurements in §6.
**Out of scope (later chunks, inferred formulas):** blue/black/yellow candles (volume delta), bubbles, GHST_* signals, money-flow lines, Shark
Hunting/GEX. Leave a `TODO(C17)` note only.

## 2. Formulas

### 2.1 Zone ladder – CONFIRMED (open-source "Ghost Zones GTI – ADSZ" script + 10 dated screenshot checks)
For the zone timeframe Z ∈ {D (default), 4H, W}:
```
A      = open of the current Z bar (D: the session's 09:15 open)
ATR    = ATR(n) of COMPLETED Z bars (exclude the current bar)      # D: n=20 · W: n=5 · 4H: n=20 (assumed)
sigma  = slope × ATR                                                # D: 0.69 · W: 0.68 · 4H: 0.69 (assumed)
phi    = 1.618

weak_c   = sigma / (2*sqrt(2))      weak_w   = sigma / (4*phi)      # "Supply Zone" / "Demand Zone"
strong_c = sigma                    strong_w = sigma / 4            # "Supply Target Zone" / "Demand Target Zone"

Supply Zone         = [A + weak_c   − weak_w/2,   A + weak_c   + weak_w/2]
Demand Zone         = [A − weak_c   − weak_w/2,   A − weak_c   + weak_w/2]
Supply Target Zone  = [A + strong_c − strong_w/2, A + strong_c + strong_w/2]
Demand Target Zone  = [A − strong_c − strong_w/2, A − strong_c + strong_w/2]
```
- Zones are fixed for the whole Z bar (non-repainting) and are created on the **first bar of the Z bar**. The anchor is the 09:15 open,
  **not** 09:20 and not the first-5-minute candle (checked: on 28 Oct the 09:20 price is 102 pts off and the open is 0.7 pts off).
- **INFERRED / to settle:** whether ATR is Wilder (RMA) or SMA of True Range. Implement both behind a param `atr_method: "rma" | "sma"`, default `"rma"`,
  and let the parity test (§6) choose. The 4H slope and length are assumed equal to daily.
- 4H buckets on NSE: 09:15–13:15 and 13:15–15:30 (seen: the 4H ladder re-draws at 13:15).
- Units: everything in index points (`_pts`). Use `ctx.htf(bar, "1d")` or `ctx.prior_day` for completed daily bars. **No lookahead.**

### 2.2 Pivot lines – CONFIRMED (daily) / INFERRED (weekly)
- Teal "Daily POC" = previous session's (H + L + C) / 3. Check: 1 Oct line 22674.6 vs 30 Sep pivot 22675.0.
- Gold "Weekly POC" = previous week's (H + L + C) / 3 (inferred from the script docs, unchecked). Vendor reading: above = bullish bias, below = bearish, it acts as a magnet.

### 2.3 Not part of the formula (documented to avoid detours)
- The zones **do not use India VIX** (checked). The VIX table is just a range forecast: daily ±VIX/√252, hourly = daily/2.5. That's optional and a panel only.
- They are not classic, Fibonacci or Camarilla pivots, not the previous day's range, and not days-to-expiry. All were ruled out.

## 3. Data inputs (Kite, read-only)
| Input | Source | Notes |
|---|---|---|
| NIFTY 50 index 1m bars | existing collector / `bars` table | gives 09:15 open, session H/L/C |
| Daily bars for ATR(20) | resample stored 1m bars (`ctx.htf` "1d"), or Kite historical daily for warm-up | needs ≥ 21 completed sessions before the first zone; set `warmup_bars` accordingly or emit `n/a` |
| Weekly bars | resample daily | for W zones and the weekly pivot |
| NIFTY futures 1m volume | **not needed for this chunk** | C17 (candles and bubbles) will use `ctx.proxy_volume` |
Open definition: use the first 1m bar's `open` of the session. If Kite's 09:15 open differs from NSE's official open, log it under Facts. On 6 Nov
the zone centre was 19 pts off the Kite open, which is the one unexplained day.

## 4. Where it fits in the platform
- Engine package `backend/src/nifty/engines/gti/` (`__init__.py`, `engine.py`, `params.py`, `zones.py`), mirroring `engines/balu/`.
  Implement the `Engine` protocol in `engines/base.py` (`on_bar`, `on_provisional`, `snapshot`/`restore`, `panel`) and register it with
  `register_engine(..., ready=True)` in `load_builtin_engines()`.
- Pure math in `zones.py` (no I/O): `zone_ladder(open_pts, atr_pts, slope) -> dict[str, tuple[float, float]]`, `pivot(h, l, c)`.
  Reuse ATR/RMA helpers from `engines/pinekit/indicators.py` if they exist. Don't duplicate them.
- Plots / overlay: 4 boxes per Z bar (Overlay contract in `docs/spec/01-contracts.md`), labels `D Supply Zone` and so on. Two step lines for pivots.
- Events (EngineEvent): `zone_touch` with `zone`, `side`, `first_touch: bool`, plus `zone_close_beyond` (3m close beyond the far edge). Signal at bar close.
- Panel: today's 4 zones, σ, ATR, anchor, and the weekly/daily pivot.
- Strategy test: add a strategy id `gti_zone_first_touch` to `analytics/strategy_test.py` that reuses its existing statistics, cost handling, random-entry
  twin and month table.

## 5. Backtest rules (vendor rules, STATED – test them, don't trust them)
Chart timeframe **3m**. Entry at the **next bar's open** after the signal bar closes (`docs/spec/03-execution.md`).
- **Long:** first touch of the Demand Zone today (bar low ≤ zone top) and the bar closes back inside or above the zone. Mirror for **short** at Supply.
- **One zone works once.** Each of the 4 zones can trigger at most one trade per day. No re-entry.
- **Stop:** a 3m candle **closes** beyond the zone's far edge (Demand: close < zone bottom; Supply: close > zone top). Exit at the next bar's open.
  Also record the initial risk R = entry − far edge (long), for R accounting.
- **Target:** 1 : 1.7 (entry + 1.7R). Run a second variant with the target at the next zone (Demand → open A, or → Supply Zone) for comparison.
- **Flat** by the session's last bar.
- **Cost:** 3 index points round-trip per trade (`cost_pts=3.0`), the same as the NVS/Balu tests.
- **Comparison:** report expectancy in points and in R next to Balaji's benchmark (**+1.5R after 3-pt cost**). Run the existing random-entry
  twin with the same exits. Use the existing `evaluate`/`verdict` (≥ 60 sessions, dev/val/eval split). "Edge not established" is a valid result.
- Variants worth one row each: D zones only; D + 4H; skip the first 5 minutes (entries from 09:20); Supply/Demand only vs Targets only.

## 6. Test cases (parity with dated screenshot measurements, ±4 pts)
Measured box edges from TradingView screenshots (pixel-interpolated, about ±3 pts). Use them as a **parity fixture**:

| Date | Open (known) | Supply | Demand | Supply Target | Demand Target | Implied ATR(20) |
|---|---|---|---|---|---|---|
| 2026-09-22 | ~23455 | 23490.0–23511.0 | 23396.6–23416.7 | ≥23569 (cut) | 23305.6–23338.3 | ~193 |
| 2026-09-24 | ~23221 | 23258.0–23277.7 | 23164.9–23184.9 | 23335.6–23368.0 | 23094–23107.5 | ~189 |
| 2026-09-29 | 22732.45 | 22771.7–22794.8 | 22672.4–22693.9 | 22856.7–22891.7 | 22574.7–22608.8 | ~207 |
| 2026-09-30 | 22665.00 | 22704–22726 | 22604–22626 | 22788–22823 | 22514–22542 | ~205 |
| 2026-10-01 | n/a | 22581–22603 | 22479–22501 | 22667–22702 | 22381–22416 | ~208 |
| 2026-10-23 | 22742.2 (Kite) | 22792.6–22820.6 | 22665.6–22691.4 | 22901.3–22946.5 | 22537.5–22583.8 | ~262 |
| 2026-10-28 | 22678.0 (Kite) | 22729–22758.5 | 22596.8–22624.9 | – | 22513 (top) | ~273 |
| 2026-11-03 | 23582.25 (Kite) | 23631.9–23662.5 | 23494.4–23524.4 | ≥23755.6 | 23358.8–23408.8 | ~284 |
| 2026-11-06 | 24518.2 (Kite) | 24593.8–24625.9 | 24449.3–24481.4 | 24715–24765.6 | ≤24360.6 (top) | ~297 (centre 19 pts off: known outlier, exclude from pass/fail) |

Tests to write:
1. **Unit (pure math):** `zone_ladder(A=22732.45, atr=207.0, slope=0.69)` reproduces the 29 Sep row within ±4 pts. Check the ratios too:
   Supply inner/outer = 0.64 ± 0.03, Target inner/outer = 2.0/2.6 ± 0.05 relative to the Supply outer edge.
2. **ATR method:** with real Kite daily candles (Sep–Nov 2026), compute ATR(20) for each date under `rma` and `sma`. Keep the one whose ladder hits
   the table best (report max abs error per date). If neither fits within ±6 pts, mark the ATR variant UNKNOWN and ASK.
3. **No lookahead:** zones for day d are unchanged when bars after 09:15 on day d are removed.
4. **Engine:** snapshot/restore round-trip; one ladder per session; 4H ladder re-draws at 13:15.
5. **Strategy:** a synthetic session where price touches Demand, then rallies 1.7R, gives exactly one trade net of 3 pts. A second touch of the same zone gives no trade.
No network in tests. Put Kite-derived numbers in a fixture file.

## 7. Acceptance
`make check` green; `make test T=…gti…` green; strategy-test report produced for ≥ 60 sessions (or flagged `insufficient sessions`);
`docs/STATE.md` updated with interfaces and deviations; local commit `C16: GTI zones & pivots`.

## 8. Open questions (ASK or log)
1. ATR averaging (RMA vs SMA) and whether the current day is excluded. Settle with test 2.
2. The 4H slope and length (assumed same as daily).
3. Kite open vs NSE official open (the 6 Nov outlier).
4. Is the weekly pivot "gold line" really (H+L+C)/3 of last week? Check one week by hand.
5. For C17: the candle colours use **volume delta, 4 conditions** (stated by the vendor), and bubbles are volume z-score spikes (inferred). Both need NIFTY
   **futures** volume via `ctx.proxy_volume`. The thresholds are unknown.

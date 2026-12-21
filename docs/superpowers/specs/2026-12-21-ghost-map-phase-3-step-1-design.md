# Ghost Map Phase 3, step 1: open interest, option volatility, moon calendar

**Source:** `GHOST_MAP_BUILD_BRIEF.md` A.6 row 3, S-07, T-10, T-11, A7 `c_oi`, P-07, K-01..K-04.
**Status:** approved in principle 2026-12-21 (two-step plan; this is step 1). Step 2 (heavyweight stocks: X-10,
H-01, constituent data) needs the user's separate OK and is not part of this design.

## Why
Finish the GTI rule set so every rule can be switched on and measured, without changing what Ghost Map does
today. The user is a newbie trader: nothing here claims an edge. With 16 tick sessions most of these rules
cannot be judged yet; the real test is about March 2027 (around 60 tick sessions).

## Goals
- T-10 real flag, T-11 fake flag, `c_oi` score item, S-07 breakout day, each behind its own switch, all OFF.
- K-01..K-04 moon-calendar bias, used only to break ties between equal-score candidates (P-07), OFF.
- Defaults give exactly today's output (`test_golden.py` stays unchanged; engine version 3 → 4).
- Strategy test rows for the new switches, descriptive on the tick sessions.

## Non-goals
- Heavyweight stocks (X-10, H-01) and any new data collection: step 2.
- Downloading historical futures OI (dropped, see Approaches).
- Live (streaming chart) feeds of OI / IV: batch runs only in step 1; live shows n/a.

## Anti-goals
- No guessed OI or IV: a minute without data is n/a, and a rule that needs it does not fire.
- The calendar is never a trigger and never a score item.
- No changes to `pine.ladder_zones`, `pine.flow_candles`, `pine.zone_reader`, `research.scalp_map` or `gti.*`.

## Data
- **Futures OI per minute:** the last `oi` of the front-month NIFTY future's ticks in each minute (same contract
  roll as the futures flow). New `db.fut_oi.fut_oi_for(conn, ins, bars, cal, roll) -> dict[datetime, float]`.
- **ATM IV per minute:** from the existing market-context code (`db.context.load_day` + `context.series`), the
  nearest-expiry ATM IV per minute. New loader `db.fut_oi.atm_iv_for(...) -> dict[datetime, float]` (name the
  builder's call).
- **Plumbing (shared code, additive, optional, default None):** `EngineContext(..., fut_oi_1m=, atm_iv_1m=)`
  with `ctx.oi(bar)` (OI at the bar's last minute) and `ctx.atm_iv(bar)`; the same two keywords on
  `run_batch` / `run_with_restart`; filled in the CLI backtest, the worker handler and `run_ghost_map`.
- **Moon:** computed, no data and no new dependency: a truncated published lunar / solar position series
  (Meeus, *Astronomical Algorithms*, ch. 25 and 47), Lahiri ayanamsa for sidereal longitude. Accuracy needed:
  the day. Labelled `computed` and "our definition" in the panel.

## Rules (brief formulas; [G] numbers are ours)
- **`c_oi` (`oi_score`):** ΔOI over the last `oi_bars` (5) chart bars > 0 and the close moved the trade's way over
  the same bars (a build-up in that direction) → +1 confirmation item "oi".
- **T-10 (`use_t10`):** a flag (pole ≥ 3 bars and ≥ 1.5·ATR, flag ≤ 8 bars retracing ≤ 50 %) breaks in the pole's
  direction with ΔOI(pole + flag) > 0 and structure == d → REAL: veto BREAK entries that way on that bar
  ("T-10 real flag, no chase"); then at break + d·3·risk_f (risk_f = |break − flag extreme|) a reversal (BE/SE or
  read == −d) gives a FADE signal against d: stop order at the reversal bar's far end, stop `sl_buf`
  beyond its other end, target the next zone.
- **T-11 (`use_t11`):** a flag breaks up with ΔOI(pole + flag) < 0 → short (stop order at the bar's low) when a
  bar closes back inside the flag; stop `sl_buf` above the break high; target the next-next zone below (the
  brief's "below session POC" variant only when a profile exists). Up-breaks only, as written (kept [G]).
- **S-07 (`use_s07`):** breakout day = compression (S-03, or S-06 tight when `vp_comp`) and today's opening ATM
  IV at or under the 20th percentile of the last `iv_hist` (60) sessions → counts as compression for the phase
  and P-05; n/a before `iv_min` (60) sessions. Opening IV = mean ATM IV 09:15–09:30.
- **Calendar (`cal_on`):** `cal_bias` from K-01 (Moon sidereal longitude in [300°, 360°) and close above
  1.01 × the 20-session low → −1), K-02 (a Panchak window that closed at or above its start → −1 on the next
  Amavasya ±1 session), K-04 (a higher high within 3 sessions after Purnima → −1). K-03 (Amavasya within 10 days
  before Panchak) only adds a panel note "confusing day". Use: when two clean candidates in opposite directions
  have equal scores, place the one matching `cal_bias`; otherwise unchanged.

## Outputs
Panel rows when switched on: "Futures OI (5 bars)", "ATM IV (open, percentile)", "Moon (computed)". No-trade
reason "T-10 real flag, no chase"; score item "oi"; setups "T-10", "T-11". Version "4".

## Approaches
1. **Tick data now, rules off, calendar computed (chosen).** Everything is testable on the 16 tick sessions and
   grows as ticks accumulate; no new dependency.
2. **Also download historical futures OI from Kite (dropped).** Kite keeps only live contracts, so for the last
   ~2 months the front month is already expired; the download would give mostly far-month OI, which behaves
   differently, and it needs a new table. Little gain.
3. **Wait for March 2027 and build then (not chosen).** Nothing to learn earlier, and the rules would not be
   ready to measure when the data is.

## Left to the builder (log each as a ruling)
Flag geometry source (reuse `gti.patterns.Flags` marks read-only or a ghost_map-local detector), ΔOI windows at
bar edges, OI and IV loader names, ephemeris truncation, tie-break order, panel wording, test fixtures.

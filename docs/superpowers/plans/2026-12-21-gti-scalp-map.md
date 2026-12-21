# GTI step 2: scalp_map + `strategy-test --scalp-map` Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** GTI rules in `research.scalp_map`, each behind a switch that is off by default, plus a strategy-test mode that scores scalp_map's own trades at defaults and per switch set.

**Architecture:** New pure helpers go to the shared `nifty.engines.gti` module (`zones.py`, `score.py`). scalp_map's core (`scalp_map/core.py`) gains a daily + weekly ladder tracker, gates, stop-order entries for three new setups and two new exits. The engine wrapper exposes the settings. Strategy test: one new runner function and one renderer (additions only) plus a CLI flag.

**Tech Stack:** Python 3.12, pydantic, pytest, ruff, mypy. Verify only with `make test T=…` and `make check`.

**Spec:** `docs/superpowers/specs/2026-12-21-gti-enhancements-design.md` (sections 5.0, 5.2, 5.5, 6). Formulas: `GTI_EXECUTION_FORMULAS.md` (A4, A6, A7, B-01, B-02, B-08, C-06, C-09, S-03, T-08, T-09, X-01, X-02, R-01, R-09).

## Global Constraints
- All new switches are off by default. At defaults, scalp_map output (plots, events, overlays, trades, panel) is byte-identical to today's.
- Unchanged: `max_trades` 4, both sides, entry window 09:30–14:30, floor-lock-trail, `max_risk_pts` 25.
- New stop cap `sl_max_opt` 20 premium points via `delta` 0.5 (R-01). At defaults it never binds (25 × 0.5 = 12.5).
- No lookahead: everything is decided at a bar's close. Entries fill on later bars: at the next open (today's setup) or on a stop trigger (new setups).
- The live collector must never crash because of this engine (the existing first-error switch-off stays).
- No hard-coded thresholds: every number is a Params field with a [S]/[I]/[G] fidelity tag and [PROVISIONAL] in its title.
- No edge claims in docs. Proxy-colour and real-flow results are reported separately.
- Never invent prices or tick sizes: the X-01 trigger pad is a setting (0.05, the NIFTY tick in the index's own data).

## Review Focus
1. Defaults-unchanged: a golden hash pinned before any code change must still match (Task 1). Any new key in a default payload breaks it.
2. Unknown inputs: golden line unknown (first, partial week), weekly / daily ATR still warming up, no flow and proxy off. Expected: the rule using them is skipped, never a crash or a NaN in an event payload.
3. Stop orders across a session boundary, or still waiting at their expiry. Expected: dropped with a "NO ENTRY" alert, never filled the next day.
4. Snapshot / restore mid-stop-order and mid-C-09 sequence. Expected: restart equals batch, with every switch on.
5. Strategy test with a switch set that names an unknown setting. Expected: a clear error before any run (pydantic `extra="forbid"`).

---

### Task 1: Pin today's output

**Files:**
- Test: `backend/tests/test_scalp_map.py` (append)
- Create: `backend/tests/scalp_map_golden_v1.json`

- [ ] **Step 1:** Add `test_defaults_reproduce_v1`. It runs `run_batch(EID, {}, bars, "3m", …)` on `walk(DAYS30)`, where `DAYS30` = 30 weekdays from 2026-10-05, once with flow and once without. It builds the canonical JSON of `{plots, events, overlays, trades, panel}` (each event/trade/overlay `model_dump(mode="json")`, `sort_keys=True`). It compares `sha256` and the counts (`trades`, `events`, `overlays`) with the golden file, and writes the file when `SM_WRITE_GOLDEN=1`.
- [ ] **Step 2:** Run with `SM_WRITE_GOLDEN=1`, then without. Expected: PASS. Commit with Task 2.

### Task 2: Shared helpers `gti/zones.py` and `gti/score.py`

**Files:** Create `backend/src/nifty/engines/gti/zones.py` and `backend/src/nifty/engines/gti/score.py`. Test: `backend/tests/unit/engines/gti/test_zones.py`.

**Interfaces (produced):**
- `golden_side(c: float, g: float, eps: float) -> int`: +1 / −1 / 0; 0 when `g` is NaN.
- `magnet(c: float, g: float, atr_d: float) -> float`: `(c − g) / atr_d`; NaN when either is unknown or `atr_d ≤ 0`.
- `Overlap(buy_tf, buy_zone, sell_tf, sell_zone, bot, top)` dataclass. `compression(sets: dict[str, dict[str, tuple[float, float]]]) -> Overlap | None`: the cross-timeframe pair (demand / demand_target of one timeframe against supply / supply_target of another) with the largest overlap ≥ 0.
- `next_up(levels: Iterable[float], px: float) -> float` and `next_down(...)`: NaN when there is none.
- `ZoneTrack(d_atr_len, d_slope, w_atr_len, w_slope, method, vp_bin_pts)`:
  - `step(day: str, o, h, lo, c, vol: float | None) -> None`, with `day` an ISO date.
  - Attributes `day_zones`, `week_zones` (dict or None), `atr_d` (NaN while warming up).
  - `golden(src: "week_open" | "fut_vwap_week" | "vp_poc_week") -> float`.
  - `state() -> dict`, `load(dict)`; the state is JSON-safe.
  - Daily ATR = `ZoneAtr` over completed sessions; weekly ATR = `ZoneAtr` over completed ISO weeks. Zones = `zone_ladder(period open, atr, slope)` at each period's first bar.
  - The first week seen is partial: no week open, no VWAP/POC, and it does not feed the weekly ATR.
  - VWAP / POC use index hlc3 weighted by `vol`, with POC bins of `vp_bin_pts`. They are NaN when the week has no volume. Labelled proxy in docs.
- `score.py`:
  - `ITEMS = ("zone", "golden", "structure", "institutional", "pattern")`.
  - `confirmations(d: int, *, zone: bool, golden: int | None, structure: int, colors: Sequence[int], pattern: int) -> list[str]`: the names that point to `d`. `golden=None` means not counted; `colors` is recent codes, BUY toward +1 and SELL toward −1.

- [ ] **Step 1:** Write tests:
  - `golden_side` (+, −, inside eps, NaN).
  - `magnet` (value; NaN).
  - `compression`: same-TF overlap ignored, cross-TF overlap found with its bounds, none when apart.
  - `next_up` / `next_down`.
  - `ZoneTrack` on hand-made days:
    - zones appear after `d_atr_len` completed sessions;
    - the week open is NaN in the first (partial) week and equals the Monday open in the next week;
    - VWAP / POC exact values on two bars;
    - `state` / `load` round-trip through `json` mid-week equals an uninterrupted run.
  - `confirmations`: counts each item, ignores golden when None.
- [ ] **Step 2:** `make test T=tests/unit/engines/gti/test_zones.py`. Expected: FAIL (import).
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Same command. Expected: PASS. Commit `GTI: shared zones/golden/score helpers; scalp_map golden pinned`.

### Task 3: scalp_map gates (zones, golden, magnet, colour rule, proxy colour, score, option-stop cap)

**Files:** Modify `scalp_map/core.py`, `scalp_map/engine.py`. Test: `backend/tests/test_scalp_map.py`.

**Params (core `Params` and `ScalpMapParams`, same names):**
- Ladder: `d_atr_len` 20, `d_slope` 0.69, `w_atr_len` 5, `w_slope` 0.68, `atr_method` "rma", `vp_bin_pts` 5.0.
- Golden line: `golden_mode` "off" | "veto" | "score" (off), `golden_src` "week_open" (or "fut_vwap_week" / "vp_poc_week"), `golden_eps_atr` 0.05, `k_mag` 0.0 (0 = off; GTI 1.5 [G]).
- Colour: `color_rule` "agree" | "actor" (agree), `proxy_colors` False, `proxy_size` 1.5, `proxy_yellow` 2.0, `proxy_yellow_bf` 0.3.
- Score: `use_score` False, `min_conf` 3.
- Option-stop cap: `sl_max_opt` 20.0, `delta` 0.5.

**Behaviour:**
- `ZoneTrack` steps every bar (vol = buy + sell when there is flow). Its state lives in `s["zt"]`.
- Colour code: `agree` = today's `candle_color`; `actor` = `zone_reader.rules.base_color(zd, zv, z_k)` (None → NaN). With no flow and `proxy_colors` on, the code is `gti.candles.proxy_color(…, med_r20)`. The last 3 codes are kept in `s["codes"]`.
- Reaction setup, after the both-sides check:
  - (a) Without `use_score`: today's against-trend and flow-against vetoes.
  - (b) `golden_mode == "veto"` with a known golden line: long needs side ≥ 0, short side ≤ 0. Otherwise NO TRADE "wrong side of the golden line (G …)", tag `golden`.
  - (c) `k_mag > 0` with a known magnet: when `|dG| ≥ k_mag`, veto trades in direction `sign(dG)`. Tag `magnet`.
  - (d) `use_score`: build the items (`zone` = at a marked level/zone on that side or touching a ladder zone of that side; `golden` only in score mode; `structure` = `st.trend`; `pattern` = `d` when this bar swept toward `d`). If `score < min_conf`: NO TRADE "k of min_conf confirmations: missing …", tag `score`.
  - (e) Risk: today's `max_risk_pts`, then `risk·delta > sl_max_opt` → NO TRADE tag `option stop`.
- The signal payload gains `score` and `items` only when `use_score` is on.
- Panel: a "GTI" row (golden line, side, score) only when a GTI switch is on.
- Versions: engine `version = "2"`, core `SNAPSHOT_VERSION = 2`, engine `warmup_sessions = 60`.

- [ ] **Step 1:** Write tests:
  - `test_golden_veto_blocks_a_long_below_the_line`: reaction-setup fixture; seed `s["zt"]` via a helper so the golden line sits above the close. Expect a `no_trade` with tag `golden`, and that `golden_mode="off"` still signals.
  - `test_magnet_vetoes_away_from_the_line`.
  - `test_score_mode_turns_vetoes_into_items`: the against-trend case signals when the score is ≥ `min_conf`, and gives NO TRADE tag `score` when it is lower.
  - `test_option_stop_cap`: `delta=1.0`, `sl_max_opt=20`, a 22-pt risk → tag `option stop`.
  - `test_actor_colour_and_proxy_colour`: unit cases on code selection.
  - `test_defaults_reproduce_v1` stays green.
- [ ] **Step 2:** Run. Expected: FAIL on the new tests.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** `make test T=tests/test_scalp_map.py`. Expected: PASS, golden included. Commit `GTI: scalp_map golden line, magnet, score, colour rule, option stop cap`.

### Task 4: Stop-order entries and the three new setups

**Params:**
- `stop_ttl` 3.
- C-09: `setup_c09` False, `c09_strong_bf` 0.6, `c09_strong_atr` 1.2, `c09_weak_ratio` 0.5, `c09_bars` 3, `c09_sl_opt` 7.0, `near_atr` 0.5.
- T-09: `setup_trap2` False, `trap_bars` 20, `eps_atr` 0.05.
- X-01/X-02: `setup_first` False, `first_until` "11:15", `trigger_pad_pts` 0.05.

**Behaviour:**
- **Pending stop order:** `s["pending"] = {side, t, stop, trigger, ttl, until, setup}`.
  - `_manage` walks the 1m subs. On the first sub whose high (long) / low (short) reaches the trigger, it fills at `max(open, trigger)` (long; short mirror). The trade starts there: `min = sub end − 1`, `t` = this chart bar. On the fill sub only the through-the-stop check applies, conservatively.
  - The order expires after `ttl` chart bars, or past `until`. Expiry, and a session change, emit `alert kind=skip "NO ENTRY"` with the reason.
  - While an order waits, `_setup` shows "WAIT" (action code 4) and creates nothing new.
  - Market pendings (today's setup) are unchanged.
- **C-09** (strong → weak → failed break), one candidate at a time:
  - Strong bar: `bf ≥ c09_strong_bf`, range ≥ `c09_strong_atr·atr`, direction `ds`.
  - The next bar is weak (range ≤ `c09_weak_ratio·R_s`), else the candidate is dropped.
  - Within `c09_bars` bars after the weak bar, a bar that breaks the weak bar in direction `ds` arms a stop order the other way at the weak bar's far end.
  - Stop = the extreme since the strong bar ∓ `stop_buf_pts`.
  - Needs that extreme within `near_atr·atr` of a ladder zone edge on that side, the previous day's high/low, or the last swing.
  - Rejected when the risk exceeds `c09_sl_opt/delta`.
  - In the entry window, with the same idle gates.
- **T-09:** `gti.patterns.DoubleTrap(trap_bars)` per session.
  - Levels: ladder demand / demand_target bottoms and the previous day's low; supply / supply_target tops and the previous day's high.
  - On a mark with direction `d`: the trigger is this bar's high (`d`=+1) or low; stop = the opposite extreme ∓ `stop_buf_pts`.
- **X-01/X-02:** only on the session's first bar, ignoring `entry_from`, `min_range30` and the idle time gate.
  - Needs: compression with the close inside the overlap ± `near_atr·atr`; golden side +1 with code BUY (long), or −1 with SELL (short).
  - Trigger: high + `trigger_pad_pts` (long) or low − pad (short); `until` = `first_until`.
  - Stop: long `max(overlap sell-zone bottom − stop_buf_pts, trigger − max_risk_pts)`; short mirror with the overlap buy-zone top.
- **All new setups** pass gates (b)–(e) of Task 3, and the score treats `pattern` as `d`.
  - Signal payload: today's keys plus `setup`, `trigger`.
  - No-trade overlay id: `nt:<setup>:<t>`.
  - All new setups keep the floor-lock-trail exits and the daily counters.

- [ ] **Step 1:** Write tests:
  - `test_stop_order_fills_on_trigger_and_expires`: a hand-made pending with a trigger above the next bars expires after 3 bars with NO ENTRY. Another fills at `max(open, trigger)` on the 1m sub that reaches it.
  - `test_c09_strong_weak_failed_break_arms_a_buy_stop`.
  - `test_c09_needs_a_weak_bar_and_support`.
  - `test_double_trap_arms_a_stop_against_the_second_sweep`.
  - `test_first_candle_breakout_needs_compression_side_and_colour`.
  - `test_pending_stop_dropped_at_session_end`.
  - `test_new_setups_off_by_default` (the golden test covers it).
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** `make test T=tests/test_scalp_map.py`. Expected: PASS. Commit `GTI: scalp_map stop-order setups C-09, T-09, X-01/X-02`.

### Task 5: Exits C-06 (unstructured) and T-08 (stall)

**Params:** `exit_unstructured` False, `exit_stall` False, `money_bf` 0.6, `equal_body` 0.1.

**Behaviour:** At a bar's close with a trade open and `side·(c − entry) > 0`, an exit is due when either holds:
- `exit_unstructured` and the bar is not structured. Structured = `gti_shape(…)` is not None (`ShapeParams()` defaults; med range of 20 bars before; zv or NaN; directions of the 3 bars before), or `bf ≥ money_bf`.
- `exit_stall` and `stall_kind(last 5 OHLC, equal_body)` is not None.

The exit is recorded in `s["exit_next"]`, and the next bar closes the trade at its first 1m open with reason `UNSTRUCTURED` / `STALL`. `EXIT_TEXT` gains both.

- [ ] **Step 1:** Write tests:
  - `test_unstructured_candle_books_a_winner_at_the_next_open`: a trade in profit, then a 0.5-body bar with equal wicks; it exits at the next open with reason UNSTRUCTURED. The same bar while at a loss does not exit.
  - `test_stall_exit_on_inside_bar_in_profit`.
- [ ] **Step 2:** Run. Expected: FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run. Expected: PASS. Commit with Task 6.

### Task 6: Engine-level checks with every switch on

- [ ] **Step 1:** Write tests on `walk(DAYS30)` with flow and `ALL_ON` (`golden_mode="score"`, `use_score`, `k_mag` 1.5, `color_rule="actor"`, `proxy_colors`, all three setups, both exits):
  - `test_all_switches_batch_equals_incremental_and_restart`: cuts at 3, 126, 2000, 5000 (mid-week, mid-order).
  - `test_all_switches_no_lookahead`: a prefix run equals the full run's prefix.
  - `test_all_switches_run_without_flow` (no error row).
  - `test_new_trades_whole`: exit reasons are within the extended set; every new-setup trade has a matching signal with `setup`.
  - `test_unknown_switch_rejected`: `ScalpMapParams.model_validate({"setup_x": True})` raises.
- [ ] **Step 2:** Run. Expected: PASS (or fix the code, never the test). Commit `GTI: scalp_map exits C-06/T-08; engine checks with all switches`.

### Task 7: `strategy-test --scalp-map`

**Files:**
- Modify `backend/src/nifty/db/strategy_test.py` (add `run_scalp_map`).
- Modify `backend/src/nifty/analytics/strategy_test.py` (add `scalp_map_trades`, `render_scalp_map_markdown`).
- Modify `backend/src/nifty/cli.py`.
- Test: `backend/tests/unit/analytics/test_scalp_map_strategy.py` (or the existing analytics test dir).

**Interfaces:**
- `parse_set(text: str) -> tuple[str, dict[str, Any]]`: `"name:k=v,k=v"` or `"k=v,…"` (name = the text). Values are JSON-parsed, falling back to str (e.g. `golden_mode=veto,use_score=true`).
- `scalp_map_trades(trades, events, cost) -> list[TradeRecord]`: each trade recosted at a flat `cost`, with `r = net / risk`. Risk = `|entry − signal stop|` from the signal event at `signal_bar_start`. Flags `risk_pts=…` and `setup=…`.
- `run_scalp_map(conn, symbol, cost, sets: list[tuple[str, dict]], tf="3m", seed=7) -> dict`:
  - Defaults first, then each set.
  - Two rows per set:
    - "price only (proxy)": all sessions, no flow.
    - "futures flow": only the sessions that have flow, with `fut_flow_1m`. The row says "N sessions".
  - Random twin = `random_expectancies` with `simulate(…, "hold", …, r.bars_held)`, as NVS's own exits.
  - Each row gets `judge(…)` and `scorecard(…, zone_gate=None)`.
- CLI: `--scalp-map` and `--set` (repeatable).

- [ ] **Step 1:** Write tests:
  - `parse_set` cases.
  - `scalp_map_trades` recosts and computes R from the signal stop.
  - `render_scalp_map_markdown` on a fake result shows both rows, the "N sessions" note and the verdict labels.
  - No DB in tests.
- [ ] **Step 2:** FAIL, then implement, then PASS.
- [ ] **Step 3:** Run it once on the dev DB: `nifty strategy-test --scalp-map --set "golden veto:golden_mode=veto" --set "score:use_score=true,golden_mode=score,proxy_colors=true" --set "gti setups:setup_c09=true,setup_trap2=true,setup_first=true,proxy_colors=true" --set "gti exits:exit_unstructured=true,exit_stall=true" --out ../docs/research/gti-scalp-map-strategy-test.md`. Expected: a report written. Commit `GTI: strategy-test --scalp-map`.

### Task 8: Docs, STATE, check, commit
- [ ] Add a "GTI rules (version 2)" table to `docs/engines/scalp-map.md` (or its existing doc): each switch, default, rule code, fidelity, behaviour.
- [ ] `docs/STATE.md`: a GTI-2 row, Interfaces (`gti.zones`, `gti.score`, `run_scalp_map`), Deviations (the rulings), and Open issues (the report summary).
- [ ] `make check`. Expected: all green. Commit `GTI: scalp_map docs and STATE`.

## Rulings made while planning (spec silent or ambiguous)
- Hard gates stay hard in score mode: time, counts, quiet market, both sides, candle too big, option stop, no room. Only against-trend and flow-against become items (spec: "existing vetoes become score items/reasons"); room and stop are plan/risk rules (R-01, R-03).
- New setups exit by today's floor-lock-trail, not the GTI targets (spec: floor-lock-trail unchanged); the next-zone and 2R targets are not used.
- X-02 stop mirrors X-01 (the overlap buy-zone top + buffer, capped at 25) instead of a bare entry + 25.
- C-09 arms the stop order at the close of the bar that breaks the weak bar; "trades through the other end" is the stop fill.
- Compression "price within the overlap ± 0.5·ATR" uses the chart ATR.
- C-06 "no new BREAK entries for 3 bars" is not built: scalp_map's setups are not break entries.
- `warmup_sessions = 60` (the daily ATR needs 20 completed sessions). At defaults this only means more live history, and today's indicators are converged well before that.
- Candle-shape thresholds for C-06 use `gti.candles.ShapeParams()` defaults; only `money_bf` is a scalp_map setting.

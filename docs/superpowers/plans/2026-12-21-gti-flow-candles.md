# GTI step 4: flow_candles marks Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add GTI institutional-candle marks to `pine.flow_candles` (spec §5.4). Each mark has its own switch, every switch is off by default, and the candle colours stay as they are.

**Architecture:** The pure detectors live in a new `nifty/engines/gti/flow.py`. Each detector is a small class with `step(...)` plus `state()` and `load()`. The engine feeds them on every bar that has flow and turns what they return into `label` / `zone` overlays with ids `flow:gti:<t>:<kind>`. The web app draws unknown ids by default, so no web change is needed. Zone membership comes from the daily ladder, built as zone_reader builds it: `ZoneAtr` + `zone_ladder`, using zone_reader's three settings `atr_method`, `d_atr_len` and `d_slope`. The detectors read the GTI colour `zone_reader.rules.base_color(zd, zv, k)`, as formula A3 says ("use it in all engines"). The chart colour (`candle_color`) is unchanged.

**Tech Stack:** Python 3.12, pydantic, pytest.

**Spec:** `docs/superpowers/specs/2026-12-21-gti-enhancements-design.md` §5.4 and §6. The rule text is in `GTI_EXECUTION_FORMULAS.md` I-02..I-12, with primitives A1–A5 and B-07.

## Global Constraints
- At defaults the output is byte-identical to version 1. This is pinned by a golden test that strips `engine_version`, `config_hash` and `event_id`.
- Display only: no trades and no events.
- No lookahead: a mark is emitted on the bar whose close makes it known.
- A bar without flow is skipped by every detector. It does not count as a "normal" bar.
- Thresholds are params with the formula document's values as defaults. No new dependency, and no web change.

## Review Focus
- Bars without flow inside a detector window (missing ticks): the window must neither break nor fire.
- A session roll while a lock, trap, two-black watch or pending bubble is open: it must drop and not carry into the next day.
- Daily zones still warming up (fewer than `d_atr_len` sessions): there are no zone marks, and nothing crashes.
- Snapshot/restore mid-session with every switch on must match the batch run.
- On 5m charts the 90-minute lock uses bar start times, not bar counts.

---

### Task 1: Pin version-1 output
- [ ] Add `test_defaults_reproduce_v1` with `FLOW_WRITE_GOLDEN=1` to write `tests/unit/engines/flow/flow_golden_v1.json` from the current code. It covers three cases: 1m, 5m, and 1m with tod_baseline, over 25 synthetic sessions with flow.
- [ ] Commit `GTI: flow_candles golden pinned`.

### Task 2: Detectors in `gti/flow.py` (TDD, one firing case and one not, per rule)
- `YellowLock(lock_min)`: I-02. Returns `("box", t0, t1, top, bot)` when the lock ends and `("break", +1/-1)` on the first bar whose high is above the top or whose low is below the bottom. A bar that does both counts as a whipsaw (0).
- `Trap(n, ...)`: I-03/I-04. A black candle at a buy zone, then n bars without `l < l_b − eps`, gives "trapped sellers". The mirror is a blue candle at a sell zone.
- `Fuel(n)`: I-05/I-06. Counts black candles at a buy zone in the current visit. Once n or more are seen, the first close above the highest body top fires. A new visit or a new session resets the count. The mirror counts blue candles at a sell zone.
- `Retest`: I-09. LVT and ST levels come from zone edges and the highs and lows of today's blue and black candles. A level is retested once price has gone at least `retest_atr`·ATR away from it and then touches it within `touch_atr`·ATR. `st_dir` (+1/−1) only names the label.
- `EndOfLeg`: I-10 BE/SE. Swings are pivots(3,3) over today's bars. The rule needs a 5-bar extreme plus either a delta divergence of at least `be_div` against the last swing or a climax wick.
- `BubbleCheck`: I-07/I-08. A bubble is valid if bar i−1, i or i+1 has the matching GTI colour. The session net is a sum of bands. The bias is set when |net| ≥ `bias_min`.
- `Cluster`: I-11. Two or more bull signals (blue, buy bubble, LVT, trapped sellers) within `cluster_bars` bars, spanning at most `cluster_atr`·ATR, make a cluster. Bull and bear signals together are labelled sideways.
- `TwoBlack`: I-12. After two blacks in a row, watch the next `b2_bars` bars for the first of SWEEP, then RETRACE, then SELL_ON_RISE.

### Task 3: Engine wiring
- Version "2", `warmup_sessions` 60 (as zone_reader).
- Add the switches `show_lock`, `show_trap`, `show_fuel`, `show_retest`, `show_end`, `show_bubble_check`, `show_cluster` and `show_two_black`, plus the thresholds. The detectors run only when their switch is on.
- The snapshot adds `gti` only when any switch is on, so the snapshot at defaults stays the same.
- The panel adds a "GTI marks" row and a "Bubble net" row only when a switch is on.
- Tests: an all-on restart matches batch, an all-on partial run is a prefix of the full run, warm-up gives no zone marks, and a session roll drops open state.

### Task 4: Docs, check, commit, review
- Update `docs/engines/flow-candles.md`, or create it if it is missing, and add STATE GTI-4 rows. Run `make check` and commit. One opus reviewer follows, then the fixes.

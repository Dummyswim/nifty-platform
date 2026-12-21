# Ghost Map Phase 2 design

**Source:** `GHOST_MAP_BUILD_BRIEF.md` A.6 Phase 2 row, Part B (I-01..I-12, X-04, X-07, X-08, S-06, S-08, S-09,
IR-01, IR-02, B-07 full set). **Status:** approved by the user ("looks right, keep Bollinger off by default, go
ahead").

## Intent
Build the futures-flow and volume rules now, so the verdict can run as soon as there is enough tick history
(~60 sessions, about March 2027). Judge now only what price alone can judge: the Bollinger parts.

## Decisions
- Every Phase 2 rule is behind its own switch, **off by default**. Ghost Map's output at defaults stays identical to
  step 1b (pinned by `tests/unit/engines/ghost_map/test_golden.py`). The panel may gain rows.
- The Bollinger confirmation (`c_bb`, A7) is **off by default** (user, 2026-12-22) and reported as a comparison row.
- Reuse `gti.flow` detectors (Retest = LVT/ST, EndOfLeg = BE/SE, BubbleCheck, Cluster); import only.
- Phase 3 (OI, IV, calendar, constituents) stays out.

## Approaches
1. **Build all of Phase 2 now, switches off** (chosen): the March verdict needs no new code; the price-only part
   is tested now.
2. Build only the Bollinger part now, the flow rules later: less code now, but the verdict waits on a build.
3. Pause Ghost Map after Phase 1's FAIL: cheapest, but leaves the flow half of his method untested.

## Shape
- `ghost_map/indic.py`: `value_area` (70 % around the POC), `Profile` (session and half-session volume profiles
  from futures volume, S-06 tightness over 60 sessions, S-09 P / b / D shapes), `Bands` (BB(20, 2) on chart bars
  for `c_bb` and IR-02, BB on 15m buckets for S-08 squeeze / flat), RSI(14).
- `ghost_map/setups.py`: X-04, I-09 (LVT / ST armed, W / M entry, `st_dir`), I-10 (BE / SE short / long on the
  break), S-09 (b + P box OCO), IR-02 (VA touch + band + RSI).
- `ghost_map/risk.py` / core gate: I-01 `col_strict` (`h_min`, 0 = today), I-05 fuel as an institutional item,
  I-07 valid bubbles only, I-08 bubble bias as a score item, I-10 BE veto, I-11 cluster (mixed → no trade; a
  cluster counts as a pattern only with a W / M), B-07 full set and the IR-01 indicator opinion for the P-02
  conflict, `c_bb`, S-06 / S-08 as extra compression / accumulation sources for the phase.
- Without futures flow (backtests), zv / zd are n/a, so the flow rules never fire: they are absent, not faked.
- Strategy test: `--set` rows for the Bollinger switches on 750 sessions; flow rows on the tick sessions,
  descriptive only.

## Left to the builder
Param names, overlay styles, how each new setup arms and cancels within the brief, each logged as a ruling.

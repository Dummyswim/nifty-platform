# GTI step 3: ladder Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `pine.ladder_zones` gains a battlefield box, a cross-timeframe compression / accumulation state and a selectable golden line. The ladder strategy test gains a zone-to-zone target. Every switch is off by default.

**Architecture:**
- The pure helpers go into `nifty.engines.gti.zones`:
  - `WeekProfile`, factored out of `ZoneTrack`;
  - `compression_type`;
  - `accumulation_gap`.
- The ladder engine uses them and reads futures volume from `ctx.proxy_volume`, which every runner already passes. It does not need to ask for tick flow.
- In the strategy test, `ladder_trades` gets `target="zone"` and one new variant.

**Tech Stack:** Python 3.12, pydantic, pytest. Verify with `make test T=…` and `make check`.

**Spec:** `docs/superpowers/specs/2026-12-21-gti-enhancements-design.md` §5.3, §6. Formulas: `GTI_EXECUTION_FORMULAS.md` S-01, S-03, S-04, S-05, B-01, X-03 (F29).

## Global Constraints
- **Defaults reproduce version 2's output.** The plots, events, overlays and panel stay the same, ignoring only the identity fields (`engine_version`, `config_hash`, `event_id`). The new `gti_state` plot key appears only when `show_state` is on.
- **No web change.** The battlefield is an ordinary `zone` overlay, and the state is a hidden plot.
- **Every threshold is a setting** tagged [S] / [I] / [G].
- **Golden-line VWAP / POC:** these weigh the index's hlc3 by futures 1m volume, which is a proxy. They are NaN when the week has no volume, or when the week was entered midway.

## Review Focus
1. Defaults unchanged, at 1m and 15m, with the 4H and weekly ladders on and off.
2. State with only one drawn timeframe gives "n/a" (no cross-timeframe pair) and never crashes.
3. Golden-line source without futures volume: the gold line is empty, not the week open in disguise.
4. Restart equality with every new switch on (the week profile is in the snapshot).
5. The zone-to-zone target never sits behind the entry (`ladder_exit` already rejects that); the variant row appears in the `--ladder` report.

### Task 1: Pin the ladder's output
- [ ] Add `test_defaults_reproduce_v2` to `backend/tests/unit/engines/ladder/test_ladder.py`. It fingerprints `daily_bars` at 1m, with `{}` and with `{"ladder_4h": True, "ladder_weekly": True}`, plus the 375-bar drift data at 15m. Fingerprint = sha256 of the canonical JSON without the identity fields, plus counts, stored in `ladder_golden_v2.json` and written when `LADDER_WRITE_GOLDEN=1`.
- [ ] Write the file before any change. Expected: PASS.

### Task 2: `gti.zones` helpers
- [ ] **Tests** (in `tests/unit/engines/gti/test_zones.py`):
  - `WeekProfile`: VWAP and POC values; reset; state round-trip. `ZoneTrack` tests stay green after the refactor.
  - `compression_type`: level (r < 0.25), zone (r ≤ 1), area (union span > 2·mean width, or ≥ 3 zones over the overlap).
  - `accumulation_gap`: the smallest positive cross-timeframe gap (sell bottom − buy top), in daily ATRs. NaN when none.
- [ ] **Interfaces:**
  - `WeekProfile(bin_pts)` with `reset()`, `add(h, lo, c, vol)`, `vwap() -> float`, `poc() -> float`, `state()`, `load()`.
  - `compression_type(ov: Overlap, sets, level_r=0.25, zone_r=1.0, area_span=2.0, area_count=3) -> Literal["level", "zone", "area"]`.
  - `accumulation_gap(sets, atr_d) -> float`.

### Task 3: Ladder switches
**Params:**
- `show_battlefield` False;
- `show_state` False, with `acc_atr` 1.0 [G], `level_r` 0.25 [G], `zone_r` 1.0 [G], `area_span` 2.0 [G], `area_count` 3 [G];
- `golden_src` "week_open" | "fut_vwap_week" | "vp_poc_week", with `vp_bin_pts` 5.0 [G].

Version "3".

**Behaviour:**
- **Battlefield:** at each drawn ladder's roll, add a zone overlay `ladder:<tf>:<start>:battlefield` from demand top to supply bottom. Role neutral, text "<tag> Battlefield", meta `tf`, `top`, `bot`, `tier` 0.
- **State:** every bar, over the zones of the drawn timeframes:
  - plot `gti_state` = 1 / 2 / 3 for compression of type level / zone / area;
  - −1 for accumulation, when the gap is ≥ `acc_atr` daily ATRs;
  - 0 otherwise;
  - None with fewer than two timeframes or zones missing.
  - Panel row "GTI state" with the type and the overlapping pair (or "needs a second timeframe").
- **Golden line:** the weekly profile adds `ctx.proxy_volume(bar)` for whole weeks. Plot `weekly_open` = the chosen source. The panel row label follows the source.

**Tests:**
- `test_battlefield_box_per_drawn_timeframe`;
- `test_state_compression_and_accumulation` (hand-built zones through a small fake: drive `_state` with set zones);
- `test_state_needs_a_second_timeframe`;
- `test_golden_source_vwap_from_futures_volume` (run with `proxy_volume_1m`);
- `test_golden_source_without_volume_is_empty`;
- `test_all_switches_restart_equals_batch`.

### Task 4: Zone-to-zone target in the strategy test (F29)
- `_next_zone(lad, zone)`: demand → supply bottom; demand_target → demand bottom; supply → demand top; supply_target → supply top.
- `ladder_trades(..., target="zone")`.
- `LADDER_VARIANTS` gains `("ladder D, target zone to zone (F29)", {"target": "zone"})`.
- Test: on `_synthetic()`, the demand trade's target is the supply bottom (1020), so it runs to session end with EOD.

### Task 5: Docs, STATE, check, commit, review
- [ ] Add a GTI section to `docs/engines/ladder.md`.
- [ ] Update STATE: a GTI-3 row, interfaces, deviations.
- [ ] Run the ladder strategy test to refresh the report, if it is quick.
- [ ] `make check`, commit, then one final reviewer.

## Rulings made while planning
- The state uses only the drawn timeframes (default: the daily ladder alone, so the state needs the 4H or weekly ladder switched on). This follows the spec's "per enabled TF".
- Accumulation is measured across timeframes. Within one timeframe the gap is always about 0.38 ATR, so it could never reach 1.
- The golden-line VWAP / POC use `ctx.proxy_volume` (futures 1m volume, available wherever the runners load it), not tick flow.
- Zone-to-zone keeps the existing close-beyond-the-far-edge stop; only the target changes. That is X-03's target rule on the ladder's fade entries, as the spec's "target mode" says.

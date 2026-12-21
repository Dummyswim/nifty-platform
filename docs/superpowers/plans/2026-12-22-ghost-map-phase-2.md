# Ghost Map Phase 2 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add Ghost Map's Phase 2 rules (flow, volume profile, Bollinger), each behind a switch that is off by
default, with the defaults' output unchanged.

**Architecture:** `ghost_map/indic.py` (profiles, bands, RSI); new setups in `setups.py`; new gate items in core /
`risk.py`; gti.flow detectors (Retest, EndOfLeg, BubbleCheck, Cluster) run only when a consumer is on.

**Tech Stack:** Python 3.12, pydantic, pytest.

**Spec:** `docs/superpowers/specs/2026-12-22-ghost-map-phase-2-design.md`.

## Global Constraints
- Every Phase 2 switch defaults off; `test_golden.py` (1b output at defaults) stays green.
- Import only from the four existing engines and `gti`.
- Without flow, zv / zd are NaN and flow rules do not fire.
- Version "3". Snapshot JSON-safe; restart equals batch with every switch on.

## Review Focus
- All Phase 2 switches on, with and without ticks: no crash, restart equals batch.
- Profile on sessions with no futures volume: n/a, never a wrong tightness.
- 15m Bollinger buckets across the session start (no bucket spans two sessions).
- A setup armed by a tick rule on proxy bars (must not happen: zv NaN).
- I-01 `h_min` > 0 changes colours only when on.

---

### Task 1: indic.py (TDD)
- `value_area(bins: dict[int, float], frac=0.7) -> tuple[int, int, int] | None` (POC, VAL, VAH bins).
- `Profile(bin_pts, hist=60, min_sessions)`: `add(h, l, c, vol, half)`, `roll() -> facts` (POC/VAL/VAH, q =
  width / ATR_D, tight vs the 20th percentile, half-session shapes P / b / D).
- `Bands(len=20, mult=2)` chart BB; `Bb15` on 15m buckets with squeeze (pct ≤ 20 over 120) and flat; `pk.Rsi`.
- Tests: VA on a known histogram; tightness needs min sessions; shape thresholds; squeeze and flat cases; state.

### Task 2: setups and gate (TDD)
- Setups: X-04, I-09, I-10, S-09, IR-02 (switches `use_x04`, `use_i09`, `use_i10`, `use_s09`, `use_ir02`).
- Gate: `h_min`, `fuel_inst`, `bubble_score`, `be_veto`, `use_i11`, `mixed_full`, `bb_score`, `vp_comp`,
  `bb_phase`.
- Tests: one firing and one non-firing case each.

### Task 3: core + engine wiring
- Detectors, profile and bands in core; Ctx fields; overlays `gm:vp:` (previous session VA, `show_profile`) and
  panel rows; version 3; golden green; all-on restart test.

### Task 4: strategy test, docs
- Runs: `--set` with `bb_score`, `bb_phase`, and an all-flow-rules set; report; recommendation doc results;
  engine doc, STATE; `make check`; review.

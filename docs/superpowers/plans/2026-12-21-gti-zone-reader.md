# GTI enhancements, step 1: shared module + zone_reader — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add the GTI candle and pattern rules to `pine.zone_reader` (display only), built on a new pure module
`nifty.engines.gti` that later steps (scalp_map, ladder, flow_candles, Ghost Map) import.

**Architecture:** Pure functions and small stateful detectors on plain floats in `engines/gti/` (state via
`state()/load()` like `zone_reader/patterns.py`). zone_reader gains params that switch each rule; the old
behaviour stays reachable (`mw_mode="equal"`, `gti_candles=False`, `gti_patterns=False`) and is pinned byte-for-byte
by a golden fixture recorded before any change.

**Tech Stack:** Python 3.12, pydantic params, pytest; `make test T=…`, `make check`.

**Spec:** `docs/superpowers/specs/2026-12-21-gti-enhancements-design.md` (sections 5.0, 5.1, 6). Formulas:
`GHOST_MAP_BUILD_BRIEF.md` Part B (A1–A5, C-01, C-03…C-05, T-01…T-03, T-05, T-06, T-08, T-09).

## Global Constraints

- Every threshold is a param; title ends `[PROVISIONAL]` for [G]/[I] values; keep the fidelity tag in the title,
  e.g. `"M: second swing / first swing at least [G] [PROVISIONAL]"`.
- No lookahead: a pattern is emitted only on the bar whose close completes it; overlays carry `avail_at_utc` as today.
- Every new overlay has `meta["rule"]` = the rule id (`"T-03"`, `"T-05"`, `"T-01"`, `"T-02"`, `"T-08"`, `"T-09"`).
- New overlay ids start `zr:pat:` so the web's existing "Show M and W patterns" switch hides them (no web change).
- First exception switches the engine off (existing `on_bar` wrapper; nothing new escapes it).
- `ZoneReader.version` "1" → "2"; `SNAPSHOT_VERSION` 1 → 2 (config hash changes, so live re-warms; no v1 restore).
- No new dependencies. Run Python only via `make`.

## Review Focus

1. **Warm-up (median range and ATR still NaN):** no GTI hammer/star, no proxy colour, no pattern; no exception. → Task 2 test `test_gti_shape_during_warmup_is_none`, Task 5 run starts at bar 0.
2. **Zero-range bars (frozen feed):** geometry returns `bf = 0`, read 0, no shape, no division error. → Task 2 `test_zero_range_bar`.
3. **Session change mid-pattern:** M/W, flags, double trap never span the overnight gap (detectors reset each session). → Task 5 `test_gti_patterns_reset_each_session`.
4. **A W series that breaks the neck after only two attempts:** drawn as `W FAKE`, never as `W`. → Task 3 `test_two_attempt_w_is_fake`.
5. **Restart between a pattern's last swing and its confirming bar:** same output as batch. → Task 5 restart cuts include it.

---

## File structure

| File | Responsibility |
|---|---|
| Create `backend/src/nifty/engines/gti/__init__.py` | package docstring only (pure GTI formulas, fidelity tags, no edge) |
| Create `backend/src/nifty/engines/gti/candles.py` | A1 geometry, A2 structure read, GTI candle shape (C-01, C-03, C-04, C-05), proxy colour (A3 `colP`) |
| Create `backend/src/nifty/engines/gti/patterns.py` | GTI M/W (T-03, T-05, T-06), flags (T-01, T-02), stall (T-08), sweeps + double trap (A5, T-09) |
| Modify `backend/src/nifty/engines/zone_reader/rules.py` | doji variants treated as doji in `read`, shape names |
| Modify `backend/src/nifty/engines/zone_reader/engine.py` | params, wiring, drawing, snapshot v2, panel row |
| Create `backend/tests/unit/engines/gti/{__init__.py,test_candles.py,test_patterns.py}` | formula tests |
| Modify `backend/tests/unit/engines/zone_reader/test_zone_reader.py` | legacy golden, GTI engine tests |
| Create `backend/tests/unit/engines/zone_reader/legacy_v1.json` | recorded v1 output |
| Modify `docs/engines/zone-reader.md`, `docs/STATE.md` | docs, unfreeze, interfaces, deviations |

---

### Task 1: Unfreeze `main2` and pin today's zone_reader output

**Files:**
- Modify: `docs/STATE.md` (line 3 `next_chunk:`)
- Modify: `backend/tests/unit/engines/zone_reader/test_zone_reader.py`
- Create: `backend/tests/unit/engines/zone_reader/legacy_v1.json`

**Interfaces:**
- Produces: `LEGACY: dict[str, Any]` in the test module (filled in Task 5: `{"mw_mode": "equal", "gti_candles": False, "gti_patterns": False}`; empty `{}` in this task), `_golden_view(r: RunResult) -> dict` (JSON-able: plots as `[iso, dict]`, overlays as `model_dump(mode="json")`, panel).

- [ ] **Step 1:** In `docs/STATE.md` set `next_chunk: GTI (main2 unfrozen 2026-12-21 at the user's request; GTI enhancements per docs/superpowers/specs/2026-12-21-gti-enhancements-design.md)`.
- [ ] **Step 2:** Add `test_legacy_settings_reproduce_v1` : for the three cases `(_story(), flow, PARAMS)`, `(_m_day(), None, {"swing_len": 2, "pat_atr_len": 2})`, `(_story(), None-flow, PARAMS)` run `run_batch` with `{**p, **LEGACY}` and assert `_golden_view(r) == json.loads(legacy_v1.json)[case]`. When the env var `ZR_WRITE_GOLDEN=1` is set the test writes the file instead and skips.
- [ ] **Step 3:** Record: `ZR_WRITE_GOLDEN=1 make test T=backend/tests/unit/engines/zone_reader`. Then `make test T=backend/tests/unit/engines/zone_reader` → 14 passed.
- [ ] **Step 4:** Commit `GTI: unfreeze main2; pin zone_reader v1 output` (STATE.md, test, json).

### Task 2: `gti/candles.py` — geometry, read, GTI shape, proxy colour

**Files:**
- Create: `backend/src/nifty/engines/gti/__init__.py`, `backend/src/nifty/engines/gti/candles.py`
- Test: `backend/tests/unit/engines/gti/__init__.py`, `backend/tests/unit/engines/gti/test_candles.py`

**Interfaces:**
- Produces:
  - `Geom` (frozen dataclass: `r, body, bf, top, bot, uw, lw, mid`); `geom(o, h, lo, c) -> Geom` (`bf = 0` when `r <= 0`).
  - `structure_read(g: Geom, c_gt_o: int, wick_diff: float = 0.3, money_bf: float = 0.6) -> int` — A2 exactly; `c_gt_o` = sign(c − o).
  - shape names: `HAMMER = "hammer"`, `STAR = "shooting star"` (re-exported from `zone_reader.rules`), `DOJI = "doji"`, `STRONG_DOJI = "strong doji"`, `MASTER_DOJI = "master doji"`, `BELAN = "belan"`; `DOJIS = frozenset({DOJI, STRONG_DOJI, MASTER_DOJI})`.
  - `ShapeParams` (frozen dataclass, defaults in brackets): `wick_frac 0.5 [S/G]`, `close_frac 0.6`, `opp_wick_max 0.15` (C-03), `pin_size 1.5`, `pin_wick_max 0.85` (C-01), `doji_body 0.1`, `strong_atr 1.0`, `strong_zv 1.0`, `master_atr 0.5`, `master_run 3` (C-05), `belan_diff 0.2`, `belan_min_wick 0.25`, `belan_bf_max 0.5` (C-04).
  - `gti_shape(o, h, lo, c, med_r: float, atr: float, zv: float, prior_dirs: Sequence[int], sp: ShapeParams) -> str | None`.
  - `proxy_color(o, h, lo, c, med_r20: float, size: float = 1.5, money_bf: float = 0.6, yellow_size: float = 2.0, yellow_bf: float = 0.3) -> int` → `zone_reader.rules` codes `BUY/SELL/OPERATOR/0` (A3 `colP`).

- [ ] **Step 1: Write the failing tests** (`test_candles.py`):
  - `test_geom_and_read`: `geom(100,110,90,108)` → `r 20, bf 0.4, uw 2, lw 10`; `structure_read` of it → +1 (lw − uw = 8 ≥ 6); a 90%-body down candle → −1; a 40%-body candle with equal wicks → 0.
  - `test_zero_range_bar`: `geom(5,5,5,5).bf == 0`, `structure_read(...) == 0`, `gti_shape(5,5,5,5, 1, 1, 0, [], ShapeParams()) is None`.
  - `test_hammer_needs_size_and_a_not_too_long_wick`: o 108 h 110 l 90 c 109 with `med_r=10` → HAMMER; same with `med_r=15` (20 < 1.5·15) → None; lower wick 90 % of range (o 108.5 h 110 l 90 c 109.9… choose lw = 0.9R, uw ≤ 0.15R) → None; mirror → STAR.
  - `test_inverted_hammer_is_never_a_hammer`: long upper wick, tiny lower → not HAMMER (C-03).
  - `test_doji_kinds`: body ≤ 0.1R and R ≥ ATR and zv ≥ 1 → STRONG_DOJI; R ≤ 0.5·ATR with `prior_dirs=[1,1,1]` → MASTER_DOJI; `[1,-1,1]` → DOJI.
  - `test_belan`: uw 0.3R, lw 0.35R, bf 0.35 → BELAN.
  - `test_gti_shape_during_warmup_is_none`: `med_r = atr = zv = nan` on a hammer-shaped bar → None.
  - `test_proxy_color`: up 80 %-body bar with `R = 2·med` → BUY; down → SELL; 20 %-body bar with `R = 2.5·med` → OPERATOR; `med_r20 = nan` → 0.
- [ ] **Step 2:** `make test T=backend/tests/unit/engines/gti` → FAIL (module missing).
- [ ] **Step 3:** Implement. `gti_shape` order: hammer (C-03 `lw ≥ wick_frac·R`, `uw ≤ opp_wick_max·R`, `c − l ≥ close_frac·R`, plus C-01 `R ≥ pin_size·med_r` and `lw ≤ pin_wick_max·R`), star (mirror), doji variants (`bf ≤ doji_body`; strong, else master when `len(prior_dirs) ≥ master_run` and the last `master_run` are all equal and non-zero, else DOJI), belan, else None. NaN comparisons are False, which gives the warm-up behaviour.
- [ ] **Step 4:** `make test T=backend/tests/unit/engines/gti` → PASS.
- [ ] **Step 5:** Commit `GTI: candle geometry, read, shapes, proxy colour`.

### Task 3: `gti/patterns.py` — GTI M / W

**Files:**
- Create: `backend/src/nifty/engines/gti/patterns.py`
- Test: `backend/tests/unit/engines/gti/test_patterns.py`

**Interfaces:**
- Consumes: `pk.PivotHigh/PivotLow` (as `zone_reader/patterns.py`).
- Produces:
  - `MWFound` (frozen dataclass): `top: bool`, `pts: tuple[tuple[str, float], ...]` (corners in time order ending at the break, ≥ 4 points, same layout `zone_reader._draw` reads: `pts[-4]` first, `pts[-2]` second top/bottom, `pts[-1]` break), `neck: float`, `ends: tuple[tuple[float, float], tuple[float, float]]` (low, high of the first and last swing bars), `fake: bool`, `shark: bool`, `low: float` (W: the series low L; M: nan).
  - `GtiMW(k=1, m_max_bars=8, m_ratio=1.5, equal_atr=0.2, w_max_bars=12, w_touch_atr=0.15, w_attempts=3, eps_atr=0.05, shark_lookback=20)` with `reset()`, `step(t: str, o, h, lo, c, atr) -> list[MWFound]`, `state() -> dict`, `load(dict)`, properties `last_high: float`, `last_low: float` (last confirmed k-pivot, nan if none; used by Task 4's double trap).

Rules (k-pivots known k bars late; swings alternate as in `zone_reader.patterns._add`):
- **M (T-03):** last four swings low0, top1, neck, top2 with bar(top2) − bar(low0) ≤ `m_max_bars`. `A1 = top1 − low0`, `A2 = top2 − neck`. `equal = |top2 − top1| ≤ equal_atr·atr` → armed FAKE; `A2 ≥ m_ratio·A1` and not equal → armed real; else nothing. Fires on the first close < neck within `m_max_bars` bars of top2; a close > max(top1, top2) disarms.
- **W (T-05):** a pivot low L starts a series (attempt 1). A later pivot low within `w_touch_atr·atr` of L adds an attempt; a pivot low below `L − w_touch_atr·atr` starts a new series there; a close < `L − eps_atr·atr` ends the series. `neck` = highest high since attempt 1. On a close > neck: attempts ≥ `w_attempts` → W; attempts == 2 → W FAKE; attempts 1 → series ends, nothing. The series also ends once bar − bar(attempt 1) > `w_max_bars`. `pts` = attempts' (t, low) interleaved with the highest high between them, then (t_break, neck).
- **Shark (T-06):** attempt 1's bar swept the lowest low of the `shark_lookback` bars before it (`l < prev_min − eps_atr·atr` and `c > prev_min`). Whale is decided in the engine (needs zones).
- Everything resets on `reset()` (new session).

- [ ] **Step 1: Write the failing tests** (bar series built with a helper `_bars(path)` of 1-pt-range bars like `_feed` in the zone_reader tests, `atr=10` constant):
  - `test_m_small_then_big_fires_on_neck_close`: low0 100, top1 110, neck 104, top2 125 (A1 10, A2 21) within 8 bars → one `MWFound(top=True, fake=False, neck=104)` on the close < 104, none the bar before.
  - `test_equal_tops_are_fake_m`: tops 110 / 111 (|Δ| 1 ≤ 2) → `fake=True`.
  - `test_m_needs_both_short_window_and_ratio`: same shape over 12 bars → nothing; A2 = 1.2·A1 → nothing.
  - `test_three_attempt_w`: lows 100, 100.8, 99.5, highs between 106/108, close 109 → `MWFound(top=False, fake=False, neck=108)`.
  - `test_two_attempt_w_is_fake`: two attempts then close above neck → `fake=True`.
  - `test_w_series_dies_on_close_below_l`: close at 99.0 (< 100 − 0.5) between attempts → no W.
  - `test_w_shark_flag`: attempt 1 sweeps a prior low and closes back above → `shark=True`.
  - `test_state_roundtrip`: stepping N bars equals stepping k, `load(state())` into a fresh `GtiMW`, stepping the rest.
- [ ] **Step 2:** `make test T=backend/tests/unit/engines/gti/test_patterns.py` → FAIL.
- [ ] **Step 3:** Implement `GtiMW` per the rules above.
- [ ] **Step 4:** Tests → PASS.
- [ ] **Step 5:** Commit `GTI: M / W per the narrator (unequal swings, three attempts, FAKE)`.

### Task 4: `gti/patterns.py` — flags, stall, double trap

**Files:**
- Modify: `backend/src/nifty/engines/gti/patterns.py`
- Test: `backend/tests/unit/engines/gti/test_patterns.py`

**Interfaces:**
- Consumes: `geom`, `structure_read` (Task 2).
- Produces:
  - `Mark` (frozen dataclass): `rule: str`, `kind: str`, `t: str`, `price: float`, `d: int` (+1/−1/0), `target: float` (nan if none), `t0: str` (first bar of the pattern).
  - `Flags(flag_bf=0.5, wait=5, cv_max=0.25)`: `reset()`, `step(t, o, h, lo, c) -> list[Mark]`, `state()`, `load()`.
    - **3-flag (T-01):** 3 consecutive bars with the same `structure_read` d ≠ 0 and `bf ≥ flag_bf` arm it, origin O = open of the first; the first later bar (within `wait`) with read == −d emits `Mark("T-01", "3-flag", t, c, -d, O, t_first)`.
    - **4-flag (T-02):** 4 consecutive bars with the same sign(c − o) ≠ 0 and CV(range) ≤ `cv_max` emit `Mark("T-02", "4-flag", t, c, -d, open of bar 1, t_first)`; not again until 4 more bars have passed.
  - `stall_kind(bars: Sequence[tuple[float, float, float, float]], equal_body: float = 0.1) -> str | None` over the last ≤ 5 (o, h, l, c): `"diamond"` (5 bars: ranges r0<r1<r2>r3>r4, highs h0<h1<h2>h3>h4, lows l0>l1>l2<l3<l4) > `"equal bodies"` (last two opposite colours, `|body − body₋₁| ≤ equal_body·max(r, r₋₁)`) > `"inside"` (h ≤ h₋₁ and l ≥ l₋₁) > None.
  - `sweep_lo(lo, c, level, eps) -> bool` (`lo ≤ level − eps and c > level`), `sweep_hi(h, c, level, eps) -> bool` (mirror).
  - `DoubleTrap(max_bars=20)`: `reset()`, `step(t, h, lo, c, lows: Sequence[float], highs: Sequence[float], eps: float) -> Mark | None`, `state()`, `load()`. A bar sweeping any level in `lows` is a low trap, any in `highs` a high trap (both on one bar → neither). A trap opposite to the stored one within `max_bars` emits `Mark("T-09", "double trap", t, c, d, nan, t_trap1)` with `d = -1` if the second trap is a high sweep else `+1`, then clears; otherwise the new trap replaces the stored one.

- [ ] **Step 1: Write the failing tests:**
  - `test_three_flag_returns_toward_origin`: three 0.8-body up bars from 100, then a bearish-read bar → one Mark with `d == -1`, `target == 100`; with the opposite bar 6 bars later → nothing.
  - `test_four_flag_needs_equal_ranges`: 4 up bars ranges 10,11,10,9 → Mark `d == -1`; ranges 4,10,16,10 → nothing.
  - `test_stall_kinds`: inside bar → "inside"; red/green with bodies 5 / 5.3 on ranges 10/10 → "equal bodies"; 5-bar diamond → "diamond"; plain trend bar → None.
  - `test_double_trap_low_then_high`: bar sweeps level 100 (l 98.5, c 101, eps 0.5), 6 bars later a bar sweeps 120 → `Mark(d=-1)`; 25 bars later → None; same side twice → None.
  - `test_flags_and_trap_state_roundtrip`.
- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement. **Step 4:** Run → PASS.
- [ ] **Step 5:** Commit `GTI: 3/4-flags, stall, double trap`.

### Task 5: Wire everything into `pine.zone_reader`

**Files:**
- Modify: `backend/src/nifty/engines/zone_reader/rules.py`, `backend/src/nifty/engines/zone_reader/engine.py`
- Test: `backend/tests/unit/engines/zone_reader/test_zone_reader.py`
- Modify: `docs/engines/zone-reader.md`, `docs/STATE.md`

**Interfaces:**
- Consumes: Tasks 2–4 as named.
- Produces (later steps and the report read these): params below; overlay ids `zr:pat:<t>:<M|W>:…` (as today, fake ones too), `zr:pat:gti:<kind>:<t>` (marker, plus `:target` hline for flags), `zr:pat:stall:<t>` (marker); every new overlay `meta = {"rule": …, "d": …, "fake"/"shark"/"whale" where relevant}`; read labels get `meta["proxy"] = True` when proxy-coloured.

New `ReaderParams` (defaults; titles carry the tag and `[PROVISIONAL]` where [G]/[I]):
`mw_mode: Literal["gti", "equal"] = "gti"`; `gti_swing_len: int = 1 (ge 1, le 5)`; `m_max_bars 8 [I]`; `m_ratio 1.5 [G]`; `equal_atr 0.2 [G]`; `w_max_bars 12 [G]`; `w_touch_atr 0.15 [G]`; `w_attempts 3 [S]`; `eps_atr 0.05 [G]`; `shark_lookback 20 [G]`; `gti_candles: bool = True`; `pin_size 1.5 [G]`; `pin_wick_max 0.85 [G]`; `opp_wick_max 0.15 [G]`; `strong_atr 1.0 [G]`; `strong_zv 1.0 [G]`; `master_atr 0.5 [G]`; `master_run 3 [G]`; `belan_diff 0.2 [G]`; `belan_min_wick 0.25 [G]`; `belan_bf_max 0.5 [G]`; `gti_patterns: bool = True`; `flag_bf 0.5 [G]`; `flag_wait 5 [G]`; `flag_cv 0.25 [G]`; `stall_marks: bool = False` (inside bars are frequent on 3m); `equal_body 0.1 [G]`; `trap_bars 20 [G]`; `proxy_colors: bool = False`; `proxy_size 1.5 [G]`; `proxy_yellow 2.0 [G]`; `proxy_yellow_bf 0.3 [G]`. Existing `doji_body`, `wick_frac`, `close_frac` feed `ShapeParams`.

Engine behaviour:
- Per bar keep `ranges` (deque 20, previous bars' ranges), `dirs` (deque `master_run`, sign(c − o)), `ohlc` (deque 5), session high/low before the bar. `med_r5 = median(last 5 ranges)`, `med_r20 = median(ranges)` when full, else nan.
- `gti_candles`: shape = `gti_shape(...)` instead of `candle_shape`; `rules.read` treats `shape in DOJIS` as a doji and writes the shape name in its text (e.g. "strong doji: selling absorbed"); BELAN has no zone reading (falls to the colour text) and `meta.shape = "belan"`.
- Flow missing and `proxy_colors`: code = `proxy_color(...)`, text from `read(code, nan, nan, k, None, side, first)`, label meta `proxy=True`; delta/z plots stay NaN.
- `mw_mode == "gti"`: `GtiMW` replaces `Patterns`; `_draw` takes `Found | MWFound`; FAKE → text `"M FAKE"`/`"W FAKE"`, role `"neutral"`; real W → text suffix `" (whale)"` when `low <` the bottom of the daily demand zone nearest to it, `" (shark)"` when `shark`; meta `rule` `"T-03"`/`"T-05"`, `fake`, `whale`, `shark`.
- `gti_patterns`: `Flags`, `DoubleTrap` (levels: the four daily zones' edges, session high/low before this bar, `GtiMW.last_high/last_low`; eps = `eps_atr·atr`); `stall_marks`: `stall_kind` marker text `"stall: <kind>"`. Markers at the bar's close price, role `bull`/`bear`/`neutral` by `d`.
- New session → reset every detector and deque except `ranges` (median uses previous bars across sessions, as A1's medR).
- Panel: add row `("GTI", "M/W gti|equal · candles on|off · patterns on|off · proxy on|off", "neutral")` before "Rules"; "Last pattern" also shows the last GTI mark.
- Snapshot v2 includes every new detector and deque.

- [ ] **Step 1:** Set `LEGACY = {"mw_mode": "equal", "gti_candles": False, "gti_patterns": False}` and pass it in the existing engine tests that assert v1 behaviour (`test_colours_and_readings_at_the_zones`, `test_bars_without_flow…`, `test_m_at_supply…`, `test_no_lookahead…`); `make test T=backend/tests/unit/engines/zone_reader` → FAIL (unknown params).
- [ ] **Step 2: Write the failing GTI engine tests:**
  - `test_gti_m_and_fake_m_drawn_on_the_neck_close`: a day with a small-then-big M → tag "M", meta rule "T-03"; `_m_day()` (equal tops) with GTI defaults → tag "M FAKE", role neutral; both `avail_at_utc` = breaking bar's end.
  - `test_gti_doji_and_belan_readings`: `_story()` with GTI defaults: minute 20 label "doji: selling absorbed" or its strong/master variant per its range; a belan bar at Demand gets no zone reading.
  - `test_proxy_colours_only_when_switched_on`: `_story()` with `ff=None`: default → no `zr:read:` overlays; `proxy_colors=True` → label on the 80 %-body bar with `meta.proxy`.
  - `test_gti_patterns_reset_each_session`: a 3-flag armed on the last 3 bars of one session and an opposite bar first thing next session → no mark.
  - `test_gti_no_lookahead_and_restart_matches_batch`: the existing loop with GTI defaults plus `stall_marks=True, proxy_colors=True`, cuts 30/70/80 and one at the bar between an M's second top and its break.
- [ ] **Step 3:** Implement params, rules change, engine wiring, drawing, snapshot v2, panel.
- [ ] **Step 4:** `make test T=backend/tests/unit/engines/zone_reader` and `make test T=backend/tests/unit/engines/gti` → PASS, including `test_legacy_settings_reproduce_v1` unchanged.
- [ ] **Step 5:** `make check` → ruff, format, mypy, full pytest green.
- [ ] **Step 6:** Docs: `docs/engines/zone-reader.md` gets a "GTI rules (version 2)" section: each rule, its params and fidelity tags, overlay ids, defaults, what is not done (morning-star-as-4-flag, inverted-hammer label: C-03 already holds because a shooting-star shape never gets a bullish reading). `docs/STATE.md`: READER row → version 2 note, Interfaces line for `nifty.engines.gti`, Deviations: W = three attempts (T-05) and two-attempt W = FAKE; M = small-then-big (T-03); new marks share the `zr:pat:` switch instead of new UI switches (no web change).
- [ ] **Step 7:** Commit `GTI: zone_reader version 2 (GTI M/W, candles, flags, stall, double trap, proxy colour)`.

### Task 6: Descriptive report of the new marks on stored sessions

**Files:**
- Create: `docs/research/gti-zone-reader-marks.md`
- Scratch (not committed): `/tmp/claude-1000/s/592268724623/scratchpad/zr_marks.py`

- [ ] **Step 1:** Scratch script: load NIFTY 50 3m bars for all stored sessions and futures flow where present (the loaders `run-engine` uses), `run_batch("pine.zone_reader", {}, …)` with defaults and with `proxy_colors=True, stall_marks=True`; per `meta.rule`/kind (and fake/whale/shark) count marks and the close-to-close move over the next 5 and 10 bars in the mark's direction (`d`; M = −1, W = +1), with counts of sessions with/without flow.
- [ ] **Step 2:** Write the report: tables per mark, data range, proxy vs real-flow kept separate, header line "Descriptive only: no costs, no held-out split, not a test of an edge."
- [ ] **Step 3:** Commit `GTI: zone_reader marks on stored sessions (descriptive)`; update `docs/STATE.md` open issues with a one-line summary, then stop for the user's review.

# Ghost Map Phase 3 step 1 (OI, IV, moon calendar) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add T-10, T-11, `c_oi`, S-07 and the K-01..K-04 calendar tie-break to `research.ghost_map`, all OFF by
default, fed by futures OI and ATM IV per minute from the stored ticks.

**Architecture:** Two new per-minute inputs (`fut_oi_1m`, `atm_iv_1m`) flow from new DB loaders through
`EngineContext` / the runner (additive, optional) into Ghost Map. Pure helpers live in new
`ghost_map/oi.py` (OI build-up, pole-and-flag, IV rank) and `ghost_map/moon.py` (computed lunar positions,
calendar bias); `core.py` wires them behind switches.

**Tech Stack:** Python 3.12, pydantic, SQLAlchemy, pytest (`-m db` for DB tests), ruff, mypy. No new dependency.

**Spec:** `docs/superpowers/specs/2026-12-21-ghost-map-phase-3-step-1-design.md`

## Global Constraints
- Every new switch defaults OFF; `tests/unit/engines/ghost_map/test_golden.py` stays green, golden file untouched.
- Engine version "3" → "4".
- Never guess OI or IV: a missing minute is n/a and a rule needing it does not fire.
- Calendar is never a trigger and never a score item; tie-break only (P-07).
- Do not modify `pine.ladder_zones`, `pine.flow_candles`, `pine.zone_reader`, `research.scalp_map`, `gti.*`.
- Shared-code change limited to: `engines/context.py`, `engines/runner.py`, `cli.py` (backtest inputs),
  `worker/handlers.py`, `db/strategy_test.py`. Live (`engines/live.py`, collector) unchanged: n/a live.
- No network in tests; snapshots JSON-safe (`allow_nan=False`: use `pk.enc`/`dec`, ISO strings).
- mypy on tests: build params with `GhostParams.model_validate({...})`; typed defs, no lambdas.
- Commits end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`; never commit the four GTI docs.

## Review Focus
- ΔOI across a session boundary or a contract roll: must be n/a, never a huge fake build-up (Task 3 test).
- A session with no ATM IV (expiry gaps, missing options): S-07 n/a, nothing added to the IV history (Task 3).
- Lunar event near IST midnight: belongs to the IST date it falls on (Task 4 test).
- Restart with OI / IV inputs and every Phase 3 switch on equals batch (Task 5 test).
- Other engines and runs without the new inputs behave exactly as before (Task 2: full suite green).

---

### Task 1: OI and ATM IV loaders

**Files:**
- Create: `backend/src/nifty/db/fut_oi.py`
- Test: `backend/tests/test_fut_oi.py` (`pytestmark = pytest.mark.db`, fixtures from `tests/test_fut_volume.py`
  and `tests/test_fut_flow.py`; IV via the `seeded` fixture pattern in `tests/test_context_api.py`)

**Interfaces:**
- Produces: `fut_oi_1m(conn, start, end, cal, roll="nearest") -> dict[datetime, float]` (minute start →
  last tick `oi` in that minute, only the session's chosen contract via `fut_contracts`, as `fut_flow_1m`);
  `fut_oi_for(conn, ins, bars, cal, roll="nearest") -> dict[datetime, float] | None` (None unless an INDEX);
  `atm_iv_for(conn, ins, bars, cal) -> dict[datetime, float] | None` (per session `load_day(conn, "NIFTY", d,
  now=session end)` + `build_series(inp, ContextParams())`; minute → mean of the non-None `ce.iv` / `pe.iv`
  of its State; minutes with neither are absent).

- [ ] **Step 1: Write failing tests** `test_oi_loader_takes_last_oi_per_minute_of_the_sessions_contract`
  (ticks on NOV and DEC, NOV is the session's pick: keys = NOV's minutes, value = the last tick's oi in each),
  `test_oi_for_non_index_is_none`, `test_atm_iv_for_seeded_day` (every value 1 < iv < 200, keys are minute
  starts inside the session, no key without an IV).
- [ ] **Step 2:** `make test T=tests/test_fut_oi.py` → FAIL (module missing).
- [ ] **Step 3:** Implement `db/fut_oi.py` (SQL like `fut_flow._SQL` selecting `oi`).
- [ ] **Step 4:** `make test T=tests/test_fut_oi.py` → PASS.
- [ ] **Step 5:** Commit `Ghost Map Phase 3: futures OI and ATM IV per minute loaders`.

### Task 2: Engine context and runner inputs

**Files:**
- Modify: `backend/src/nifty/engines/context.py`, `backend/src/nifty/engines/runner.py`,
  `backend/src/nifty/cli.py` (backtest, next to `fut_flow_1m=`), `backend/src/nifty/worker/handlers.py`
- Test: `backend/tests/unit/engines/test_context_oi_iv.py`

**Interfaces:**
- Consumes: Task 1 loaders.
- Produces: `EngineContext(..., fut_oi_1m: dict[datetime, float] | None = None, atm_iv_1m: dict[datetime,
  float] | None = None)`; `ctx.oi(bar) -> float | None` and `ctx.atm_iv(bar) -> float | None`: the value at the
  latest minute inside `[bar_start, bar_end)` that has one, else None. Same two keywords on `run_batch` and
  `run_incremental` (so `run_with_restart`), passed to the context.

- [ ] **Step 1: Write failing tests** `test_oi_reads_the_bars_latest_minute` (3m bar, OI at minutes 0 and 1
  only → minute 1's value), `test_missing_is_none`, `test_runner_passes_oi_and_iv` (a tiny test engine or
  `research.ghost_map` run with dicts does not raise and the context holds them).
- [ ] **Step 2:** run → FAIL. **Step 3:** implement. **Step 4:** `make check` → all ok (other engines unchanged).
- [ ] **Step 5:** Commit `Engine context: optional futures OI and ATM IV per minute`.

### Task 3: OI helpers, pole-and-flag, IV rank

**Files:**
- Create: `backend/src/nifty/engines/ghost_map/oi.py`
- Test: `backend/tests/unit/engines/ghost_map/test_oi.py`

**Interfaces:**
- Produces:
  - `build_dir(oi_now, oi_then, c_now, c_then) -> int`: +1 when ΔOI > 0 and close up, −1 when ΔOI > 0 and close
    down, 0 otherwise or any input NaN/None.
  - `OiWin(n: int)`: `update(day, oi, c) -> int` (build_dir over the last n bars of the same session; 0 until
    n + 1 bars of that session have OI; a new session or a None OI clears the window); `state`/`load`.
  - `PoleFlag(pole_min=3, pole_atr=1.5, flag_max=8, retrace=0.5)`: `step(day, t, o, h, lo, c, atr, oi) ->
    FlagBreak | None`; `FlagBreak(d, t, brk, flag_hi, flag_lo, risk_f, doi)` with `doi` = OI(break bar) − OI(pole
    start), NaN when either is missing; resets each session; `state`/`load`.
  - `IvRank(hist=60, min_n=60, pct=20)`: `add(day_iv: float | None) -> bool | None` (True when at or under the
    pct-th percentile of the stored history, None before min_n or when `day_iv` is None; None adds nothing);
    `state`/`load`.

- [ ] **Step 1: Write failing tests** `test_build_dir` (four sign cases + NaN → 0),
  `test_oi_window_never_spans_sessions` (big OI jump at a new day → 0 for the first n bars),
  `test_pole_flag_break_up` (4 bars rising 2·ATR, 3 bars drifting back 30 %, a close above the flag high →
  d = +1, `brk` = that close, `risk_f` = brk − flag_lo), `test_pole_flag_retrace_too_deep_is_none` (60 %),
  `test_iv_rank_na_then_rank` (None before min_n; None day adds nothing), `test_state_round_trips`.
- [ ] **Step 2:** run → FAIL. **Step 3:** implement. **Step 4:** PASS.
- [ ] **Step 5:** Commit `Ghost Map Phase 3: OI build-up, pole-and-flag, IV rank`.

### Task 4: Moon calendar (computed)

**Files:**
- Create: `backend/src/nifty/engines/ghost_map/moon.py`
- Test: `backend/tests/unit/engines/ghost_map/test_moon.py`

**Interfaces:**
- Produces:
  - `moon_lon(t: datetime) -> float` (tropical, degrees, Meeus ch. 47 main terms, ≤ 0.5° error);
    `sun_lon(t) -> float` (Meeus ch. 25 low precision); `ayanamsa(t) -> float` (Lahiri, linear:
    23.853° at 2000-01-01 + 50.29″ a year); `moon_sid(t) = (moon_lon − ayanamsa) mod 360`.
  - `lunar_event(d: date) -> str | None`: "amavasya" / "purnima" when the new / full moon instant (elongation 0 /
    180, found by bisection) falls on IST date `d`.
  - `CalBias()`: `day(d: date, open_: float, close: float, high: float, low20: float) -> tuple[int, str | None]`
    returns `(cal_bias, note)` per K-01 (Panchak = `moon_sid` at 09:15 IST in [300, 360) and close > 1.01·low20 →
    −1), K-02 (Panchak window closed ≥ its start close → −1 on the next Amavasya ±1 session), K-04 (a higher
    high within 3 sessions after Purnima → −1), K-03 note "confusing day" (Amavasya within 10 days before a
    Panchak start); `state`/`load`.

- [ ] **Step 1: Write failing tests** `test_known_lunations` (new moon 2024-01-11 11:57 UTC and 2025-01-29 12:36
  UTC, full moon 2024-01-25 17:54 UTC: `lunar_event` gives that IST date and elongation within 1° at the
  instant), `test_event_near_ist_midnight_uses_ist_date` (full moon 2025-01-13 22:27 UTC → IST 2025-01-14),
  `test_ayanamsa_2024` (24.1°–24.25° on 2024-06-01), `test_k01_needs_panchak_and_not_a_bottom`,
  `test_k04_higher_high_after_purnima`, `test_state_round_trips`.
- [ ] **Step 2:** run → FAIL. **Step 3:** implement. **Step 4:** PASS.
- [ ] **Step 5:** Commit `Ghost Map Phase 3: computed moon calendar bias (K-01..K-04)`.

### Task 5: Params, core and engine wiring

**Files:**
- Modify: `backend/src/nifty/engines/ghost_map/{params,core,engine,setups}.py`
- Test: `backend/tests/unit/engines/ghost_map/test_phase3.py`

**Interfaces:**
- Consumes: Tasks 2–4.
- Produces params (all OFF / [G]): `oi_score` False, `oi_bars` 5, `use_t10` False, `use_t11` False,
  `t10_r` 3.0, `pole_min` 3, `pole_atr` 1.5, `flag_max` 8, `flag_retrace` 0.5, `use_s07` False, `iv_hist` 60,
  `iv_min` 60 (ge 2), `iv_pct` 20.0, `cal_on` False. `BarIn` gains `oi: float | None = None`,
  `atm_iv: float | None = None` (filled by `engine._bar_in` from `ctx.oi` / `ctx.atm_iv`).
- Behaviour: score item "oi" when `oi_score` and `OiWin` dir == d; T-10 veto reason "T-10 real flag, no
  chase" on BREAK candidates with d == break d on the break bar (break with doi > 0 and structure == d), then
  a FADE candidate "T-10" against d once price reaches brk + d·t10_r·risk_f and a reversal (BE/SE hit or
  read == −d) shows: stop order at the reversal bar's far end, stop `sl_buf` beyond the other, target next zone;
  "T-11" short when a bar closes back inside the flag after an up-break with doi < 0: stop order at the bar's
  low, stop break high + `sl_buf`, target the next-next zone below; S-07: opening IV (mean 09:15–09:30) fed to
  `IvRank` at 09:30, breakout day ORs into `comp2`; calendar: equal-score opposite clean candidates → keep
  the one matching `cal_bias`. Panel rows "Futures OI (5 bars)", "ATM IV (open, percentile)",
  "Moon (computed)" when their switch is on. Version "4".

- [ ] **Step 1: Write failing tests** `test_phase_3_defaults_off`, `test_everything_on_restarts_like_batch`
  (synthetic `fut_oi_1m` / `atm_iv_1m` dicts on `market(30, seed=5, flow_days=10)`, `iv_min` 3, cut at half
  and at −300), `test_oi_rules_silent_without_oi` (no "T-10"/"T-11" setups, no "oi" item),
  `test_oi_item_appears` (`min_conf` 0, rising synthetic OI), `test_calendar_breaks_ties_only` (unit on the
  tie-break helper: equal scores → matching side kept; unequal → unchanged), panel labels present.
- [ ] **Step 2:** run → FAIL. **Step 3:** implement. **Step 4:** ghost_map tests incl. `test_golden.py` PASS.
- [ ] **Step 5:** Commit `Ghost Map Phase 3: OI, IV and calendar rules wired (v4, off by default)`.

### Task 6: Strategy test, docs, review

**Files:**
- Modify: `backend/src/nifty/db/strategy_test.py` (`run_ghost_map` passes `fut_oi_1m` / `atm_iv_1m`),
  `docs/engines/ghost-map.md`, `docs/STATE.md`, `docs/research/ghost-map-phase-2-recommendation.md` (new
  "Phase 3 step 1 results" section, plain words)

- [ ] **Step 1:** Run `strategy-test --ghost-map --set "oi:oi_score=true" --set "flags:use_t10=true,use_t11=true"
  --set "s07:use_s07=true,iv_min=10" --set "calendar:cal_on=true"`; plus a descriptive count of Phase 3
  candidates on the tick sessions.
- [ ] **Step 2:** Write results, engine doc section, STATE row / interfaces / deviations.
- [ ] **Step 3:** `make check` → all ok.
- [ ] **Step 4:** Commit `Ghost Map Phase 3 step 1: strategy test, docs, STATE`.
- [ ] **Step 5:** One final opus reviewer; fix Critical / Important test-first; report rulings and deferred minors.

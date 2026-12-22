# Ghost Map Phase 3 step 2 (heavyweight stock data, X-10) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Record six heavyweight NIFTY 50 stocks (1m bars, live and ~3 years of history) and add the
course's X-10 rule to `research.ghost_map` behind `use_x10` (off by default).

**Architecture:** A `HEAVYWEIGHTS` setting drives three places: the instrument master keeps those NSE EQ
rows, the collector adds them as side feeds exactly like India VIX, and a CLI helper backfills them. For
Ghost Map, a DB loader returns per-stock minute series in compact numpy arrays (`StockSeries`), passed
through `EngineContext` / the runner like `fut_oi_1m`; the context aggregates each stock's minutes inside a
chart bar to OHLC; a new `ghost_map/x10.py` keeps one weekly `ZoneTrack` per stock; `core.py` arms a
session-long bearish lean and adds score item `"x10"` to shorts.

**Tech Stack:** Python 3.12, pydantic / pydantic-settings, SQLAlchemy, numpy (already a dependency),
pytest (`-m db` for DB tests), ruff, mypy. No new dependency.

**Spec:** `docs/superpowers/specs/2026-12-21-ghost-map-phase-3-step-2-design.md`

## Global Constraints
- H-01, breadth and index weights are NOT built; no weights stored or guessed.
- Default stock list, verbatim: `HDFCBANK,ICICIBANK,RELIANCE,INFY,BHARTIARTL,TCS` — "our pick: top 5 by
  index weight (estimate) plus TCS, the course's X-10 example; edit to change".
- Collector: stocks as VIX — FULL mode, 1m bars only (no tick rows), gap backfill on reconnect, no engines,
  not in official closes. A stock missing from the master or without a token is logged and skipped.
- Kite read-only (D19); no network in tests.
- No lookahead: a chart bar sees only stock minutes in its own `[start, end)`.
- `use_x10` defaults OFF; Ghost Map version "4" → "5"; `test_golden.py` green, golden file untouched.
- X-10 adds one score item to shorts only; never a trade on its own, never blocks longs.
- Default Ghost Map runs never load stock data (`needs_stocks(params)` false unless `use_x10`).
- Live chart: X-10 row n/a (no stock input live); `engines/live.py` unchanged.
- Do not modify `pine.ladder_zones`, `pine.flow_candles`, `pine.zone_reader`, `research.scalp_map`, `gti.*`
  (import `gti.zones.ZoneTrack`, `BUYZ`/`SELLZ` only).
- Memory: no per-minute Python objects for stock data; numpy arrays only.
- mypy on tests: `GhostParams.model_validate({...})`; typed defs, no lambdas. Snapshots JSON-safe.
- Commits end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`; never commit the four GTI docs
  or `.env`. Push only when the user asks.

## Review Focus
- A stock with missing minutes inside a chart bar (halt, late start, gap): that stock is n/a for that bar,
  its zone tracker is not fed a fake bar (Task 3 test `test_stock_ohlc_missing_minutes_is_absent`).
- A stock's first, partial week or before `w_atr_len` whole weeks: no weekly zones, never "at resistance"
  (Task 4 test `test_no_zones_before_warmup`).
- Restart with stock input and `use_x10` on equals batch (Task 5 test).
- A heavyweight absent from the master or without a token: collector starts and records the rest
  (Task 1 test).
- Default runs and every other engine behave exactly as before; no stock load (Task 5 test + full suite).

---

### Task 1: Setting, instrument master rows, collector feeds

**Files:**
- Modify: `backend/src/nifty/config.py`, `.env.example`, `backend/src/nifty/marketdata/kite/master.py`,
  `backend/src/nifty/db/kite.py` (the `parse_master` call), `backend/src/nifty/cli.py` (kite-smoke
  `parse_master` call), `backend/src/nifty/collector/kite_run.py`
- Test: `backend/tests/unit/kite/test_master.py`, `backend/tests/test_config.py`,
  `backend/tests/unit/collector/test_kite_run_vix.py` (add heavyweight tests beside the VIX ones)

**Interfaces:**
- Produces: `Settings.heavyweights: str` (default above) and property `Settings.heavyweight_list -> list[str]`
  (stripped, upper-case, empty items dropped);
  `parse_master(text, version=None, stocks: Collection[str] = ()) -> list[Instrument]` — also keeps rows with
  `exchange == "NSE"`, `instrument_type == "EQ"`, tradingsymbol in `stocks` as `Instrument(instrument_type="EQ",
  underlying=None, instrument_id=instrument_id("NSE", sym))`;
  `heavyweight_feeds(ins: list[Instrument], symbols: Sequence[str]) -> list[Instrument]` in `kite_run.py`
  (NSE EQ rows with a token, in `symbols` order; logs a warning per missing symbol).

- [ ] **Step 1: Write failing tests**
  - `test_heavyweights_default`: `Settings(_env_file=None).heavyweight_list ==
    ["HDFCBANK","ICICIBANK","RELIANCE","INFY","BHARTIARTL","TCS"]`; `" tcs, ,infy "` → `["TCS","INFY"]`.
  - `test_master_keeps_listed_stocks_only`: dump with NSE EQ rows TCS, WIPRO and a BSE EQ TCS row;
    `parse_master(text, stocks=["TCS"])` has exactly one EQ instrument, `kite:NSE:TCS`, `underlying is None`;
    without `stocks` no EQ rows (existing index / derivative rows unchanged).
  - `test_heavyweight_feeds_order_and_skips`: symbols `["INFY","TCS","XYZ"]`, TCS without token →
    returns `[INFY]` only.
- [ ] **Step 2:** `make test T="tests/test_config.py tests/unit/kite/test_master.py tests/unit/collector/test_kite_run_vix.py"` → FAIL.
- [ ] **Step 3:** Implement. `db/kite.py` and the kite-smoke call pass `stocks=get_settings().heavyweight_list`.
  In `run()`, after the VIX feed: `for st in heavyweight_feeds(ins, s.heavyweight_list): pipe.add_feed(st);
  tokens[...] = ...`; append them to `history_feeds` after VIX; not to `close_feeds`. `.env.example`:
  `HEAVYWEIGHTS=HDFCBANK,ICICIBANK,RELIANCE,INFY,BHARTIARTL,TCS` with the comment from Global Constraints.
- [ ] **Step 4:** same command → PASS; `make check` green.
- [ ] **Step 5:** Commit `Heavyweight stocks: setting, instrument master rows, collector side feeds`.

### Task 2: History backfill helper

**Files:**
- Modify: `backend/src/nifty/cli.py`
- Test: `backend/tests/unit/test_cli_heavyweights.py`

**Interfaces:**
- Consumes: `Settings.heavyweight_list`; `worker.handlers.kite_backfill(conn, {"symbol", "from_date", "to_date"}) -> str`.
- Produces: CLI `kite-backfill-heavyweights --from-date YYYY-MM-DD --to-date YYYY-MM-DD`; function
  `_kite_backfill_heavyweights(a) -> int` printing one line per symbol `"<SYM>: <kite_backfill result>"` or
  `"<SYM>: FAIL <error>"`; returns 0 if every symbol succeeded, else 2; one failure does not stop the rest.

- [ ] **Step 1: Write failing test** `test_backfill_loops_every_symbol_and_continues_after_a_failure`:
  monkeypatch `nifty.worker.handlers.kite_backfill` (raises `ValueError` for INFY, returns "10 bars" for the
  rest), `get_engine` to a dummy with `begin()` context manager, settings list `["TCS","INFY"]`; output
  has `TCS: 10 bars` and `INFY: FAIL`; return code 2.
- [ ] **Step 2:** `make test T=tests/unit/test_cli_heavyweights.py` → FAIL.
- [ ] **Step 3:** Implement (one transaction per symbol, so a failure keeps earlier symbols stored).
- [ ] **Step 4:** → PASS.
- [ ] **Step 5:** Commit `Heavyweight stocks: kite-backfill-heavyweights helper`.

### Task 3: Stock series loader, engine context and runner input

**Files:**
- Modify: `backend/src/nifty/engines/context.py`, `backend/src/nifty/engines/runner.py`
- Create: `backend/src/nifty/db/stocks.py`
- Test: `backend/tests/unit/engines/test_context_stocks.py`, `backend/tests/test_stocks.py` (`-m db`, bar
  fixtures as `tests/test_fut_volume.py`)

**Interfaces:**
- Produces:
  - `StockSeries` (frozen dataclass in `engines/context.py`): `t: np.ndarray` (int64 epoch seconds of minute
    starts, sorted), `o, h, l, c: np.ndarray` (float64); method `ohlc(start: datetime, end: datetime) ->
    tuple[float, float, float, float] | None` — minutes with `start <= t < end` (bisect via
    `np.searchsorted`): first o, max h, min l, last c; None when none.
  - `EngineContext(..., stocks: dict[str, StockSeries] | None = None)`; `ctx.stocks_ohlc(bar) ->
    dict[str, tuple[float, float, float, float]]` (symbols with data in the bar; `{}` without input).
  - `run_batch` / `run_incremental` / `_Run` kwarg `stocks: dict[str, StockSeries] | None = None`; restart
    passes it on.
  - `db.stocks.stock_series(conn, symbols: Sequence[str], start: datetime, end: datetime) ->
    dict[str, StockSeries]` (stored `1m` bars of `kite:NSE:<SYM>`, symbols with no bars omitted);
    `stocks_for(conn, ins, bars) -> dict[str, Any]` → `{"stocks": stock_series(conn,
    get_settings().heavyweight_list, bars[0].bar_start_utc, bars[-1].bar_end_utc)}` for an INDEX with bars,
    else `{"stocks": None}`.

- [ ] **Step 1: Write failing tests**
  - `test_stock_ohlc_aggregates_minutes_in_bar`: minutes 09:15..09:17 → 3m bar 09:15 gives
    (o of 09:15, max h, min l, c of 09:17); the 09:18 minute is not included.
  - `test_stock_ohlc_missing_minutes_is_absent`: no minute in the bar → symbol absent from `stocks_ohlc`.
  - `test_runner_passes_stocks_through_restart`: a probe engine recording `ctx.stocks_ohlc(bar)` per bar,
    `run_with_restart(..., stocks=...)` equals `run_batch` output.
  - DB: `test_stock_series_loads_only_listed_symbols_in_range`, `test_stocks_for_non_index_is_none`.
- [ ] **Step 2:** `make test T="tests/unit/engines/test_context_stocks.py tests/test_stocks.py"` → FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** → PASS; `make check` green (other engines unaffected).
- [ ] **Step 5:** Commit `Engine context: optional heavyweight stock series per minute`.

### Task 4: X-10 helper

**Files:**
- Create: `backend/src/nifty/engines/ghost_map/x10.py`
- Test: `backend/tests/unit/engines/ghost_map/test_x10.py`

**Interfaces:**
- Consumes: `gti.zones.ZoneTrack(d_atr_len, d_slope, w_atr_len, w_slope, method, vp_bin_pts)`, `SELLZ`.
- Produces: `class HeavyRes(d_atr_len, d_slope, w_atr_len, w_slope, method, vp_bin_pts)` with
  `step(day: str, ohlc: Mapping[str, tuple[float, float, float, float]]) -> list[str] | None` — feeds each
  stock's own `ZoneTrack` (vol None) and returns the sorted symbols whose bar overlaps its weekly `supply`
  or `supply_target` zone; `None` when `ohlc` is empty (no stock data: n/a); `state()` / `load()` JSON-safe.

- [ ] **Step 1: Write failing tests**
  - `test_no_zones_before_warmup`: fewer than `w_atr_len` whole weeks → `[]`, never a symbol.
  - `test_at_res_when_bar_touches_weekly_supply`: after warm-up, a bar overlapping the stock's
    `week_zones["supply"]` → `["TCS"]`; a bar below every sell zone → `[]`.
  - `test_each_stock_has_its_own_zones`: TCS and INFY at different price levels; only the one touching its
    own supply is returned.
  - `test_empty_input_is_na`: `step(day, {}) is None`.
  - `test_state_round_trips`: `json.dumps(state, allow_nan=False)` works; a loaded copy continues identically.
- [ ] **Step 2:** `make test T=tests/unit/engines/ghost_map/test_x10.py` → FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** → PASS.
- [ ] **Step 5:** Commit `Ghost Map Phase 3: heavyweight weekly resistance helper (X-10)`.

### Task 5: X-10 in Ghost Map, call sites

**Files:**
- Modify: `backend/src/nifty/engines/ghost_map/params.py`, `core.py`, `engine.py`,
  `backend/src/nifty/cli.py`, `backend/src/nifty/worker/handlers.py`, `backend/src/nifty/db/strategy_test.py`
- Test: `backend/tests/unit/engines/ghost_map/test_x10_engine.py`

**Interfaces:**
- Consumes: Tasks 3 and 4.
- Produces: `GhostParams.use_x10: bool = False` (title "X-10: heavyweight at weekly resistance (computed)");
  `BarIn.stocks: dict[str, tuple[float, float, float, float]]` (default empty); `GhostCore.hw =
  HeavyRes(...)` with Nifty's weekly settings; P30 keys `x10` (bool, the lean) and `hw` (list[str] | None);
  `_extras` adds `"x10"` when `d < 0` and the lean is on; `last["x10"] = [hw, lean]`;
  `GhostMap.needs_stocks(params) -> bool` (static, `use_x10`); version "5".
- Rule, evaluated each bar when `use_x10` (after `zt.step`, so the day high includes this bar):
  lean turns on when `hw` is non-empty AND the Nifty bar overlaps a daily `SELLZ` zone (`zt.day_zones`) AND
  `col == BLUE` AND `b.h >= zt.d[1]` (the bar makes the session high so far); it stays on until the session
  ends (`_roll` clears it; the trackers persist).
- Panel row when `use_x10`: label "Heavyweights at weekly resistance"; value "n/a (no stock data)" when
  `hw is None`, else `", ".join(hw) or "none"`, plus `"; X-10 lean on"` while armed.
- Call sites: as `needs_fut_oi` — `wants_stocks = needs_stocks(params)`; `**(stocks_for(conn, ins, bars)
  if wants_stocks else {})`. Strategy test: load `stocks_for(conn, ins, ok)` once if any run needs it and pass
  it to the price-only and futures-flow runs of those params.

- [ ] **Step 1: Write failing tests** (synthetic market from `test_engine.market`, stock series built from
  the index bars scaled, e.g. TCS = index × 0.4, INFY = index × 0.2)
  - `test_x10_default_off_and_not_loaded`: `GhostParams.model_validate({}).use_x10 is False`;
    `not GhostMap.needs_stocks({})`; `GhostMap.needs_stocks({"use_x10": True})`.
  - `test_x10_restarts_like_batch`: `use_x10` + `min_conf` 0, two cuts → trades, plots, panel, events
    (type, bar, payload) equal.
  - `test_x10_silent_without_stock_data`: `use_x10` on, no `stocks` → no `"x10"` item; panel value
    "n/a (no stock data)".
  - `test_x10_item_only_on_shorts`: with stocks, any signal carrying `"x10"` has direction short; at least one
    such signal exists (choose seed / scaling so it does; assert it).
  - `test_x10_lean_needs_all_three` (core-level, `SimpleNamespace` stubs as in `test_phase3`'s T-11 test, or
    a helper `x10_lean(hw, at_day_sell, col, h, day_high) -> bool` in `core.py` tested directly): false when
    any one input fails.
- [ ] **Step 2:** `make test T=tests/unit/engines/ghost_map/test_x10_engine.py` → FAIL.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** → PASS; `make test T=tests/unit/engines/ghost_map` (golden green); `make check` green.
- [ ] **Step 5:** Commit `Ghost Map Phase 3: X-10 heavyweight lean (v5, off by default)`.

### Task 6: Data, strategy test, docs

**Files:**
- Modify: `docs/engines/ghost-map.md`, `docs/STATE.md`, `docs/research/ghost-map-phase-2-recommendation.md`

- [ ] **Step 1:** Refresh the instrument master (`cd backend && ../.venv/bin/python -m nifty.cli
  kite-instruments`) and confirm the six EQ rows: `make db-q Q="select tradingsymbol from instruments where
  instrument_type='EQ'"` → 6 rows. Needs today's Kite token in the dev DB (copied from main per the dev-instance
  routine); if absent, record "history pending: user action" in STATE and skip to Step 4.
- [ ] **Step 2:** `kite-backfill-heavyweights --from-date <first index session> --to-date <today>`; record per
  stock bars stored and first/last date.
- [ ] **Step 3:** Strategy test: `--ghost-map --set "x10:use_x10=true"` (plus the defaults row) → record trades,
  win rate, average points, verdict, and how many signals carried `"x10"`.
- [ ] **Step 4:** Docs: ghost-map.md "Phase 3 step 2" section (data, rule as built, panel row, live n/a,
  limits: our stock list, no corporate-action adjustment check); STATE.md GM-3b row, interfaces, deviations,
  `next_chunk` = user review of GM-3b; recommendation doc "Phase 3 step 2 results" in plain words, no edge claim.
  The collector picks up the stocks at its next restart (say so; do not restart the user's collector).
- [ ] **Step 5:** `make check` green; commit `Ghost Map Phase 3 step 2: data, strategy test, docs, STATE`.

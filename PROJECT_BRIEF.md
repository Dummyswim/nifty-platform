# NIFTY Platform: complete project brief

**Written:** 2026-12-09 (IST).

This brief is for an agent that cannot see the code. It covers the whole programme (three repositories), what this
platform is, how it was built, its architecture, data capture, database, engines and their exact rules, options and
market-context logic, research tooling and every result, operations, decisions, the freeze, and open issues. Section 18 follows the data path stage by stage (received → parsed →
built → stored → fed → computed → published → read) and walks through every indicator's conditions: when and why each
passes or fails.
The research lab that now uses this platform's data has its own brief: `../nifty-lab/PROJECT_BRIEF.md`.

---

## 0. The two checkouts

Both checkouts below are the same GitHub repo. Since 2026-12-12 `main` and `main2` point at the same commit
(main merged into main2, then main fast-forwarded), so this section covers both.

| | Dev (`~/projects/sunrise/nifty-platform-dev`) | Prod (`~/projects/sunrise/nifty-platform`) |
|---|---|---|
| Role | Its live collector writes the **`nifty_dev`** database, the **only source of forward data for `nifty-lab`**. It must run every trading session | The app the user charts and paper-trades with during the session. Its collector writes the **`nifty`** database. `nifty-lab` does **not** read it |
| Branch | `main2` | `main` |
| Ports | API :8001, web :8081, own Redis :6380 (`Makefile.local` target `start-dev`; pub/sub ignores Redis db numbers, so sharing prod's 6379 would mix live channels) | API :8000, web :8080, Redis :6379 (`make start`). The Kite login callback is registered on :8000, so Kite logins land here |
| Python | repo venv `.venv` (Python 3.14 on WSL Ubuntu 26.04); `Makefile.local` sets `PY`/`PIP` to it | repo venv `.venv`; `Makefile.local` sets `PY`/`PIP` to it |
| Database size | `nifty_dev` 15 GB on 9 Dec; records ~248 option contracts per side | `nifty` 8.8 GB on 7 Dec; records ~93 option contracts per side |

Freeze: `main2` was frozen at tag `main2-freeze-2026-12-07` (= commit `c382519`). Added since: DEPTH (5-level depth,
migration 0011), SMAP (`research.scalp_map`, at the user's request, 2026-12-11), the collector crash fix (`main`'s
`f981d1b`, same patch as `0b21e75`), the storage note in `docs/TODO.md`, and committed files that used to be local:
`data/exports/nifty_2026-12-01_04/` (market-context research export), `scripts/research/` (GTI confluence and pause
candle tests), `prompts/C18_rescore_pass_rule_brief.md`, `tools/backup_to_pcloud.sh` (daily backup, §4) and
`pinescriptcollection/` (vendor Pine scripts). `.superpowers/` is git-ignored. Allowed changes: data-capture fixes
only; new research work goes to `nifty-lab`.

---

## 1. The programme: three repositories, one question

| Directory | What it is | Branch / state | Database |
|---|---|---|---|
| `nifty-platform` | Prod instance of this web app + its live collector | `main`, same commit as `main2` since 2026-12-12 (see §0) | `nifty` (8.8 GB on 7 Dec) |
| `nifty-platform-dev` | Dev instance | `main2`, frozen + depth + SMAP; same commit as `main` since 2026-12-12 | `nifty_dev` (11 GB on 7 Dec, 15 GB on 9 Dec) |
| `nifty-lab` | Measurement lab: snapshots, labels, costs, walk-forward, pre-registration, live shadow | `main` | reads `nifty_dev` via read-only role `lab_ro` |

GitHub remote of both platform checkouts: one private repo (`origin`, branches `main`, `main2`, `balu-v3`,
`balu-v31`, `feat/option-buy-suggestion`, and remote feature branches). Hardware: one laptop, Linux (WSL Ubuntu
26.04), i7, 32 GB RAM, RTX 4050 (unused), 334 GB disk.

**The question all three serve:** can a NIFTY 50 options buyer repeatedly make ≥ +10 option points per trade, net of
costs, from information available at decision time? The platform was built to chart, port indicator scripts and
backtest them. Every rule it tested failed. On 7 Dec 2026 the user froze it, kept its collector alive, and moved the
question to `nifty-lab`, which so far finds that price history predicts *how much* NIFTY moves but not *which way*
(direction AUC 0.51), and is waiting for ~60 recorded sessions of flow/OI/IV/depth data (≈ 19 Feb 2027).

---

## 2. What the platform is

A self-hosted, single-user, **read-only** research web app for NIFTY 50 (and SENSEX) and their options, "TradingView-like":

- **Python quant core** (`backend/src/nifty/`): data contracts, Kite client, live collector, incremental indicator
  engines (Pine Script ports and research engines), execution/backtest semantics, analytics, options maths,
  market-context logic.
- **FastAPI** API + WebSocket stream; **worker** process for jobs; **Postgres 18.7 + TimescaleDB 2.32.1** as the
  source of truth; **Redis 8** for pub/sub and cache only.
- **React + TypeScript (Vite SPA)** with lightweight-charts v5 and ECharts.
- **Data:** Zerodha Kite Connect v3 (read-only REST + binary WebSocket) or CSV replay.
- **Safety:** the app **never places, modifies or cancels orders**. No order, GTT or basket endpoint exists; the Kite
  client has an endpoint allowlist; a test greps the source for order endpoints. Research output is labelled
  experimental; "edge not established" is a valid result.

Not verified: Docker (no Docker on the host; compose files exist but were never built), TradingView golden parity
(no golden exports), holiday 2026-11-10.

---

## 3. History and how it was built

Built by AI agents **chunk by chunk** from prompt files in `prompts/` (C00–C23), each with acceptance commands; after
each chunk `docs/STATE.md` was updated and a local commit `Cxx: <title>` made. Agent rules: `AGENTS.md` (§15).
184 commits on `main2`, 2026-11-23 → 2026-12-07.

| Chunk | Delivered |
|---|---|
| C00 | Scaffold (repo layout, make targets, config, auth) |
| C01 | Data core: contracts, IST/UTC time, calendar, CSV/JSON/Kite-candle import, validation, resampling, bars with revisions, snapshots |
| C02 | Engine framework: registry, runner (batch / incremental / restart), EngineContext, pinekit primitives |
| C03 | NVS scalper port (`pine.nvs_scalper`) + BrokerEmulator + parity tooling |
| C04 | Jobs queue, backtests, metrics, exports |
| C05 | Chart UI (candles, timeframes, drawings) |
| C06 | Indicator panel, overlays renderer, replay, backtests/audit pages |
| C07 | Kite REST client, login flow, instrument master |
| C08 | Live collector (WS → ticks → 1m bars → engines → DB → Redis), WS stream to the browser |
| C09–C11 | Balu zone scalper port (`pine.balu_zone`), 15-step bar order |
| C12 | Options: Black-Scholes, chain, recording window, paper mapping |
| C13–C14 | Research engine `research.distance_entry_v1` and research runs (splits, bootstrap, verdict) |
| C15 | Hardening, security tests, handoff docs |
| OBS | "What to buy" badge on NVS/Balu signals; suggested CE/PE rows |
| Multi-pane / SENSEX | 1–3 chart panes, option panes, underlyings registry (NIFTY, SENSEX) |
| Market context (C17-era branches) | India VIX rank, fair premium, OI writing rules, room/gap, plain pop-up alerts, notification bell |
| C16, C16b | Ladder zones `pine.ladder_zones` (rebuild of a vendor "GTI" zone ladder); display only after tests |
| C18 | Pass rule v2 + minimum stop 15 pts |
| C19, C19b | Classic setups (ORB15+VWAP, prev-day break/reject, VWAP pullback): 0/108 pass |
| C20 | `pine.fut_vwap` (index price weighted by NIFTY futures volume); ticks store last qty + total buy/sell qty |
| C21–C21f | Flow candles + bubbles (provisional), next-month future and volume roll, colours, session breaks, per-session MVWAP, guide |
| C22 | IV against the put-call-parity forward |
| BV3 | Balu v3 phase 1 `research.balu_v3` (sweep-and-reclaim) |
| C23 | Price-first market state (BULLISH / BEARISH / CONFLICT / NO CLEAR DIRECTION), watch lines, 10-minute hold |
| DEPTH | `tick_depth` (migration 0011), the first freeze-allowed data-capture change (7 Dec) |
| FROZEN | 7 Dec 2026: `next_chunk: FROZEN`; only data-capture fixes allowed |
| FLOWS | 13 Dec 2026 (user request despite the freeze): writer flows in the context box; the state is price only (no CONFLICT); the OI+IV / Raw OI lines, the BUY line and per-rule pop-ups leave the screen |
| READER | 13 Dec 2026 (user request despite the freeze): `pine.zone_reader` (candle colours by who was active, doji / hammer at the ladder zones, the vendor's rule on each coloured candle, M / W patterns; display only); ladder Weekly POC = the week's open |

Key data milestones: NIFTY 50 1m backfilled from Kite to 2023-12-04 (5 Dec; 739 sessions then); INDIA VIX 1m from
2025-11-27; ticks and option 1m bars from 26 Nov 2026 on both DBs; futures/index ticks and futures 1m with volume from 26 Nov in
`nifty` (prod) but 30 Nov in `nifty_dev` (measured 9 Dec); 5-level depth
from 8 Dec 2026.

---

## 4. Instances and processes

| | Prod (`nifty-platform`, `main`) | Dev (`nifty-platform-dev`, `main2`) |
|---|---|---|
| Start | `make start` / `make start ARGS=--live` | `make start-dev` / `make start-dev ARGS=--live` |
| API / web | 127.0.0.1:8000 / :8080 | :8001 / :8081 |
| Redis | 6379 | 6380 (started by `make redis-dev`, no persistence) |
| Database | `nifty` | `nifty_dev` |
| Kite login | Settings → Connect Kite; Kite redirects to the registered callback `http://127.0.0.1:8000/api/v1/kite/callback` | Same flow, then change 8000 → 8001 in the address bar within ~1 minute, or `make kite-token-from-main` (copies prod's token into the dev DB) |
| Option window recorded | ~93 contracts per side | ~248 per side (wider window), plus depth for every full-mode tick |
| Used by `nifty-lab` | no | **yes** |

`tools/start.py` runs, in one terminal with prefixed logs: migrations, uvicorn API, worker, web (rebuilds the SPA when
sources are newer) and, with `--live`, the Kite collector. Ctrl+C stops everything. The collector only starts if Kite
is already connected, so log in first, then restart with `--live`. The Kite access token expires daily at 06:00 IST
and the login is never automated (decision D19).

Daily backup at 23:30 IST (10:00 Pacific on the laptop clock): `tools/backup_to_pcloud.sh` (untracked, in the prod
folder) via a systemd user timer copies both project folders and dumps both databases (`.dump.zst`, kept 14 days) to
`~/pCloudDrive/Nifty-ubuntu/`; it never copies `.env`.

---

## 5. Architecture

```
 Kite REST/WS (read-only)        CSV import / demo replay
        |                                |
        v                                v
  Collector (ticks -> 1m bars) --> Postgres/Timescale (source of truth: bars, ticks, tick_depth, runs, jobs ...)
        |  \--> engines (incremental on_bar)        ^        ^
        v                                           |        |
      Redis pub/sub (cache + live fan-out)     Worker (jobs: backtest, engine_run, research_run, kite_*)
        |                                           |
        v                                           v
   FastAPI /api/v1/* + /ws/v1/stream  <-------------+      Web (React/TS, lightweight-charts, ECharts)
```

- Quant core packages `contracts, timeutil, engines, execution, analytics` never import `api, db, sqlalchemy,
  fastapi, redis` (tested).
- Losing Redis loses no audit data. The collector status travels through a DB row, so the API needs no Redis.
- Time: UTC (`timestamptz`) internally; Asia/Kolkata only at the edges. Session 09:15–15:30 IST; 1m bars start
  09:15 … 15:29; `bar_start` inclusive, `bar_end` exclusive. The DB server's session time zone is US Pacific, so
  SQL must cast to UTC/IST explicitly.
- Units: suffixes `_pts` (index points), `_prem` (option premium), `_inr`, `_r` (R multiples), `_bps`; float
  subclasses raise `UnitMismatch` when mixed.

### 5.1 Backend package map (`backend/src/nifty/`, ~110 modules)

| Package | Contents |
|---|---|
| `contracts/` | Pydantic models: `Instrument`, `Bar`, `EngineEvent`, `OverlayElement`, `TradeRecord`, `PlotSpec`, units |
| `timeutil.py` | `Calendar` (from `data/calendar.yml`), session bounds, IST helpers |
| `marketdata/` | `validation`, `resample`, `importer`, `flow` (buy/sell classification of futures ticks), `providers/csv_replay`, `kite/` (`client` read-only allowlist + rate limiter, `master` instrument parsing, `provider` historical, `tokens` Fernet encryption) |
| `collector/` | `packets` (binary WS parser incl. depth), `ws` (KiteStream), `bars` (BarBuilder, throttle, watchdog), `service` (Pipeline: ticks + depth batch insert; bar + engine outputs in one transaction then Redis), `kite_run` (feed plan, backfill, reconcile, session closes, option window), `reconcile`, `demo` |
| `engines/` | `base` (registry), `runner`, `context` (EngineContext), `live` (LiveRun), `pinekit/`, `nvs/`, `balu/` (15 step modules), `balu_v3/`, `ladder/`, `fut_vwap/`, `flow/`, `research/` |
| `execution/` | `barriers.resolve_barriers`, `broker.BrokerEmulator` |
| `analytics/` | `metrics`, `export`, `research` (splits, bootstrap, verdict), `strategy_test` (1,351 lines: all rule tests, pass rules v1/v2), `balu_v3_test` |
| `options/` | `bs` (Black-Scholes, IV, parity forward), `chain`, `window`, `paper`, `suggest` |
| `context/` | `params`, `vol`, `writing`, `series`, `trend`, `flows` (market-context panel, state and writer flows) |
| `db/` | SQLAlchemy access per area: `bars, chart, runs, jobs, backtests, kite, live, options, instruments, context, fut_volume, fut_flow, session_closes, research, strategy_test` |
| `api/` | `main` (factory, `/healthz`, `/readyz`), `auth`, `routes`, `chart_routes`, `kite_routes`, `options_routes`, `context_routes`, `research_routes`, `stream` (WS) |
| `worker/` | job loop (`FOR UPDATE SKIP LOCKED`), handlers |
| `parity/` | TradingView export comparators (tiers A/B/C) |
| `underlyings.py` | Registry: NIFTY (NSE/NFO, prefs `indicators`, research targets 10/20, stop 12) and SENSEX (BSE/BFO, prefs `indicators.SENSEX`, targets 30/60, stop 36) |
| `cli.py` | `import-csv, bars, snapshot, run-engine, backtest, parity, kite-instruments, kite-backfill, kite-smoke, set-tick-size, strategy-test, research-counts, demo-replay, hash-password, openapi` |

76 backend test files (pytest, mypy strict, ruff); web tests with vitest; Playwright e2e (`make e2e`) against a
`nifty_test` database. Last full evidence run (24 Nov): 382 passed, 1 skipped, vitest 48 passed.

---

## 6. Data capture (what is recorded, exactly)

### 6.1 Feeds subscribed by the live collector (`python -m nifty.collector`)

Per underlying in the registry (NIFTY, SENSEX):
- the **index** (`kite:NSE:NIFTY 50`, `kite:BSE:SENSEX`) — index packets carry no volume, OI or depth;
- the **front-month future** and (since C21b) the **next-month future**, in **full** mode;
- an **option window**: ATM ± `options.window_steps` strikes (default 5), CE and PE, for the expiry kinds in
  `options.record_kinds` (default all three: current weekly, next weekly, monthly), in **full** mode. A
  `WindowPlanner` re-centres the window whenever the ATM strike moves (adds/removes subscriptions; recorded data
  stays). Max 3,000 instruments per WS connection.

Plus **INDIA VIX** (one feed). The collector writes a status row every 2 s; exits with code 3 on `AUTH_EXPIRED`.

### 6.2 What happens to each tick

- Ticks are batch-inserted into `ticks`; full-mode ticks also write all 5 depth levels into `tick_depth` **in the
  same flush** (since `c58b456`).
- A 1m **bar builder** keyed by exchange timestamp makes 1m bars (volume = delta of the day's cumulative traded
  volume; index volume = `absent`). A provisional bar is published at most every 250 ms (throttle shared by all
  instruments); bars finalize at the minute rollover. A 15 s tick-silence watchdog marks the feed `stale`.
- Enabled engines run on each finalized bar for the index (all intraday timeframes 1m … 1h for `pine.*` engines);
  outputs are persisted and published on Redis `live:<instrument_id>`. Option bars get no engines in the collector.
- An index 1m bar waits up to `FUT_HOLD_S` = 2 s for the same futures minute (for futures-volume VWAP).
- **On every (re)connect:** exponential backoff + jitter, then gap backfill from Kite historical minute candles.
- **EOD reconcile** after 15:35 IST: fetch the day's 1m candles, write differences as `revision + 1` with flag `reconciled`.
- **Morning reconcile** from 08:00 IST: re-fetch the previous session once for every history feed.
- **Official closes:** Kite day-candle closes for each index and INDIA VIX into `session_closes` (60 days at start;
  today's after the session ends; 400 days kept for the 50-day trend pop-up). The official close differs from the
  last trade (NSE uses a 30-minute average); on 2026-11-30 the index feed froze at 15:15 (25,971.55) while the official
  close was 26,150.55.
- Restart: live runs are rebuilt by deleting the run's outputs and replaying the last 5 sessions of stored 1m bars
  (ladder: 60 sessions via `warmup_sessions`).

### 6.3 Tables that hold recorded data

```
ticks(instrument_id, ts_exchange, ts_received, ltp, volume_traded, oi, bid, ask, bid_qty, ask_qty,
      last_qty, total_buy_qty, total_sell_qty)          -- hypertable, 1-day chunks, compressed after 7 days
tick_depth(instrument_id, ts_exchange, ts_received,
      bid_px[5], bid_qty[5], bid_orders[5], ask_px[5], ask_qty[5], ask_orders[5])
                                                         -- arrays best-first; empty level = NULL in all three
                                                         -- hypertable, 1-day chunks, compressed after 7 days
bars(instrument_id, provider, timeframe, bar_start_utc, bar_end_utc, open, high, low, close, volume,
     volume_kind, finalized, received_at_utc, revision, quality_flags)   -- hypertable; PK incl. revision
session_closes(instrument_id, session_date, close, provider, fetched_at)
instruments(...), instrument_masters(version <date>_<sha12>, gzipped daily Kite dump), calendar_days
collector_status(id = 1, data jsonb, updated_at)
```
`last_qty / total_buy_qty / total_sell_qty` exist from migration 0010 (older rows NULL). Older ticks keep only
depth level 1 (in `ticks`).

### 6.4 What is in `nifty_dev` (lab snapshot of 7 Dec, plus nightly logs)

| Series | From | Sessions (7 Dec) |
|---|---|---|
| NIFTY 50 1m (no volume) | 2023-12-04 | 740 (277,177 rows; 1 gap in H1 2024) |
| INDIA VIX 1m | 2025-11-27 | 252 |
| SENSEX 1m | 2026-05-25 | 134 |
| Official closes | 2025-10-29 | 274 |
| NIFTY futures 1m with volume | 2026-11-30 | 6 |
| NIFTY option 1m bars (89 CE + 89 PE traded) | 2026-11-26 | 8 |
| Ticks with bid/ask/OI | 2026-11-26 | 8 (~20 M option ticks) |
| 5-level depth | 2026-12-08 | ~3.3 M rows per session since |

Storage (nightly logs): after 9 Dec `ticks` 4.8 GB (~3.2–3.5 M rows/day), `tick_depth` 3.2 GB (~1.5 GB/session
before compression), `nifty_dev` 15 GB, disk 233 GB free of 334. `plot_points` (5.4 GB) and `overlay_elements`
(1.3 GB) hold regenerable engine chart output. The `main` TODO estimates the disk fills in ≈ 135–185 sessions
(Jun–Aug 2027) and lists options. Timescale compression is **already in place** and was removed from the option list on 9 Dec
(migrations 0007 `ticks` and 0011 `tick_depth`: segment by `instrument_id`, compress after 7 days, job every 12 h;
checked on both DBs: 0 job failures, 4 of 10 `ticks` chunks compressed; re-measure depth after ~16 Dec). The
remaining options: stop tick recording on the prod DB
(dev records a superset), clear regenerable chart output, retention on `tick_depth` only after the lab's depth test
(~Apr 2027).

Kite facts that bound the data: no minute history or OI for **expired** contracts (the option sample grows only by
recording); index tick size is 0 in the Kite master (stored as None; set manually with `set-tick-size --tick 0.05`
for NIFTY, 0.01 for SENSEX — a missing SENSEX tick size crashed the prod collector's morning reconcile on 8 Dec).

---

## 7. Database schema (Alembic 0001–0011)

| Migration | Tables |
|---|---|
| 0001 | `prefs`, timescaledb extension |
| 0002 | `instruments`, `bars` (hypertable, 30-day chunks), `datasets` (snapshots), `calendar_days` |
| 0003 | `engine_configs`, `engine_runs`, `plot_points`, `events`, `overlay_elements` |
| 0004 | `jobs`, `backtests`, `trades` |
| 0005 | `drawings` |
| 0006 | `instrument_masters`, `kite_tokens` (Fernet-encrypted with a key derived from `APP_SECRET_KEY`) |
| 0007 | `ticks` (hypertable), `collector_status` |
| 0008 | `research_runs`, `research_labels` |
| 0009 | `session_closes` |
| 0010 | `ticks.last_qty, total_buy_qty, total_sell_qty` |
| 0011 | `tick_depth` |

Bars are versioned: an upsert identical to any stored revision is a no-op; otherwise a new revision = max + 1.
Snapshots: `snapshot_id = snap_ + sha256(iid|tf|from|to|sha of canonical rows)[:16]`, latest revision per bar.
Jobs: `FOR UPDATE SKIP LOCKED`, heartbeat 10 s, stale after 60 s, max 3 attempts, idempotency key = sha256 of kind +
canonical payload.

---

## 8. Contracts, engines and execution semantics

### 8.1 Engine protocol

Engines are **incremental state machines** on closed bars: `on_bar(bar) -> {plots, events, overlay_ops, trades}`,
optional `on_provisional` (must not mutate confirmed state), `snapshot()/restore()` (JSON-safe), `panel()`. Params are
Pydantic (`ui` sub-model excluded from `config_hash = sha256(engine_id, version, params without ui)`). Engines never
read the wall clock, DB or network; the runner supplies prior-day aggregates, completed higher-timeframe bars, 1m
sub-bars, futures volume and futures flow through `EngineContext`. Invariants (tested): batch == incremental ==
restart, and prefix immunity (no lookahead). Signal at bar close t → fill at the open of t+1. Events carry
`available_at_utc` (= bar end), and replay reveals stored outputs by that time, never recomputes.

### 8.2 Execution modes (`docs/spec/03-execution.md`)

| | `tv` (Pine ports, mirrors TradingView) | `conservative` (research default) |
|---|---|---|
| Entry | market at next open | next open; stop/target anchored to the actual entry |
| Intrabar path | O→H→L→C if (high−open) < (open−low), else O→L→H→C | none: both barriers in one bar ⇒ STOP + `ambiguous_bar` |
| Stop fill | at the stop; if the bar opens through it, at the open | same |
| Target fill | at the limit; open beyond it ⇒ at the open | at the target (no gap improvement) |
| Costs | commission % per side | explicit `cost_pts` per round trip |

`BrokerEmulator` implements Pine strategy semantics (market entries, `close`, OCO bracket `exit`). `resolve_barriers`
is the shared pure barrier resolver.

### 8.3 pinekit

Pine primitives with Pine semantics on plain floats: `Series` ring buffers, `na ≡ NaN`, `ema` (seed `first` or
`sma`), `rma`, `atr`, `atr_sess` (TR resets to high−low on a session's first bar), `rsi` (rma-based; both-zero ⇒ 100
as Pine), `sma/sum/highest/lowest/stdev`, crossovers, `pivothigh/pivotlow`, `round_to_mintick`, session helpers,
`SessionVwap`, `ZScore`, `TodZScore`.

---

## 9. Engines and chart rules — exact definitions

None of these has a tested edge (see §11). "Fired" means the rule triggered, not that the trade was good.

### 9.1 `pine.nvs_scalper` — NIFTY VWAP Spread Scalper (port of `reference/pine/Nifty_VWAP_Spread_Scalper.pine`, 5m default)

BUY when all hold (SELL mirrored): close > VWAP · EMA9 > EMA21 · RSI(14) ≥ 60 and RSI was < 60 on at least one of the
previous 3 bars (fresh cross) · close is 0.25–1.6 ATR above VWAP · the gap to VWAP grew ≥ 0.35 ATR over 3 bars ·
green candle · close in the top 40 % of the bar.
Gates: bar ends 09:30–14:45 · ≤ 3 VWAP crossings in the last 20 bars · ≥ 30 bars warm-up and 5 bars into the session
· < 6 trades today · day loss not past −3R · ≥ 2 bars since the last exit · no open trade.
Trade filters: stop = bar low widened to ≥ 0.7 ATR; skip if the candle's stop > 1.8 ATR; skip if 1.5 × risk < 2.5 ×
cost (cost 2.5 bps ≈ 6.4 pts ⇒ risk must be ≥ ~10.7 pts). Exits: TP, SL, BE_STOP (break-even ratchet), VWAP_LOSS,
STRETCH_STALL, RSI_FADE, TIME, EOD, SESSION_END. Commission 0.0125 % per side.
**Deviation (user decision 2 Dec):** VWAP weights the index's hlc3 by the NIFTY front-month future's 1m volume
(`vwap_fut_volume`, default on); TWAP when a session has none (all sessions before late Nov 2026). Parity runs stay TWAP.
Thresholds use the chart timeframe's ATR/RSI/EMAs, while the cost filter is in fixed points, so on 1m most setups are
blocked. **Deviation (user decision, NVS-TF):** on charts other than 5m the clock-type bar counts (warm-up, minimum
session bars, cooldown, max hold, chop window, speed/RSI-cross windows) keep their 5m duration, VWAP above 5m is built
from 1m bars, and the short last bucket (10m 15:25–15:30, 30m/1h 15:15–15:30) does not update indicators or enter
(`tf_adapt`, `vwap_source`; `docs/engines/nvs.md`). 5m is unchanged.
Oracle (Python twin, 17 sessions, 5m): entries 15/15, exits 14/15 (differences from target anchoring and rounding).

### 9.2 `pine.balu_zone` — Balu Zone Scalper v2.2 (port of `reference/pine/Balu_Zone_Scalper_v2.pine`, 5m default)

15-step bar order (`steps.py`): session state + ATR → level pool and swings → golden line (session VWAP, a TWAP on
the index) → moving line / flow → supply/demand **zones** from swing points (active / projected / mitigated) → key
levels (PDH, PDL, PDC, pivots, ORH, ORL) → **location** (at demand, at supply, between) → **pressure** (from 1m
sub-bars: needs ≥ 3 sub-bars; effort = total range vs its 20-bar average; imbalance = sub-bars closing near their highs
vs lows) → **sweeps** (wick through a zone edge with close back inside, confirmed when a close within 3 bars passes the
sweep bar's high/low) → path history → panel → alerts.
Signals: `press_buy` = effort ≥ 1.3 × average and imbalance ≥ +0.50 **at a demand zone** (`fp_at_zone_only`); `press_sell`
mirrored at supply; regime flip (close > 0.25 ATR beyond the golden line with its 5-bar slope not against it);
divergence (new swing extreme with weaker cumulative delta). Pressure is impossible on 1m (no sub-bars). Index
"effort/delta" use bar ranges (a proxy, not order flow). Early (provisional) pressure alerts in live only.

### 9.3 `research.balu_v3` — Balu v3 phase 1 (5m)

A bar dips below a fresh level (yesterday's low or the opening-range low) and **closes back above it** while touching a
Balu demand zone; the **next** bar is green, closes above the sweep bar's close and stays above its wick; an untouched
level above exists as target; reward after a 3-pt cost ≥ 1.5 × risk (stop = wick − 2 pts). SELL mirrored at
PDH/ORH with a supply zone. Emits BUY/SELL or `no_trade` alerts with reasons.

### 9.4 `research.distance_entry_v1` (1m, conservative mode)

Features: `D = (close − anchor)/ATR`, `E = (close − EMA9)/ATR`, `M = (EMA9 − EMA21)/ATR`, anchor = session VWAP
(TWAP on the index), rates over 3 bars. Baselines: `anchor_cross_ema_order` (close crosses the anchor with EMA order;
our interpretation), `ema_gap_reexpansion`, `ema_aligned_gap_reexpansion`, `armed_resumption` (2–5 bar pullback in an
EMA trend, arm on the first bar closing back, trigger = pullback high, invalidation = pullback low, expiry 5 bars, one
rearm, skip if wider than the 12-pt stop). Target 10 or 20 (separate experiments), stop 12, max hold 10 bars,
entries 09:30–14:45, one position at a time.

### 9.5 Other engines (display only)

- `pine.ladder_zones` (C16): daily (optional 4H/weekly) zone ladder anchored at the session's first 1m open:
  `sigma = slope × ATR(n)` of completed zone bars (daily n 20, slope 0.69; weekly 5, 0.68; RMA); Supply/Demand = open
  ± sigma/(2√2), width sigma/(4·1.618); Targets = open ± sigma, width sigma/4. Plus the Daily POC (previous session's
  (H+L+C)/3), the Weekly POC (gold: this week's open, READER) and the previous week's pivot (grey).
  Zone accuracy vs the vendor on 8 dated days: 6/8 within ±4 pts (gate failed).
- `pine.fut_vwap` (C20): index hlc3 weighted by the chosen NIFTY future's 1m volume (roll `volume`: next month once it
  traded more on the previous session; else `nearest`), TWAP fallback, MVWAP (per-session by default, 50 bars).
- `pine.flow_candles` (C21): candle colours and bubbles from futures buy/sell volume (quote rule vs previous best
  bid/ask, else tick rule; FULL ticks are snapshots, so trades between snapshots are signed together). PROVISIONAL.
- `pine.zone_reader` (READER): the flow candles' colours with a different rule (who was active, whichever way the
  candle closed), doji / hammer / shooting star read at the daily ladder zones, a short reading on each coloured
  candle, M / W patterns. PROVISIONAL, no events (`docs/engines/zone-reader.md`).

### 9.6 Browser-only rules (pop-ups, `web/src/indicators/`)

- **Opening-range breakout:** range 09:15–09:30; first 15m close beyond it after 09:30, by 13:45, once per side per day;
  stop = signal-bar extreme + 0.25 ATR (min 1 ATR), skip if > 2.5 × 15m ATR; target 2R. Identical on every timeframe.
- **NVS + 50-day trend (5m only):** an NVS 5m signal with the previous official close above (below) the average of the
  last 50 closes → "paper buy CE" ("PE"); else "against the trend · skip". Bullish on 56 % of sessions.
- **Zone watch (3m/5m):** a close inside a Balu demand (supply) zone arms a 6-bar watch; a close above the 3-bar high
  (below the low) = held; past the far edge = broke.
- **Buy suggestion badge:** on confirmed NVS/Balu signals (Live only): strike with |Δ| nearest 0.55 (prefer 0.50–0.60),
  decay per hour = |theta/day| / 6.25 (× 1.10 after 14:00; expiry day ≥ time value / hours left), levels ok < 1 ≤ amber
  < 3 ≤ red pts/h.

### 9.7 What fired on 7 Dec 2026 (the indicator audit that triggered the freeze)

Day: open 25,726.9, high 25,856.05, low 25,677.0, close 25,845.65 (prev close 25,698.9); range day inside the opening
range (25,688.4–25,789.2) from 09:45 to 14:40, breakout up after 14:45. NVS: 1m one BUY at 12:32 (+0.05R), 5m one BUY at
09:35 stopped in its entry bar (−1.28R, −20 pts), 3m none (RSI peaked 59.0). ORB BUY at 09:45 by 1.8 pts. Balu pressure:
0 (its four strong buy bars on 5m were at supply zones, which the rule ignores). Balu v3: 0 trades. Market state: never
bearish. Both the NVS 5m BUY and the ORB BUY came at the top of the opening range before an 80–120-pt drop.

---

## 10. Options and market context

### 10.1 Options (`nifty.options`)

- Black-Scholes with q = 0, label `computed (Black-Scholes, q=0)`; IV by bisection; time to expiry to 15:30 IST;
  theta per calendar day, vega per vol point. Needs the risk-free rate pref `options.r` (no default; unset ⇒ Greeks
  `n/a`). The user sets it to the 91-day T-bill cut-off yield (5.88 % in Dec 2026) in both apps; revisit monthly.
- Chain: strike step = modal gap; ATM tie ⇒ lower strike; expiry kinds: current weekly = nearest listed, next
  weekly = the one after, monthly = last listed of a month.
- C22: IV is backed out against the **put-call-parity forward** (median of K + (C − P)e^{rT} over the 3 strikes nearest
  spot), so CE and PE on one strike share one IV; flag `IV from spot (no CE/PE pair)` when no pair exists.
- Paper mapping in backtests: BUY → CE, SELL → PE; entry at the ask of the last recorded tick ≤ entry time, exit at
  the bid ≤ exit time, each ≤ 60 s old, else skipped as `no_quote`. Never synthesised from index candles (D12).

### 10.2 Market context box (NIFTY index panes; `nifty.context`, `/api/v1/context`, `/api/v1/context/state`)

- **State (top line, price only):** three price checks — vs prev close (±5 pts), vs the 09:15–09:29 range, vs
  futures-volume VWAP (±3 pts) — sum ≥ 2 ⇒ UP ⇒ BULLISH, ≤ −2 ⇒ DOWN ⇒ BEARISH, else NO CLEAR DIRECTION (also
  before 09:30). A new state shows after holding 10 minutes; pop-ups on confirmed changes (5-min cool-down); the bell
  logs changes lasting 3 minutes. Watch lines state what would change the state. Option data never changes the state
  (FLOWS, 13 Dec: the CONFLICT state is gone).
- **Writer flows** (`context/flows.py`, FLOWS): each minute's change in a leg's OI, weighted by nearness to spot
  (1 at spot, 0 at 200 pts) at the moment it happens, counted from the leg's first OI of the day. Four sums per
  window — puts added / removed, calls added / removed — for the last 30 minutes and for the day. Score =
  (P − C)/(|P| + |C|) on the net sums; a **lean** needs |score| ≥ 0.5 and a net change ≥ 3 % of the weighted OI near
  spot. The 30-minute flow is compared with the 30-minute spot move (±20 pts band): with / against / quiet, and the
  minutes in a row it has been against. Per strike: OI change today and in the window; per side the OTM strike with
  the most OI added today ("built"). Thresholds are PROVISIONAL. A pop-up fires when the 30-minute lean changes, at
  most one per 30 minutes (pref `context.flow_popups`, default on).
- **VIX line:** VIX rank over 252 prior official closes (min 200) with HIGH/normal verdict (hysteresis); ATM IV vs
  a fair level from VIX: FAIR / CHEAP / RICH (fair straddle ≈ 0.8 · S · VIX · √T). One figure: both sides are priced
  off the parity forward (C22) and carried the same verdict on every recorded minute of 1–4 Dec.
- **Move line:** gap (open − official prev close), intraday move, expected move, % used, room left.
- **Walls:** max carried OI per side over recorded strikes.
- **Off the screen, still served** by `/api/v1/context?writing=iv|oi` for comparison: the **OI+IV** and **Raw OI**
  writing scores on ATM ± 3 strikes and the C22 BUY line built on them. Measured on 1–4 Dec 2026: the scores moved
  0.13 (median) in the minute the ATM strike changed against 0.006 otherwise; the OI+IV filter's 0.05 vol-pt
  threshold is below the noise of an IV change read from 1-minute bars (0.11); the Raw OI lean agreed with the move so far 86 % of the time and
  with the next 30 minutes 50 %; a score against price held the old state in CONFLICT for 490 minutes and delayed
  the first direction by 71 / 172 / 35 / 0 minutes.
- **Measured quality:** the price label matched the next 30–60 minutes 53–58 % of the time on 100 sessions;
  accuracy after a pop-up ~51–54 %. Writer flows on 1–4 Dec: when the 30-minute flow leaned against the price
  trend, the trend continued over the next 30 minutes on 65 % of minutes (47 % when it leaned with it); four days,
  overlapping windows, not a result. It describes, it does not predict.

---

## 11. Research tooling and every result

### 11.1 Pass rules

- **Research runs (C14):** sessions split 50 / 25 / 25 (dev / validation / untouched evaluation) with purge;
  session-clustered bootstrap 95 % CI (2,000 resamples, fixed seed); leave-one-session-out. `candidate` needs the
  evaluation CI lower bound > 0, validation > 0, every LOSO > 0, ≥ 60 sessions; < 60 ⇒ `inconclusive`; else
  `edge_not_established`.
- **Strategy test (`nifty strategy-test`):** next-bar-open entries, flat by session end, **3 pts cost** (an
  assumption, not measured), random twin (300 random strategies, same days and exits; share as good < 0.05).
- **Pass rule v2 (C18, current):** avg R ≥ +0.20 after cost (R = initial stop from the fill); profit factor > 1.3;
  random share < 0.05; net > 0 in dev **and** held-out; ≥ 60 sessions, ≥ 100 trades, ≥ 30 held-out trades; minimum
  stop 15 pts (cost ≤ 0.2R). v1 (avg ≥ +1.5R) was superseded because with ~1.7R targets it needs ~95 % winners.

### 11.2 Results (all FAIL — no tested edge anywhere)

| Test | Data | Variants | Result |
|---|---|---|---|
| Strategy test 2 Dec (NVS own exits / entries + fixed, swing, trail; Balu zone held) | 131 sessions, 3m/5m/15m | 21 | All FAIL or NOT ENOUGH DATA (e.g. NVS 5m own exits 80 trades, avg net 0.00) |
| Same with NVS `use_rsi=False` | 131 sessions, 1m/3m/5m | 21 | All FAIL (Balu zone held 1m: 1,590 trades, −2.86/trade) |
| Ladder zones (C16) | 133 sessions, 3m | 6 | EDGE NOT ESTABLISHED, avg −0.06 … +0.04R |
| Ladder as a filter on NVS/Balu | 113 sessions | 42 | No LIFT |
| C16b ladder scalper with candle stop | — | 48 | 0 pass (46 FAIL) → ladder display only |
| C18 re-score of NVS/Balu under v2 | 739 sessions | 85 | 0 pass (~4.2 expected by luck) |
| C19/C19b classic setups (ORB15+VWAP, prev-day break/reject, VWAP pullback) | 739 sessions | 108 | 0 pass; closest: prev-day 5m min-stop 20 +0.18R, PF 1.47, 113 trades, p 0.05 |
| Balu v3 phase 1 | 739 days, 5m | 3 (+3 v2.2 references) | v3: 129 trades, 28 % wins, −0.09R, −2.10 pts/trade; a third of random entries as good. v2.2 zone held 702 trades −0.25R; pressure badge 5 trades |
| GTI-style confluence (untracked report) | 739 sessions, 3m | 106 | Best +0.01R (candle-range breakout); every zone row loses −0.1 to −1.3R; colour confluence does not help |
| Market-context price label | 100 sessions | — | 53–58 % right over the next 30–60 min |
| Research engine on the oracle CSV | 17 sessions | — | `inconclusive` (counts only) |

Across the platform, **300+ rule variants** were tested; none passed. The lab's base-rate study explains why: every
target/stop/hold combination has ≈ 0 expectancy before cost, and price features carry no direction (lab brief §6).

---

## 12. API and web UI

**API** (`/api/v1`, cookie session, POSTs check Origin; `/healthz`, `/readyz` open; OpenAPI docs disabled):
auth (`login`, `logout`, `me`) · `instruments`, `bars` (columnar, cursor), `datasets/import` · `engines`,
`engines/{id}/run` (job), `plots`, `events`, `overlays` · `jobs/{id}` · `backtests` (+ `trades`, `analytics`,
`audit/{trade}`, `export?fmt=csv|xlsx|json`) · `drawings`, `prefs` · `options/{expiries,chain,contract-bars,suggest}`
· `kite/{login-url,callback,status,instruments/refresh,backfill}` · `collector/status` · `research/runs` (+ `labels`)
· `context`, `context/state` · `underlyings` · `daily-closes` · WebSocket `/ws/v1/stream` (snapshot, then bar /
event / panel / status messages; resubscribe with a cursor).

**Web pages:** Chart (1–3 panes, index or option panes, timeframes 1m … 1D, drawings, indicator sidebar with
auto-generated param forms, replay, live mode with provisional candles, market-context box, pop-ups and notification
bell), Options (chain with recorded quotes, Greeks, OI, contract charts), Backtests (+ audit drawer, open on chart),
Analytics (equity, drawdown), Research (runs, CI chart, verdict banner, label drilldown), Settings (Kite connect, r,
recording window, prefs). Login page shows an IST trading-day clock.

---

## 13. Operations

| Command | Does |
|---|---|
| `make init-env`, `make hash-password` | Create `.env` from `.env.example`; set the app password hash |
| `make start [ARGS=--live]` / `make start-dev [ARGS=--live]` | Run everything (prod / dev) |
| `make check` | ruff, ruff format, mypy, pytest, tsc, vitest |
| `make test T=…`, `make e2e`, `make bench`, `make parity E=<engine>` | Tests, Playwright smoke, engine throughput (NVS ~94k 1m bars/s batch; Balu ~27.5k), golden comparison |
| `make db-q Q="…"` | Read-only SQL (5 s timeout, ≤ 50 lines) |
| `make kite-smoke`, `kite-backfill`, `kite-instruments`, `set-tick-size` (CLI) | Kite checks and data maintenance |
| `make session-monitor`, `make session-report` | Live-session health sampling and report (`docs/LIVE_SESSION.md`) |
| `make migrate`, `make api-types`, `make lock`, `make backup` | Migrations, TS types from OpenAPI, dependency pins, pg_dump (Docker) |

`.env` keys (never read or print the real file): `POSTGRES_*`, `DATABASE_URL`, `REDIS_URL`, `APP_PASSWORD_HASH`,
`APP_SECRET_KEY` (also decrypts stored Kite tokens), `APP_ORIGINS`, `MARKET_DATA_PROVIDER` (`csv_replay` | `kite`),
`KITE_API_KEY`, `KITE_API_SECRET`, `KITE_REDIRECT_URL`.

**Every trading day (dev instance, required for the lab):** after 06:00 IST and before 09:15: `make start-dev` →
http://127.0.0.1:8081 → Settings → Reconnect Kite → fix the port to 8001 in the redirect (or `make
kite-token-from-main`) → Ctrl+C → `make start-dev ARGS=--live`. The log must list NIFTY 50, SENSEX, both futures,
INDIA VIX and the option windows. Optional check after 09:20:
`make db-q Q="select instrument_id, count(*), max(ts_exchange) from ticks where ts_exchange > now() - interval '5 minutes' group by 1 order by 2 desc limit 8"`.
Prod is started the same way with `make start ARGS=--live` on :8080.

---

## 14. Decisions (`docs/spec/00-decisions.md`; change only on user instruction)

D01 Kite is the only provider (Dhan replaced) · D02 FastAPI; quant core has no HTTP/ORM imports · D03 Postgres +
TimescaleDB is the source of truth; Redis only pub/sub and cache · D04 engine ids never mix · D05 one schema source
(Pydantic → OpenAPI → TS) · D06 signal on closed bar → fill at next open; modes `tv` and `conservative` · D07 jobs in
Postgres with SKIP LOCKED · D08 store 1m; other timeframes resampled session-anchored at 09:15, never across sessions
· D09 user-maintained calendar; never guess holidays · D10 instrument facts only from the Kite master; never hardcode
50/75/25 · D11 Greeks computed locally, labelled · D12 option backtests only on recorded contracts; never synthesise
option prices · D13 lightweight-charts + ECharts (no Highcharts) · D14 engines incremental; batch == incremental ==
restart · D15 pinekit with Pine semantics · D16 parity tiers A/B/C; golden > PineTS > Python twin · D17 single user,
cookie session, bind 127.0.0.1 · D18 research outputs `experimental|watch|paper`; no invented probabilities · D19
read-only allowlist; token server-side, encrypted; never automate the Kite login · D20 volume kinds; index anchor =
TWAP (NVS deviates by user decision) · D21 UTC inside, IST at edges · D22 Python ≥ 3.12 · D23 capability-based tool
policy · D24 pinned dependencies · D25 Pine source is authoritative · D26 React + Vite SPA · D27 plain floats on the
hot path · D28 own thin Kite client (no `kiteconnect` SDK).

---

## 15. Rules for any agent working here

From `AGENTS.md` (written for the build phase) plus the freeze:
- **Frozen:** only data-capture fixes on `main2` (and the matching change on `main`). New research → `nifty-lab`.
- **No order placement, ever.** Never define or call order, GTT or other write endpoints; never attach a tool or MCP
  server that can place orders or move money.
- Secrets only in `.env`: never read, print, log or commit it. No network in tests.
- Authority: Pine source > port maps (`docs/pine/`); `docs/spec/00-decisions.md` beats other docs; TradingView golden
  data beats assumptions.
- No lookahead; engines are incremental on closed bars; signal at close, fill at next open.
- Never invent prices, Greeks, probabilities, holidays, expiries, lot sizes or strike steps; derive or label
  `computed` / `proxy` / `n/a`.
- UTC internally, IST at the edges; unit suffixes never mixed.
- Smallest diff; verify with `make check`, `make test`, `make db-q` (read-only). Read `docs/STATE.md` first.
- The lab may run the frozen engine code read-only (H-P1 did, via `research/hp1/balu_events.py` with this repo's venv).
  The lab never writes to the database.
- (`AGENTS.md` names a stale Mac venv path; the real venv is the repo's `.venv` set in `Makefile.local`.)

---

## 16. Open issues and known quirks

- Golden TradingView exports missing for NVS and Balu (`golden_tv=none`); NVS vs the user's TV trade list differs
  (260 vs 245 trades with the user's TV settings), unexplained, not a proven port bug.
- Holiday 2026-11-10 unconfirmed (not in `data/calendar.yml`).
- Docker never verified.
- Intermittent `test_options_api::test_contract_bars_have_volume_oi_and_coverage_flags` (fixture stamps option bars
  at wall-clock time; fails off-session in the evening).
- Engine runs are cached by snapshot/params: ticks added later for a past window are not picked up by a cached run;
  backtest ids do not include futures data.
- First real futures volume roll expected before the 29 Dec 2026 expiry.
- Whether OI+IV adds anything over Raw OI is untested; the 15m score flips within minutes.
- Futures volume, ticks and option OI exist only from late Nov 2026: flow, futures-OI and option-score ideas need
  ~60 recorded sessions (≈ Feb–Mar 2027) before testing — those tests are now registered in `nifty-lab` (H-F1, H-F2,
  H-F3, H-O1, H-V1).
- The collector's provisional-bar throttle (250 ms) is shared by all instruments.
- `anchor_cross_ema_order` is our interpretation of an undefined crossover in the research prompt.

---

## 17. File map (where to look)

| Path | Content |
|---|---|
| `AGENTS.md`, `CLAUDE.md` | Agent rules |
| `README.md` | Quickstart, make targets, docs index |
| `docs/STATE.md`, `docs/STATE-archive.md` | Build log: chunk status, interfaces of every module/CLI/endpoint, deviations, open issues, facts |
| `docs/HANDOFF.md` | Architecture, schema, API, wireframes, roadmap, backup/restore |
| `docs/EVIDENCE.md` | What was verified (24 Nov) |
| `docs/spec/00-decisions.md` … `08-kite-verified.md` | Decisions, contracts, data/time, execution, Pine parity, backend, frontend, research, verified Kite facts |
| `docs/engines/*.md`, `docs/pine/*.md` | Engine notes and Pine port maps |
| `docs/research/*.md` | Strategy test reports (§11) |
| `docs/guide/market-context-guide.md`, `docs/guide/flow-vwap-guide.md` | Plain-language guides |
| `docs/LIVE_SESSION.md`, `docs/TOOLS.md`, `docs/SOURCES.md`, `docs/TODO.md` | Session routine, tool policy, pinned sources, ideas |
| `prompts/C00…C23*.md`, `prompts/00-RUNBOOK.md` | Build prompts per chunk |
| `reference/` | Pine sources, Python twin oracle, 17-session oracle CSV (SHA256-pinned) |
| `backend/`, `web/`, `tools/`, `deploy/`, `fixtures/`, `data/calendar.yml` | Code, tooling, compose files, test fixtures, calendar |

---

## 18. Deep dive: how data moves, and how every indicator decides (stage by stage)

This section follows one price from the exchange to the browser. It then walks through each indicator stage by
stage: what each stage reads, what it computes, the exact condition it tests, and why the condition passes or fails.
Thresholds are the code defaults (`backend/src/nifty/...`) unless stated otherwise.

### 18.1 The data path

| Stage | Where | What happens |
|---|---|---|
| 1. Received | `collector/ws.py` (`KiteStream`) | A Kite WebSocket sends binary frames. A 1-byte frame is a heartbeat; the watchdog counts it as alive. Reconnects use exponential backoff with jitter. Error `AUTH_EXPIRED` sets `auth_expired`, and the process exits with code 3 |
| 2. Parsed | `collector/packets.py` | A frame holds an int16 packet count, then for each packet an int16 length and the bytes. The length gives the kind: 8 = LTP, 28/32 = index, 44 = quote, 184 = full. All fields are big-endian int32, and prices are paise ÷ 100. Full-packet offsets: 8 last qty, 16 cumulative volume, 20 total buy qty, 24 total sell qty, 44 last trade time, 48 OI, 60 exchange timestamp. Depth starts at offset 64: 10 levels × 12 bytes (qty, price, orders), 5 bid then 5 ask, and an empty level becomes None. A malformed packet is skipped and counted, never fatal |
| 3. Classified (futures only) | `marketdata/flow.py` | For tracked NIFTY futures, the volume delta since the previous tick is signed. **Quote rule** when the previous tick had a best bid and ask: at or above the ask = buy, at or below the bid = sell. Otherwise the **tick rule**: price up = buy, down = sell, unchanged = the last direction. FULL ticks are snapshots, so all trades between two snapshots are signed together. Gives per-minute (buy, sell) volume for `pine.flow_candles` |
| 4. Built into 1m bars | `collector/bars.py` (`BarBuilder`) | Bars are keyed by **exchange** timestamp floored to the minute. A tick outside the session is dropped. A **late** tick (its minute was already finalized) is dropped and counted. A **duplicate** (same ts, LTP and volume) is ignored. Open = the earliest-timestamp tick, close = the latest, high/low = extremes. Volume = cumulative volume of the last tick − that of the base tick, with the base reset each day. The index has no volume (`volume_kind = absent`). A bar **finalizes** when the first tick of a later minute arrives; at shutdown `flush()` finalizes the rest. The forming bar is published as provisional at most every 0.25 s (one throttle shared by all instruments). No tick for 15 s marks the feed `stale` |
| 5. Stored | `collector/service.py` (`Pipeline`) | Ticks are buffered and batch-inserted every 500 ticks or 1 s, whichever comes first, into `ticks`. Full ticks also write 5-level depth into `tick_depth` in the same flush. A finalized bar goes through `_route_bar`. A **futures** bar records its volume for the minute (`fut_vols`). An **index** bar is **held** until every weighting future has the same minute, or for `FUT_HOLD_S` = 2 s, so a futures-volume VWAP has its weight. Then `_commit_bar` runs one DB transaction: `upsert_bars` (revision 0, `finalized`), then every live engine run's `feed()`, then `append_delta` of their plots, overlays and events. Only **after** the commit is a "wake" message published on Redis `live:<instrument_id>`, so a reader never sees an output that is not in the DB. Option bars are stored but get no engines |
| 6. Fed to engines (live) | `engines/live.py` (`LiveRun`) | One `LiveRun` per (engine, timeframe). `pine.*` engines run on every intraday timeframe `1m, 3m, 5m, 10m, 15m, 30m, 1h`; the others run only on their default timeframe. `feed(1m bar)`: `flush_before` closes any chart bucket the new minute is past. `append_1m` adds the bar to the engine context (so engines can read 1m sub-bars). `ChartBuilder.add` builds the session-anchored bucket (buckets start at 09:15 IST). When a bucket closes, `on_chart_bar` calls the engine's `on_bar`. **Provisional** output (`on_provisional`) resamples the members plus the forming bar on a throwaway copy of the state, so it can never change the confirmed state. Early events are sent only from the default-timeframe run |
| 7. Healed | `collector/kite_run.py` | **On (re)connect** (`catch_up`): backfill the gap from Kite historical 1m candles. If any bars were filled, rebuild the engines once. Then wait until the connect minute has ended plus `HEAL_AFTER_S` and re-fetch that minute, because its live bar only had the ticks after the connect. **EOD reconcile** after 15:35 IST re-fetches the day and writes differences as `revision + 1`, flag `reconciled`. **Morning reconcile** from 08:00 IST re-fetches the previous session. Then the official closes are stored. The status row is written every 2 s |
| 8. Batch-computed | `engines/runner.py`, `worker/handlers.py` | Jobs `backtest`, `engine_run`, `research_run`, `kite_instruments` and `kite_backfill` run on the Redis-queued worker. A run reads stored 1m bars, keeping the latest revision per minute. It resamples with the same `ChartBuilder`, feeds the engine bar by bar and stores outputs under a run id; `prune_superseded` deletes older runs. Runs are cached by (data snapshot, params), so ticks added later for a past window are not picked up by a cached run |
| 9. Read | `api/` (FastAPI), WebSocket | The browser loads history over REST: bars, plots, overlays, events, context. It then subscribes to the WS bridge, which forwards Redis `live:*` wake and provisional messages. On a wake the client fetches the new delta. Nothing is computed in the API apart from the options chain/Greeks and the market-context box |
| 10. Shown | `web/src/` | Charts draw the bars and plots. Browser-only rules (§18.6) run in TypeScript on bars and plots that were already loaded, and raise pop-ups. They never write anything back |

### 18.2 `pine.nvs_scalper`: one bar, in order (`engines/nvs/`)

Each closed chart bar runs `_step` in this order. A failed condition means no signal on that bar; the panel and the
7 Dec audit show which condition blocked it.

1. **Pending fill / brackets.** A signal from the previous bar fills at **this bar's open**. `anchor_mode
   signal_close` re-anchors stop and target to the fill. The broker then checks the bracket on this bar, stop
   first. A bar that opens through the stop fills at the open.
2. **Indicators.** ATR(14), session-adjusted. RSI(14). EMA 9 and EMA 21. All use the chart timeframe's bars.
3. **VWAP.** Session VWAP of hlc3. The weight is the bar's own volume if it has any. For the index, the weight is the
   NIFTY front-month future's volume for the same minutes (`vwap_fut_volume`, the user's 2 Dec deviation); a missing
   futures minute counts in `fut_miss`. With no volume at all it falls back to a **TWAP**. Every session before late
   Nov 2026 has no futures volume, so the 3-year history is computed on TWAP.
4. **Derived values.** `dev = close − vwap`; `dev_atr = dev / atr`; `speed = dev_atr − dev_atr[3 bars ago]`.
   `flips` = how many times close changed side of VWAP in the last 20 bars. `rsi_was_below` = any of the last 3 RSI
   values < 60. `loc = (close − low) / (high − low)`.
5. **Exits (when in a position), checked in this order:**
   - **Break-even:** once the move in favour reaches 1R, the stop moves to entry + d · (entry · 2.5 bps + 0.05R)
     (`BE_STOP` if hit).
   - **EOD:** at 15:15 or the session's last bar.
   - **VWAP_LOSS:** close crosses back through VWAP by 0.1 ATR against the trade.
   - **STRETCH_STALL:** `dev_atr · d ≥ 2.0` and the close moves against the previous close.
   - **RSI_FADE:** RSI crosses back through 50.
   - **TIME:** 15 bars held.
   - Otherwise the bracket stays in force: `SL` / `TP` / `BE_STOP`.
6. **Readiness gate (`ready`).** Every item must hold:
   - in session and not provisional;
   - indicators valid;
   - warm-up ≥ 30 bars and ≥ 5 bars into the session;
   - the bar **end** is inside 09:30–14:45;
   - ≥ 2 bars since the last exit;
   - < 6 trades today;
   - the day's R is above −3;
   - flips ≤ 3;
   - no open trade.

   Why it fails: early-morning bars (warm-up, session bars), choppy days (flips > 3), after a −3R day, after 14:45.
7. **Direction test (BUY; SELL is the mirror).** All of:
   - close > VWAP;
   - EMA9 > EMA21;
   - RSI ≥ 60 **and** `rsi_was_below` (a fresh cross within 3 bars);
   - 0.25 ≤ dev_atr ≤ 1.6;
   - speed ≥ 0.35;
   - green candle;
   - loc ≥ 0.6.

   Why each one fails in practice:
   - **RSI not fresh:** a steady trend keeps RSI above 60 for many bars, so the cross is older than 3 bars.
   - **Stretched:** dev_atr > 1.6 after a fast leg.
   - **Not stretched enough:** dev_atr < 0.25 near VWAP.
   - **Close position:** a long upper wick makes loc < 0.6.
   - **EMA order:** the EMAs have not crossed yet after a reversal.
8. **Trade filters.** `raw_risk = close − low` must be ≤ 1.8 ATR, or the candle is too big ("candle stop > 1.8
   ATR"). `risk = max(raw_risk, 0.7 ATR)`. **Cost filter:** 1.5 · risk ≥ 2.5 × (close · 2.5 bps). At NIFTY ≈ 25,800
   the cost is ≈ 6.45 points, so risk must be ≥ ≈ 10.7 points. On 1m, ATR is ~5–8 points, so most 1m setups fail
   here. On 5m and above, most setups pass.
9. **Signal.** Stop = close − risk; target = close + 1.5 · risk (both rounded to mintick). Entry at the next bar's
   open. The event carries a plain "why" text. The panel (8 rows) shows the state of each gate.

Timeframe effect: every threshold is in chart-timeframe ATR/RSI/EMA units except the cost filter, which is in fixed
points. So the same day gives different answers per timeframe: 7 Dec gave 1 BUY on 1m, 1 on 5m and none on 3m (RSI
peaked at 59.0, below 60).

### 18.3 `pine.balu_zone`: the 15 steps (`engines/balu/steps.py`, spec `docs/pine/BALU-1..3.md`)

Inputs (defaults):

| Group | Defaults |
|---|---|
| Swings and levels | `swingLen` 3, `dedupeATR` 0.5, `pruneATR` 14, pool cap 60, `orMinutes` 15 |
| Zones | `zoneTiers` 2, `zoneThickATR` 0.35, `capBase/StepATR` 2.5, `minSpaceATR` 1.0, `zoneProxATR` 0.35 |
| Golden line | `goldDeadATR` 0.25 |
| Flow | `flowWarmBars` 10, `flowSmooth` 5, `flowSlope` 5, `flowDead` 0.30, `divPivotLen` 5 |
| Pressure | `fpMinSubBars` 3, `fpImbal` 0.50, `fpEffMult` 1.3, `fpEffLen` 20, `fpAtZoneOnly` on |
| Sweeps | `sweepConfBars` 3 |
| Path history | `probHorizon` 20, `probMinN` 100 |

ATR(14) runs continuously across sessions.

1. **Session flags and anchors.** New-session detection, `dayLen`, session high/low, the opening range (first 15
   minutes), and the previous day's high, low and close.
2. **Pivots.** A swing high or low needs `swingLen` = 3 bars on each side, so it is confirmed 3 bars late. There is
   an optional higher-timeframe pivot step.
3. **Level pool.** Added in this order: swing pivots, HTF pivots, PDH/PDL/PDC at a new session, ORH/ORL once the
   range is complete. Levels within 0.5 ATR merge; levels beyond 14 ATR are pruned; the pool is capped at 60.
4. **Golden line.** Session VWAP, a TWAP on the index. `goldState` resets each session. It turns +1 when close >
   gold + 0.25 ATR and −1 when close < gold − 0.25 ATR; otherwise it keeps its value (the dead band). `regimeIdx`:
   state +1 and 5-bar slope ≥ 0 → BULL (2); state −1 and slope ≤ 0 → BEAR (0); otherwise NEUTRAL (1). **Regime-flip
   alert** when it becomes 2 (or 0) from something else. It fires again each session because of the reset.
5. **Moving line / CVD.** `closePos = (close − low)/range`; `barDelta = size · (2·closePos − 1)`, where size is the
   volume if real volume exists, else the bar's range (index = range proxy). CVD accumulates per session. The moving
   line maps CVD into the session price span; it shows once `dayLen ≥ 10` and the CVD range is > 0. `flowZ =
   sum(EMA5(barDelta), 5) / population-stdev(100)`, which is 0 during warm-up. `flowState` = +1 above 0.30, −1 below
   −0.30, else 0.
6. **Divergence.** On 5-bar pivots: a new price extreme with a weaker CVD extreme gives a bearish or bullish
   divergence.
7. **Zone housekeeping.** A zone is **mitigated** when a close passes its far edge. A stale projected zone is dropped
   when new structure appears. Zones beyond the prune distance are removed.
8. **Zone rebuild.** Up to 2 tiers on each side, built from pool levels:
   - thickness 0.35 ATR;
   - a minimum gap from price, and ≥ 1.0 ATR space between zones;
   - a distance cap of 2.5 + 2.5 per tier, in ATR;
   - far zones are replaced when closer structure appears;
   - a **projected** zone fills a missing tier at the cap.
9. **Key levels.** PDH, PDL, PDC, pivots, ORH, ORL drawn as lines.
10. **Location.** `prox = 0.35 ATR`. Within a non-mitigated demand zone ± prox → `atDemand`; a supply zone →
    `atSupply`. **Demand wins** when both apply. `nextUp` = the nearest supply bottom above, `nextDn` = the nearest
    demand top below. `locIdx` is 0 demand / 1 mid / 2 supply.
11. **Pressure (the buy/sell signal).** Reads this chart bar's 1m sub-bars.
    - **Valid only if** there are ≥ 3 sub-bars and the sub-bar timeframe < the chart timeframe. **So on 1m pressure is
      always invalid**, and the panel shows "n/a".
    - Per sub-bar, effort = range, signed by close position. Imbalance = net signed effort / total effort.
    - **Big** = total effort ≥ 1.3 × its SMA20.
    - `press_buy` = big **and** imbalance ≥ +0.50 **and** `atDemand` (because `fpAtZoneOnly`). `press_sell` is the
      mirror at `atSupply`.
    - Why it fails: most strong buy bars happen away from demand or **at supply**, and the rule ignores those. On
      7 Dec all four strong 5m buy bars were at supply, so there were 0 signals. The lab tested "buy pressure at
      supply" as H-P1, and it failed.
    - Early (provisional) pressure alerts show as `BUY?` / `SELL?` in live only.
12. **Sweeps.** The low goes below a tapped demand zone's bottom and the close comes back above it, with a lower
    wick ≥ 20 % of the bar's range. Supply is the mirror. The sweep is
    **confirmed** if, within 3 bars, a close passes the sweep bar's high (for demand) or low (for supply). It is
    **cancelled** if a close goes beyond the zone's far edge. A done list with 0.7 ATR tolerance stops the same level
    re-firing.
13. **Path history.** `stateId = regimeIdx·9 + (flowState+1)·3 + locIdx`, 27 buckets. An episode opens on a state
    change when both barriers (`nextDn < close < nextUp`) are real, not projected. It records which barrier is hit
    first within 20 bars: up, down, timeout, both, or session cut. Probabilities show only after ≥ 100 finished
    episodes; otherwise the panel says "Too few…", and the "edge" row is always "Not established".
14. **Panel.** 13 rows: regime, flow, location, distance to supply/demand, history counts, probabilities,
    divergence, pressure and gold, sampling.
15. **Alerts.** Regime flips, divergence, pressure, sweeps.

### 18.4 `research.balu_v3` (phase 1, 5m): the stages and every way it says no (`engines/balu_v3/`)

Params: `cost_pts` 3, `min_rr` 1.5, `stop_buf_pts` 2, `target_fresh_only` on, `allow_projected_zones` off. Zones come
from an internal Balu v2 run, using the zones that existed **before** the current bar.

1. **Levels.** PDH and PDL are added on the session's first bar; ORH and ORL once the opening range is complete. Each
   level remembers which side the last close was on (`above`). Lifecycle (`levels.step`, per closed bar):
   - **FRESH** → **SWEPT** when a close crosses the level (a break; the resting stops are taken).
   - **FRESH** → **RECLAIMED** with a **sweep signal** when the bar trades through the level but closes back on its
     original side.
   - **SWEPT** → **RECLAIMED** when a later close returns. No signal: the stops went on the break.
   - **EXPIRED** at session end.
2. **Arm (`_arm`).** Uses the sweep signals of this bar:
   - Levels swept from above (a low taken, close back up) are long candidates; the lowest one is used. The other
     side is the mirror.
   - If **both** sides swept on the same bar → no trade: "The candle swept levels on both sides: no clear
     direction."
   - If the bar does not overlap a matching live zone (demand for a long, supply for a short) → no trade: "<level>
     was swept away from any Balu demand (buy) / supply (sell) zone."
   - Otherwise the setup is **pending**.
3. **Confirm (`_confirm`, the next bar).**
   - `held` = the next bar's low stays above the sweep wick (high below it for a short).
   - `turned` = the next bar is green **and** closes above the sweep bar's close.
   - Either fails → "The next candle did not confirm the turn."
   - If the day ends first → "The day ended before the next candle could confirm."
4. **Plan.** Entry = the confirm bar's close; stop = wick − 2 points (+ for a short); risk = entry − stop. The target
   is the **nearest FRESH level** beyond entry, other than the swept one.
   - None → "No untouched level left to aim for in that direction."
   - `rr = (reward − 3) / risk` must be ≥ 1.5; otherwise "Target too close: R points to X for Y points of risk is
     Z.ZR after the 3-point cost (needs 1.5R)."
   - Pass → signal "Buy CE/PE: stop, target (level), RR after cost", with a marker at the wick.

Phase-1 counts of no-trade reasons:
- 312 "did not confirm";
- 122 / 117 "away from zone" (long / short);
- 47 "target too close";
- 39 "no level".

Very few setups pass every stage, and none had a tested edge.

### 18.5 Other engines

- **`pine.flow_candles`** (C21; all thresholds PROVISIONAL, vendor rules unknown).
  - Per bar it needs futures flow `(buy, sell)`; without it, every plot is NaN.
  - `delta = buy − sell`, `vol = buy + sell`. z-scores over the last 50 bars with flow, shown after 20. Optionally
    the z-score can be against the same time of day over 20 sessions, needing 5.
  - Colour, first match wins:
    1. **blue** (strong buying): z(delta) ≥ 2 and the bar is up;
    2. **magenta** (strong selling): z(delta) ≤ −2 and the bar is down;
    3. **yellow** (operator/absorption): either |z(volume)| ≥ 2 with delta against the bar's direction, or
       z(volume) ≥ 2 with a body ≤ 30 % of the range. Green instead of yellow on up bars if `exhaustion_green`;
    4. otherwise a normal candle.
  - Bubble tier = how many of z(volume) ≥ 3 / 6 / 9 / 12 are reached, drawn at the high if buying and at the low if
    selling.
  - Index bars before 30 Nov (dev) have no futures flow, so they are never coloured.
- **`pine.fut_vwap`** (C20): index hlc3 weighted by the chosen future's 1m volume. Roll rule `volume`: switch to the
  next month once it traded more on the previous session. TWAP when there is no volume. MVWAP is a 50-bar mean.
- **`pine.ladder_zones`** (C16): formulas in §9.5. Each line is fixed for the day from the first 1m open, so the only
  "condition" is the open itself.
- **`pine.zone_reader`** (READER; all thresholds PROVISIONAL, vendor rules unknown). Per bar, in order:
  1. The first bar of a session fixes the day's four zones (the ladder's formula) and restarts swings and counts.
  2. Which zone side the bar overlaps (Demand or Supply; none if both), and whether it is that zone's first visit.
  3. Futures (buy, sell) from ticks, or from 1m bars (`delta_src`); without it the candle stays normal.
  4. Base colour: **blue** z(delta) ≥ 2 and z(volume) > 0; **magenta** z(delta) ≤ −2 and z(volume) > 0; **yellow**
     z(volume) ≥ 2 otherwise. The candle's direction is not used.
  5. At Demand a hammer or doji: blue stays blue ("Demand defended"); net selling on heavy volume or a magenta base
     turns **yellow** ("selling absorbed"). At Supply a shooting star or doji: magenta stays ("Supply defended"); net
     buying on heavy volume or a blue base turns **parrot green** ("buying exhausted").
  6. Otherwise the reading is the vendor's rule for the colour: break of high / low; skip a blue candle on the first
     visit of Supply (magenta at Demand); yellow = wait for the next colour.
  7. M / W: two swing tops (bottoms) within 0.5 ATR and 40 bars with a pullback of at least 1 ATR between them, drawn
     when a bar closes through the neckline.

### 18.6 Browser-only pop-ups (`web/src/indicators/*.ts`; read loaded bars, write nothing)

- **Opening-range breakout (`openingRange.ts`)**
  1. Range = high and low of the bars inside 09:15–09:30. Only kept if the session's bars start at 09:15, so a
     partial morning gives no range.
  2. Bars are resampled to complete 15m buckets anchored at 09:15; the forming bucket is dropped.
  3. After 09:30 and no later than the 13:45 bucket: the first 15m close above the high (below the low) fires, once
     per side per day. Entry at the next open, no later than 14:00.
  4. Stop = signal-bar extreme + 0.25 ATR(14, 15m), at least 1 ATR. **Skip if wider than 2.5 ATR.** Target 2R; exit
     after 90 minutes.
  5. Because the logic runs on 15m buckets, it gives the same answer on every chart timeframe.
- **NVS + 50-day trend (`nvsTrend.ts`, 5m)**
  1. Needs ≥ 50 official closes before the session; otherwise no event.
  2. `with` = the signal side agrees with (previous close − SMA50). If yes: "paper buy CE/PE", stop = beyond the
     signal bar by 0.25 ATR (at least 1 ATR), no target, hold to 15:15. If no: "against the trend · skip".
  3. Tested at +11.8 points per trade after 3 points cost over 74 trades, most of it in two months: not proven.
- **Zone watch (`zoneWatch.ts`)**
  1. **Arm** on the first closed bar whose Balu `loc_idx` turns 0 (demand) or 2 (supply). It must not have been
     there on the previous bar, and that side must not already be armed. Trigger = the highest high (lowest low) of
     the last 3 bars, edge = the zone bottom (top).
  2. On later bars: a close beyond the edge → **broke**; a close beyond the trigger → **held**; 6 bars with neither
     → the watch ends quietly.
  3. Nothing here is a tested signal; the text says so.
- **Buy suggestion badge:** see §9.6.

### 18.7 Market context box (C22/C23/FLOWS): stages and when each line changes (`nifty/context/`)

Params (`context/params.py`; flow thresholds in `context/flows.py` `FlowParams`, PROVISIONAL):

| Group | Defaults |
|---|---|
| IV band | `band_pct` 10 (floor 1.0), `exit_pct` 13 |
| VIX | `vix_pct` 70, `vix_exit_pct` 65 |
| Flows | strikes 3 (reach = 4 strike steps = 200 pts); window 30 min; lean 0.5; `min_pct` 3 %; `price_pts` 20 |
| Move line | `late_pct` 90 |
| State | `trend_pc_band` 5, `trend_vwap_band` 3, `state_hold` 10 |
| Writing scores (off screen) | `w_min / w_exit` per rule: OI+IV 0.5 / 0.3, Raw OI 0.25 / 0.15; `roll_oppose` 0.5; `roll_min` 15; `confirm` 3, `release` 2, `not_before` 09:30 |

1. **Price state**, per closed NIFTY 1m bar, using only data keyed ≤ that minute (`trend.build_trend(inp, p)`).
   - Three checks, each −1, 0 or +1 (None = n/a):
     - close vs the official previous close ± 5 points;
     - close vs the 09:15–09:29 range (above high = +1, below low = −1);
     - close vs the futures-volume VWAP ± 3 points (n/a without futures volume).
   - **Price trend:** UP if (ups − downs) ≥ 2, DOWN if ≤ −2, else MIXED. With fewer than 2 checks available, n/a.
   - **Raw state:** UP → BULLISH, DOWN → BEARISH, else `NO_CLEAR_DIRECTION`; before 09:30 always
     `NO_CLEAR_DIRECTION`. Option data plays no part.
   - **Shown state** changes only after the raw state has held for 10 consecutive minutes. Pop-ups fire on confirmed
     changes, with a 5-minute cool-down. Watch lines state what would change the state ("NO CLEAR DIRECTION if price
     gets above VWAP 25,638").
   - Futures **buildup** label from the session start, comparing price change and OI change to small bands:
     - price up, OI up = long buildup;
     - price down, OI up = short buildup;
     - price up, OI down = short covering;
     - price down, OI down = long unwinding;
     - otherwise flat.
   - Measured: the label matched the next 30–60 minutes 53–58 % of the time. It is descriptive only.
2. **Writer flows** (`flows.build_flows(inp, p, fp)`), same minutes, same expiry as the series (nearest; the next
   weekly on expiry day).
   - A flow is the change in one leg's OI between two minutes. Its weight is `max(0, 1 − |strike − spot| / reach)`
     at that minute, so nothing jumps when spot crosses a strike. A leg is counted from its first OI of the day, so
     the step from yesterday's last tick is never today's activity. A stale leg's change is counted when it returns.
   - Sums: puts added / removed, calls added / removed, over the last window minutes and over the day.
   - score = (P − C)/(|P| + |C|) on the net sums (P = puts added − removed, C likewise); + = put OI added or call
     OI removed = UP. `size_pct` = |P − C| as % of the weighted OI in reach. **Lean** = sign of the score when
     |score| ≥ lean and `size_pct` ≥ `min_pct`, else none. No hysteresis.
   - **Versus price:** spot change over window; beyond ±`price_pts` the flow is with, against or quiet (no
     lean); `against_min` counts consecutive against minutes. Before 09:45 there is no 30-minute move yet.
   - **Levels:** per strike in reach, the OI change today and in the window, per side. **Built:** per side the OTM
     strike with the most OI added today (ties to the strike nearer spot).
   - OI cannot say who started a trade, so "written" is a reading convention; `tick_depth` could test it.
3. **VIX line.** VIX percentile over the 252 prior official closes (needs ≥ 200). It becomes HIGH at ≥ 70 and stays
   HIGH until it drops below 65. ATM IV is FAIR / CHEAP / RICH against a VIX-based fair level (fair straddle ≈
   0.8 · S · VIX · √T): the band is 10 % of VIX in vol points (at least 1.0) to enter, and 13 % to leave. The box
   shows one ATM IV; it lists CE and PE apart only if their verdicts differ.
4. **Pop-ups** (`web/src/context/ContextAlerts.tsx`): a confirmed state change (5-minute cool-down); a changed
   30-minute lean once the window is full, at most one per 30 minutes, the first reading silent
   (`flow.ts` `leanStep`). 1–4 Dec replay: 4 / 1 / 1 / 1 state pop-ups and 5 / 10 / 10 / 10 writer pop-ups a day.
5. **Writing scores and the C22 BUY line** (`series.build_series`, served by `/api/v1/context`, not shown): score on
   ATM ± 3 strikes from the previous session's last OI; OI+IV counts a leg only if OI rose and IV did not rise by
   more than 0.05 vol points; Raw OI counts every change; one-sided = |day score| ≥ w_min with no strong opposing
   15m score; BUY = one-sided, VIX HIGH, the side not RICH, from 09:30, 3 confirmed minutes, released after 2
   failing. Kept for comparison only (see §10.2 for why they left the screen).

### 18.8 Options and paper mapping (where a signal meets an option price)

1. A confirmed BUY maps to a CE and a SELL to a PE.
2. **Backtest fill:** the ask of the last recorded tick at or before the entry time, and the bid at or before the
   exit time. Each quote must be ≤ 60 s old; otherwise the trade is skipped as `no_quote`. Prices are never built from
   index candles.
3. **Live badge:** the strike with |Δ| nearest 0.55 (0.50–0.60 preferred), Greeks from Black-Scholes with q = 0 and
   IV from the put-call-parity forward. Decay per hour = |theta/day| / 6.25, × 1.10 after 14:00; on expiry day, at
   least time value / hours left. Levels: < 1 OK, 1–3 amber, ≥ 3 red points per hour.
4. Greeks need `options.r` to be set; otherwise they show `n/a`.

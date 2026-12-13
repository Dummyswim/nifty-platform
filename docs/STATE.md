# STATE (≤150 lines; prune every session)

next_chunk: FROZEN (2026-12-07: `main2` frozen at c382519; only data-capture fixes allowed. New work lives in `nifty-lab`; plan: `../master-report-2026-12-07.md`)
last_update: 2026-12-12 (main and main2 merged to the same commit; SMAP; full history in `docs/STATE-archive.md`)
env: provider=kite · docker=no · db=native(WSL pg18.7+timescaledb 2.32.1, redis 8.0) · golden_tv=none · kite_creds=user-has (live verified 2026-11-23: login, profile, master, 1m candles)

## Chunks (status: pending | partial | done; partial needs resume_at)
| id | status | notes |
|----|--------|-------|
| C00–C15 | done | scaffold, data core, engines + parity (NVS, Balu), jobs/backtests/analytics/API, UI chart/replay/backtests, Kite REST + live collector/WS, options chain/Greeks/recording/paper, research engine + runs, hardening/handoff |
| OBS | done | "what to buy" badge on NVS/Balu signals (Live), suggested CE/PE rows on Options |
| C16, C16b | done | ladder zones `pine.ladder_zones` (display only: no edge as signal, filter or scalper candle stop) |
| C18 | done | pass rule v2 (+0.20R, PF > 1.3, beats random, dev + held-out, >= 60 sessions / 100 trades), min stop 15 pts |
| C19, C19b | done | classic setups (ORB15+VWAP, prev-day break/reject, VWAP pullback): 0/108 pass; 739-session re-run unchanged |
| C20 | done | `pine.fut_vwap` (NIFTY futures-volume VWAP, TWAP fallback, MVWAP); ticks store last qty + total buy/sell qty |
| C21–C21f | done | flow candles + bubbles (PROVISIONAL), next-month future + volume roll, colour settings, session breaks, MVWAP per session, flow/VWAP guide |
| C22 | done | IV against the put-call parity forward (context legs, ATM IV/verdicts, prev-close baseline, own-IV history, Options chain); flags `IV from spot (no CE/PE pair)`, `filter and raw OI disagree` |
| BV3 | done | Balu v3 phase 1 `research.balu_v3` (branch `balu-v3`): PDH/PDL/ORH/ORL sweep-and-reclaim at a Balu zone, next-candle confirm, stop beyond wick, target next fresh level, >= 1.5R after 3 pts; NO TRADE reasons; report `docs/research/balu-v3-phase1.md` |
| DEPTH | done | `tick_depth` (migration 0011): all 5 bid/ask levels (px, qty, orders) of every full-mode tick, arrays best-first, NULL = empty level; written with `ticks` in one flush; compressed after 7 days. First freeze-allowed data-capture change |
| SMAP | done | `research.scalp_map` (3m, UNTESTED): PDH/PDL/PDC, OR, swing S/R, order blocks, FVG, BOS/CHoCH, compression boxes, trendlines/channels, flow candle colours; one setup (reversal candle at a marked zone, floor-lock-trail exit, NO TRADE reasons). Added to `main2` at the user's request despite the freeze (2026-12-11). 1–10 Dec: 8 trades, 2 wins, about -75 pts net (sample too small) |
| C23 | done | price-first state (BULLISH/BEARISH/CONFLICT/NO CLEAR DIRECTION), price checks, watch lines, 10-min hold pop-ups, bell "(forming)", per-rule pop-ups opt-in |

## Interfaces (index; full one-line specs per module in `docs/STATE-archive.md` → Interfaces)
- Core: `nifty.config.get_settings`, `nifty.db.session.get_engine`, `nifty.timeutil` (Calendar, IST), `nifty.contracts` (Bar, Instrument, units), `nifty.db.bars` (upsert/read/snapshot), CLI `nifty.cli` (import-csv, bars, snapshot, run-engine, backtest, parity, kite-*, strategy-test, set-tick-size, demo-replay).
- Engines: `register_engine`, runner `run_batch/run_incremental/run_with_restart`, `EngineContext` (`prior_day`, `htf`, `sub_bars`, `proxy_volume`, `flow`), pinekit (`SessionVwap`, `ZScore`, `TodZScore`, …), live `LiveRun`. Engines: `pine.nvs_scalper`, `pine.balu_zone`, `pine.ladder_zones`, `pine.fut_vwap`, `pine.flow_candles`, `research.distance_entry_v1`, `research.scalp_map` (logic in `scalp_map/core.py`, `uses_fut_flow`, panel = action card, first error switches it off and shows on the panel), `research.balu_v3` (wraps `pine.balu_zone` unchanged for its zones; `signal` BUY/SELL with stop/target/text, `alert` kind `no_trade` with `reason`; levels `hline` `lv:<day>:<name>` with `meta.state` fresh|swept|reclaimed|expired, `style.dotted/alpha`). Test: `strategy-test --balu-v3` (`analytics.balu_v3_test`, `db.strategy_test.run_balu_v3`).
- Data: `tick_depth` (5-level depth per full tick; `PacketTick.depth: Depth(bids, asks)` from `collector.packets`), Kite client (read-only allowlist), collector `python -m nifty.collector` (NIFTY 50, SENSEX, INDIA VIX, front + next-month NIFTY future, option window), WS `/ws/v1/stream`, `session_closes` (official closes), `db.fut_volume.fut_contracts(roll nearest|volume)`, `db.fut_flow.fut_flow_1m`.
- Options: `nifty.options.bs` (`bs`, `implied_vol`, `years_to_expiry`, `parity_forward`, `iv_spot`), `chain`, `window`, `paper`, `suggest`; API `/api/v1/options/{expiries,chain,contract-bars,suggest}`; `api.options_routes._forward_spot`.
- Market context (C17-era branches + C22): `nifty.context` = `params.ContextParams` (prefs `context`, `context.iv`, `context.oi`), `vol`, `writing` (`score_iv`, `score_oi`, `raw_oi`, `one_sided`), `series` (`DayInputs`, `OptSeries`, `State`, `build_series(inp, p) -> (expiry, [State], notes)`, `_Fwd`, `atm_side_iv(..., s_iv)`, flags `FLAG_*`, `DISAGREE_MIN`); `db.context.load_day/session_for`; GET `/api/v1/context?underlying=NIFTY&date=&writing=iv|oi` (cached by last closed minute + prefs). Web `web/src/context/` (`ContextBox`, `alerts.ts` ruleLevel/alertText/step, `ContextAlerts`, `popups.ts`, `notifications.ts` + `NotificationBell`, `pick.ts`, `useMarketContext`). Guide `docs/guide/market-context-guide.md`.
- State (C23): `context.trend` (`TrendInputs`, `build_trend(inp, scores, w_open, w_min, p, w_exit)`, `price_trend`, `lean`, `raw_state`, `buildup`, `watch_lines`), params `trend_pc_band` 5, `trend_vwap_band` 3, `state_hold` 10; `db.context.load_trend`; GET `/api/v1/context/state?underlying=NIFTY&date=&rules=iv,oi` → `StateSeriesOut`. Web `context/state.ts` (`useMarketState`, `stateAlert`, `bellStep`, `BELL_MIN` 3), `ContextBox` `trend` prop, `RulePopupsToggle` (pref `context.rule_popups`, default off).
- Futures VWAP (for C23): `pinekit.SessionVwap(add(tp, w|None), value)`; `pine.fut_vwap` weights hlc3 by the chosen future's 1m volume (`fut_roll` volume default); loader `db.fut_volume`.
- Analytics: `analytics.metrics`, `analytics.research` (splits, bootstrap, verdict), `analytics.strategy_test` (`verdict_v2`, `session_vwap`, …), `db.strategy_test`.
- Web: pages Chart (multi-pane `ChartPane`/`SplitLayout`), Backtests, Research, Analytics, Options, Settings; zustand `src/store.ts`; prefs via `/api/v1/prefs`; e2e `make e2e` (`web/e2e/smoke.spec.ts`, `zp-panes.spec.ts`).
- Make: up down ps logs check test migrate db-q bars parity bench e2e kite-smoke live demo start init-env hash-password api-types lock. Dev instance: `Makefile.local` (`start-dev`, API :8001, web :8081, DB `nifty_dev`, Redis :6380).

## Deviations (recent; older ones in `docs/STATE-archive.md` → Deviations)
- NVS VWAP uses NIFTY futures 1m volume by default (`vwap_fut_volume`), deviating from D20/Pine (user decision 2026-12-02); parity runs stay TWAP.
- C20/C21b roll rules: `nearest` (NVS and engines without `fut_roll`), `volume` (fut_vwap / flow_candles). NVS verified byte-identical across the change.
- C21 yellow rule source `yellow_src` (default volume as briefed; ladder notes say delta).
- C21d: step plots and VWAP lines break at session gaps (`splitRuns`, `sessionGapSec`); scroll-to-latest button.
- Official prev close (`session_closes`) drives gap/day move/expected move; the IV baseline stays on the last 1m bar timed like the options' last trades.
- C22: (1) tests priced CE and PE at different IVs on one strike (impossible under parity); fixtures now use per-strike IV (`make_day(iv_at=)`, API seed `SPLIT`), tolerance `PULL` 0.25 where the old side-split fixture stays. (2) The disagree flag also fires on genuine option buying (raw OI counts bought calls as call writing), not only on data errors; guide says so. (3) Prev-close forward = previous session's last option closes vs last spot bar (one snapshot, no same-minute check). 1–4 Dec: CE−PE IV at the nearest strike 0.00–0.14 pts (was 3–7); OI+IV at exactly ±1: 79→4 % (1 Dec), 23→33 % (2 Dec, first-tick baseline: new weekly), 99→2 % (3 Dec), 74→3 % (4 Dec). 3 Dec OI+IV now +0.21 (10:00) … −0.41 (13:00), tracking Raw OI; no bias that day.

- Balu v3: R = (target - entry - cost) / (entry - stop), checked at the confirm close; the test trades it from the next open (opens past the stop/target are skipped). v2.2 rows in its report use a candle stop +-2 pts and a target netting exactly +1.5R.

- C23: (1) VWAP check = index close vs the `pine.fut_vwap` line (index hlc3 weighted by futures 1m volume), not the future vs its own VWAP; n/a without futures volume. (2) "From 09:15" score shown for Raw OI only (OI+IV measured from 09:15 jumps to ±1). (3) Seller leans use hysteresis (enter `w_min`, exit `w_exit`). (4) No state before 09:30 (range not formed). (5) Bell logs raw changes that last `BELL_MIN` 3 min, not every change (38–62/day otherwise). (6) Extra `rules` query param so the state follows the enabled rule lines. 1–4 Dec: pop-ups 4/4/6/3, bell 6/13/6/10 per day.

## Open issues / ASKs (resolved and historical ones in `docs/STATE-archive.md` → Open issues)
- Futures 1m volume / ticks / option OI exist only from 2026-11-26 on main (`nifty`: index, futures and option ticks; futures 1m bars) and on dev (`nifty_dev`) from 2026-11-26 for option ticks/1m bars but 2026-11-30 for futures and index ticks and futures 1m bars (measured 2026-12-09): VWAP is TWAP before that; flow, futures OI and option-score ideas need ~60 recorded sessions (~Mar 2027) before testing as signals. Kite serves no minute history or OI for expired contracts.
- Market-context research (2026-12-05/06, scratch scripts, data export `data/exports/nifty_2026-12-01_04/` untracked): price-trend label right 53–58 % over the next 30–60 min on 100 sessions (TWAP proxy), ~12 raw flips/day; a 10-min hold leaves ~3/day, accuracy after a pop-up ~51–54 % at any hold. Describes, does not predict. PCR and advance/decline: not used; untested (A/D needs constituent minute data and a dated constituent list).
- C22: OI+IV ≈ Raw OI on most minutes now (filter acts per strike); whether OI+IV adds anything is untested. 15m score flips ±1 within minutes (C23 does not use it).
- C21b: volume roll first real switch expected before the 29 Dec 2026 expiry. Engine runs are cached by snapshot/params: ticks added later for a past window are not picked up by a cached run.
- Intermittent `test_options_api::test_contract_bars_have_volume_oi_and_coverage_flags` (fixture stamps option bars at wall-clock now; off-session in the evening). Passes on re-run.
- Strategy research: no tested edge anywhere (NVS, Balu, ladder, classic setups, Balu v3 phase 1; pass rule v2). Balu v3 phase 1 (5m, 739 days): 129 trades, 28 % wins, -0.09R / -2.1 pts per trade (v2.2 zone held -0.25R / -3.2 pts on 702); a third of random entries as good. Ladder display only; GTI/ladder work parked until the futures-volume candle test (~Mar 2027).
- Holiday 2026-11-10 unconfirmed (not in `data/calendar.yml`); golden TV exports missing (`golden_tv=none`); Docker checks deferred (no Docker); live option recording window UNVERIFIED beyond recorded days.
- SENSEX on the live `nifty` DB: tick_size 0.01 set 2026-12-08 (its missing value crashed the collector in the morning reconcile). Any index given engines needs `set-tick-size` first.

## Facts discovered (keep short; more in the archive)
- Kite: tick_size 0 for indices in the master (stored as None; set via `set-tick-size`); official close ≠ last trade (30-min average); index feed froze at 15:15 on 2026-11-30.
- Dev DB: NIFTY 50 1m 2023-12-04..2026-12-04 (739 sessions); INDIA VIX 1m from 2025-11-27; DB session timezone is US Pacific (cast to UTC/IST in SQL).
- Local venv `.venv` in the repo (Makefile.local `PY`); WSL Ubuntu 26.04, Python 3.14, node 22.

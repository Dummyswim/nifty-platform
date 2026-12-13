# Engine `pine.nvs_scalper` (v1): port of `Nifty_VWAP_Spread_Scalper.pine` L29–358

Code: `backend/src/nifty/engines/nvs/{params,timeframe,engine}.py`. Port map: `docs/pine/NVS.md`. Designed on 5m (Pine parity there); runs on any 1m–1h chart (see Chart timeframe), intraday, mintick from the instrument (never invented).

**Params** (`NvsParams`): every Pine input at its default, snake_case (`ema_fast_len`, `rsi_long`, `min_dev_atr`, `target_r`, `entry_start_hm` …). Extras: `commission_pct` (0.0125, emulator), `anchor_mode` `signal_close` (Pine) | `fill_price` (twin: re-anchor stop distance/target to the fill open, decline if `risk<=0`, `risk>1.25*maxRisk*ATR` or the cost rule fails; a declined fill releases the day's trade count), `ema_seed` `first`|`sma`. `ui` (labels, bands, colours) is outside `config_hash`.

**Outputs.** Plots: `vwap ema_fast ema_slow buy_near buy_far sell_near sell_far stop target`. Events: `signal` (close, stop, target, risk_pts, why) · `entry` (fill open) · `exit` (reason, r, price) · `stop_update` (BE ratchet). Overlays: signal/entry/exit `marker`, stop and target `line` from the signal bar to the exit time (initial levels). Trades via `BrokerEmulator` (tv mode); `r_multiple` is the script's net/risk (costBps), exit reasons `TP SL BE_STOP VWAP_LOSS STRETCH_STALL RSI_FADE TIME EOD SESSION_END`. Panel: 8 rows as the Pine dashboard.

**Regenerate / check:** `make parity E=pine.nvs_scalper` · `make test T=backend/tests/unit/engines/nvs` · twin log: `python reference/oracle/vwap_scalper.py backtest --csv reference/oracle/data/nifty_1m.csv --minutes 5`.

**Oracle result** (5m session-anchored resample of `nifty_1m.csv`, `tv` mode, `signal_close`): entries 15/15 (fill bar, side, price ±0.01); exits 14/15 (same bar and reason).
Diffs vs the twin, all expected:
- 11-03 long (entry 12:30): TP at 23702.90 on 13:15 vs twin 23702.38 on 13:05. The twin re-anchors the target to the fill price (Pine anchors to the signal close), so the twin's lower target hits two bars earlier. Same entry, same reason.
- Every TP/SL/BE price differs by a few points for the same reason (stop/target = signal close ∓ risk, rounded to the mintick; twin is unrounded and fill-anchored). Rs differ accordingly (e.g. −1.212 vs −1.213 R, TP 1.017 vs 1.159 R).
- EMA seeded with the first close (`ema_seed=first`), RSI both-zero = 100, flips counted per Pine window: none changed an entry on this data.
- The twin keeps the trailing partial 5m bucket (11-16 14:45, 4 of 5 bars); the runner emits only finalized bars, so it is dropped. No entry or trade is affected (entries end 14:45 bar end; the last trade closed 12:30).
- Exit timestamps: close-filled exits (`EOD`, `SESSION_END`) are stamped with the bar END by the emulator; the comparator maps them to the bar start (twin convention).

**Chart timeframe** (user decision, not in Pine; `tf_adapt` default on, `vwap_source` default `auto`). The engine runs on the chart's timeframe (`live_tf`). The inputs were tuned on 5m, so with `tf_adapt` the clock-type counts keep their 5m duration: `n_tf = ceil(n_5m × 5 / tf_minutes)` for `warmup_bars` (floor `min(warmup_bars, ema_slow_len)`), `min_sess_bars`, `cooldown_bars`, `max_hold_bars`, `chop_bars` (≥ 3); `speed_bars` and `rsi_cross_bars` follow minutes too but never exceed their 5m count. Indicator lengths (EMA 9/21, RSI 14, ATR 14) and every ATR/R/bps threshold stay in chart bars (thresholds scale with the chart's own ATR). `nvs/timeframe.py::resolve_bars`:

| chart | warmup | min_sess | cooldown | max_hold | chop | speed | rsi_cross |
|---|---|---|---|---|---|---|---|
| 1m | 150 | 25 | 10 | 75 | 100 | 3 | 3 |
| 3m | 50 | 9 | 4 | 25 | 34 | 3 | 3 |
| 5m | 30 | 5 | 2 | 15 | 20 | 3 | 3 |
| 10m | 21 | 3 | 1 | 8 | 10 | 2 | 2 |
| 15m | 21 | 2 | 1 | 5 | 7 | 1 | 1 |
| 30m | 21 | 1 | 1 | 3 | 4 | 1 | 1 |
| 1h | 21 | 1 | 1 | 2 | 3 | 1 | 1 |

VWAP `auto`: chart bars up to 5m (Pine), the 1m bars inside each chart bar above 5m, so 10m–1h charts show one session VWAP (`chart` | `1m` force either). The short last bucket (10m 15:25–15:30, 30m/1h 15:15–15:30, spec 02 `partial_bucket`; detected by bar length because the runner strips flags) only feeds VWAP and exits: no indicator update, no entry. Above 1h (or 1d) `tf_adapt` raises `ConfigError`; `tf_adapt=false` + `vwap_source=chart` is the previous engine on every chart. 5m output is identical either way. On 1h only bars ending 11:15–14:15 can enter; on 30m and 1h the chop filter cannot block (its 4- and 3-bar windows sum ≤ 3 and ≤ 2 flip flags, `max_vwap_flips` 3). Real sample (17 sessions), signals before → after: 1m 18 → 6, 3m 12 → 9, 5m 15 → 15, 15m 6 → 6, 30m 2 → 2, 1h 0 → 1. This is portability, not an edge: the C18 pass rule was not run on any of these timeframes.

**Pine ≠ port:** none at 5m. Other charts: the chart-timeframe rules above (Pine counts every input in chart bars and uses chart-bar VWAP). TradingView golden still decides `ema_seed`, `round_to_mintick`, RSI both-zero and the first-bar ATR (see STATE Open issues).

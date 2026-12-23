# research.scalp_map

One indicator for the whole chart: levels, order blocks, fair value gaps, structure, compression boxes, trendlines,
futures-flow candle colours, and one setup (a reversal candle at a marked zone, entered at the next bar's open, with a
floor-lock-trail exit). The base behaviour is described in the engine's docstrings (`backend/src/nifty/engines/scalp_map/`).
UNTESTED: nothing here has a measured edge.

## GTI rules (version 2, `nifty.engines.gti`)

Every switch is off by default. With all of them off, the output equals version 1: pinned by
`tests/test_scalp_map.py::test_defaults_reproduce_v1`, which ignores only the identity fields (engine version,
config hash, event id).

Unchanged in every mode:
- 4 trades a day, both sides, entries 09:30–14:30, exit everything at 15:15;
- floor-lock-trail exits;
- the 25-point index stop cap.

Fidelity tags: [S] stated by GTI, [I] our reading of him, [G] our guess. All values are PROVISIONAL.

| Rule | Setting (default) | Behaviour |
|---|---|---|
| Ladder inside the engine | `d_atr_len` 20, `d_slope` 0.69, `w_atr_len` 5, `w_slope` 0.68, `atr_method` rma, `vp_bin_pts` 5 | Daily and weekly zones built the way `pine.ladder_zones` builds them (`gti.zones.ZoneTrack`). The first week a run sees has no week open and does not feed the weekly ATR. Live warm-up is 60 sessions. |
| B-01 golden line | `golden_mode` off / veto / score; `golden_src` week_open / fut_vwap_week / vp_poc_week; `golden_eps_atr` 0.05 | veto: no long below the line, no short above it (NO TRADE tag `golden`). score: being on the trade's side counts as a confirmation. VWAP and POC weigh the index's hlc3 by futures volume, so they are a proxy (only on sessions with ticks). |
| B-02 magnet | `k_mag` 0 (= off; GTI 1.5) | More than k daily ATRs from the golden line: skip trades further away (tag `magnet`). |
| B-08 score | `use_score` off, `min_conf` 3 | Items: zone, golden (score mode only), structure, institutional candle in the last 3 bars, pattern. Against-trend stops being a veto (the structure item is simply missing); flow strongly against (delta z ≤ −`flow_veto_z`) costs one point instead of vetoing. Too few gives NO TRADE tag `score`. The signal carries `score` and `items`. Time, count, quiet-market, candle-size, option-stop and room checks stay hard. |
| Colour | `color_rule` agree / actor; `proxy_colors` off (`proxy_size` 1.5, `proxy_yellow` 2.0, `proxy_yellow_bf` 0.3, `money_bf` 0.6) | actor: zone_reader's colour (flow alone; the close need not agree). proxy: colour from price when the bar has no futures flow (A3). |
| R-01 option stop | `sl_max_opt` 20, `delta` 0.5 | Index stop × delta above 20 premium points gives NO TRADE tag `option stop`. Applies only when a GTI switch is on, so version 1 settings (even with `max_risk_pts` above 40) keep version 1 output. |
| Stop orders | `stop_ttl` 3 | New setups place a stop order. It fills on the first 1m bar that reaches the trigger, at max(open, trigger) for a buy (min for a sell). It lapses after 3 bars, past its time limit, or at the session end (alert NO ENTRY). While it waits, the action card says WAIT (action code 4). |
| C-09 strong → weak → failed break | `setup_c09` off; `c09_strong_bf` 0.6, `c09_strong_atr` 1.2, `c09_weak_ratio` 0.5, `c09_bars` 3, `c09_sl_opt` 7, `near_atr` 0.5 | A strong bar, then a weak one; within 3 bars a break of the weak bar in the strong bar's direction arms a stop order the other way at the weak bar's far end. The extreme must sit near a ladder zone edge, the previous day's high/low or the last swing. The stop is beyond the extreme; rejected above 7 premium points (14 index at delta 0.5). |
| T-09 double trap | `setup_trap2` off; `trap_bars` 20, `eps_atr` 0.05 | A sweep of a daily ladder zone's outer edge or the previous day's low/high, then within 20 bars a sweep on the other side: a stop order against the side trapped second, beyond the second bar. |
| X-01 / X-02 first candle | `setup_first` off; `first_until` 11:15, `trigger_pad_pts` 0.05 | On the session's first bar only (its own start time). Needs cross-timeframe compression (a daily buy zone over a weekly sell zone, or the reverse), the close within it ± 0.5 ATR, the golden-line side, and a blue (long) or magenta (short) colour. Stop order 0.05 beyond the bar; stop behind the overlapping zone, at most 25 points. |
| C-06 / T-08 exits | `exit_unstructured` off, `exit_stall` off, `equal_body` 0.1 | In profit at a bar's close and the bar is unstructured (no GTI shape and body < 60 % of the range) or a stall (inside bar, equal bodies, diamond): exit at the next bar's open (reason `UNSTRUCTURED` / `STALL`). |

Not built here (see the design): the GTI day rules (1–2 trades, one side, his time windows), by the user's decision, and
C-06's "no break entries for 3 bars". New setups keep floor-lock-trail instead of GTI's next-zone / 2R targets.

Strategy test: `nifty strategy-test --scalp-map --set "name:k=v,k=v" …` runs the defaults and each set, as price only
(every session) and with futures flow (the engine still runs every session; only trades on days with stored ticks
count). Latest report:
`docs/research/gti-scalp-map-strategy-test.md`.

## Display: rejected setups
`ui.show_rejected` (on by default) shows or hides the grey "✕ reason" text at setups the rules refused (overlay ids
`nt:`). Display only: the signals, the NO TRADE events and the action card do not change. `show_no_trade` is the engine
setting that stops the events themselves.

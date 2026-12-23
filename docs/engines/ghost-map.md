# Ghost Map (`research.ghost_map`): the map (step 1a) and the trades (step 1b)

The GTI rules (GHOST_MAP_BUILD_BRIEF.md, Part B) drawn as one map on the NIFTY index chart (default 3m). **Nothing
in it has a tested edge; every [G]/[I] threshold is a PROVISIONAL setting.** Step 1a reads and draws the map.
Step 1b adds named setups, the confirmation score, no-trade reasons, GTI's day rules by default, trades filled on
1m bars and `strategy-test --ghost-map`. Design: `docs/superpowers/specs/2026-12-21-ghost-map-design.md`.

## Data
- **Index bars** (1m, resampled).
- **Futures flow** (ticks, from about 2026-11-30) for the colour. With no ticks, the OHLC proxy colour is used
  (Part B A3) and tagged `proxy` in the `state` events and the panel.
- **Futures 1m volume** only for the golden line's VWAP / POC sources.

## Per bar
| Rule | What | Where |
|---|---|---|
| A3 | Colour: `base_color` from futures flow (blue / black any candle direction, yellow), else the price proxy | `zone_reader.rules`, `gti.candles.proxy_color` |
| A2 | Read: direction from wicks and body | `gti.candles.structure_read` |
| A4, S-01, S-02 | Daily zones (RMA ATR 20, slope 0.69), weekly zones (ATR 5, 0.68) and 4H zones (daily ATR, fixed at each 4h bucket), each fixed at its period's open. Battlefield = daily [Demand top, Supply bottom] | `gti.zones.ZoneTrack`, `ladder.zones` |
| S-03, S-05 | Compression, decided on the session's first bar. It needs an overlap of a buy zone of one timeframe with a sell zone of another, and the first bar's close within the overlap ± 0.5 ATR. Its type is LEVEL / ZONE / AREA. Repeated boxes count once (the first 4H bucket repeats the daily ladder) | `gti.zones`, `ghost_map.state` |
| S-04 | Accumulation: cross-timeframe gap ≥ 1 daily ATR (and price inside the battlefield for the phase) | `gti.zones.accumulation_gap` |
| B-01, B-02 | Golden line (week open by default; also futures-volume VWAP or POC), price side and magnet distance | `gti.zones` |
| A5 | Swings (pivots 3/3, known 3 bars late) and structure (HH+HL / LL+LH) | `ghost_map.state` |
| P-03 | Phase, first true of: compression; manipulation (a sweep of an outer zone edge or the previous day's high / low in the last 5 bars, or a yellow candle in the last 90 min); accumulation; distribution (needs ticks); correction (38–62 % retrace of the last leg) | `ghost_map.state` |
| P-04 | Day type: DIRECTIONAL if the day opened in compression or moved ≥ 0.6 daily ATR from its open, else RANGE | `ghost_map.state` |
| C-01, C-03..C-07 | Pin, real hammer / shooting star, belan, strong / master doji, unstructured, probability class with his claimed odds | `gti.candles` |
| T-01..T-03, T-05, T-06, T-08, T-09 | 3-flag, 4-flag, GTI M / W (equal tops are FAKE), whale / shark W, stall, double trap | `gti.patterns` |
| G-01..G-05, G-07 | Gaps beyond the leg's extreme; an opposite gap restarts the count. At count 2, a line through the gap bars' wicks (lows for an up line). Touches are counted as visits: touch 3 = no trend entries, touch 4 = break armed. The line is broken by a close through it and invalid 300 points from its second point. The 4th gap is flagged | `ghost_map.gaps` |

## Outputs
- **Plots:** `gm_color` (colour codes 1–4). Its switch `show_colors` is **off** by default so it doesn't fight
  flow_candles / zone_reader. Also hidden `phase` (code: none 0, compression 1, manipulation 2, accumulation 3,
  distribution 4, correction 5), `score` (the bar's first candidate, after the C-07 adjustment), `bias` (golden
  side) and `golden`.
- **Overlays** (`gm:` ids, every element has `meta.rule`), with display switches:
  - `show_states`: battlefield box (projected), compression box, golden line per day.
  - `show_patterns`: M / W legs, neck and tag (FAKE marked), flags, double trap, stall.
  - `show_candles` (off by default): candle labels.
  - `show_gaps`: gap labels, gap lines and dashed extensions to each touch, touch / broken / invalid marks.
  - `show_trades`: signal markers `gm:sig:` (at the trigger) and trade lines `gm:tr:` with an exit label.
- **Events:** `state` {phase, compression, day_type, proxy} on each change; `signal` {setup, rule, side, entry,
  trigger, stop, target, score, need, items, proxy, kind}; `no_trade` {setup, side, score, reasons}.
- **Trades:** `TradeRecord`s with flags `setup=`, `proxy=0|1`, `score=`, `risk_pts=`.
- **Panel:**
  - phase, day type, today's compression, accumulation gap, zone timeframes
  - golden line, side and magnet; structure
  - the last bar's read and class, colour source, last pattern, last gap
  - today's trades, side and lock; the position or waiting order; the last signal and no-trade reason
  - the PROVISIONAL warning; the engine error, if any.

## Trades (step 1b)
Order of work on each bar (brief section 13): the book fills the orders placed at the last close on this bar's 1m
bars and walks the open position; then, at the close, exits decided there (X-03 close stop, R-09) are queued for the
next open, the setups propose candidates, each is scored and checked, and the first clean one (or OCO pair) is
placed. One position at a time (R-05).

| Setups (switch `use_*`) | Entry / stop / target |
|---|---|
| X-01 / X-02 first 3m bar in compression (golden side, blue / black) | stop beyond the bar ±0.05, alive to the window's end; X-01 stop max(overlap bottom − 2, entry − 25), X-02 entry + 25; next zone |
| X-03 zone to zone (close through a zone edge, golden side, blue / black on this or the last bar) | next open; a close back through the zone's far edge exits (intrabar stop 2 beyond it); next zone, on touch |
| X-05 double trap (T-09) | stop at the trap bar's far end; 2 beyond its other end; next zone |
| X-06 strong, weak, failed break (C-09), near a zone edge, PDH/PDL, swing or CPR | stop at the weak bar's other end; 2 beyond the extreme, at most 7 option points; ≥ 25 option points and ≥ 2 R |
| X-09 hammer on the CPR at a buy zone | stop at its high; 2 under its low; next zone |
| X-11 a stop-out, then a W (M) and a close beyond the stop-out bar within 10 bars | stop there; 2 beyond the extreme since; next zone |
| C-05 strong doji | OCO stops at its high and low; the other end; next zone |
| C-08 money candle | limit at 50 % of the body; 2 beyond its far end; next zone. No chase near its end for 5 bars |
| C-10 red bullish pin at a buy zone (mirror) · C-11 third +1 read in one buy-zone visit (mirror) · C-12 4th / 5th counter bar in a leg | stop at the bar (visit) extreme; 2 beyond the other end; next zone |
| T-01 3-flag · T-02 4-flag | stop at the reversal bar's far end; its other end (T-02: +2); the flag's origin |
| T-03 M (needs one more confirmation, T-04) · T-05 W (whale: two zones, T-06) | stop at the neck; half way back to the top / low; next zone. FAKE (equal) tops / bottoms never trade |
| T-13 hammer, flag, sweep of the flag low | stop at the sweep bar's high; 2 under its low; next zone |
| G-04 touch 4 (BREAK) · G-06 W 250–350 under the top after gap-down 2 · G-07 4th gap, read against it at a zone | stop at the bar's far end / the neck; next zone / the pre-gap close |
| Tick rules, off by default: X-07 yellow box OCO (long needs one more), X-08 fuel close (next open), I-03 / I-04 trap then the next blue / black bar | as the brief |

Every candidate gets the **A7 score** (zone, golden only when `golden_mode` = score, structure, institutional colour
in the last 3 bars or a trapped actor, a GTI pattern its way in the last `pattern_bars` bars or the setup itself),
minus 1 when the bar is not at its zone (C-07). It needs `min_conf` (3), plus 1 for a BREAK outside compression
(P-05), plus the setup's own extra (T-04, I-02). **No-trade reasons**, all listed in `no_trade`: N-01 accumulation,
N-02 yellow lock (switch), N-03 score, N-04 mixed colours box, N-05 two blacks swept (switch), N-06 against
structure, N-07 compression AREA, N-08 no pattern (switch, off), N-09 other side today (B-03), N-10 outside
09:15–11:15 (B-04; `pm_window` off), N-11 stop > 25 index or > 20 option points (R-01, delta 0.5), N-13 golden
side (B-01 veto), B-02 stretched ≥ 1.5 daily ATR from golden, B-06 two trades done or locked (25 option points or 2
R realised), C-06 / T-08 no BREAK after an unstructured bar or inside a stall box, C-08 no chase, G-04 touch 3,
C-05 master doji, R-05 position or order live, R-03 no target beyond the trigger.

**Fills (B-09):** stop orders live `stop_ttl` (3) bars and never past the window's end; a buy stop fills at
max(open, trigger) on the first 1m bar reaching it, a limit at min(open, trigger), "next" at the next open. On each
1m bar the stop is checked before the target; a bar opening through either fills at its open; the fill bar checks
only the stop. **Exits:** stop, target (TP1 = 25 option points / delta when nearer, R-02; the whole unit, no
partials), X-03 close stop, R-09 (in profit and an unstructured bar or a stall; a master doji against) at the next
open, 15:15 (B-05). **Cost** in the engine is scalp_map's (3.1 + 0.1 per minute); the strategy test re-prices at
its flat cost.

## Phase 2 (version 3, every switch off by default)
Defaults give exactly the step 1b output (pinned by `tests/unit/engines/ghost_map/test_golden.py`). Design:
`docs/superpowers/specs/2026-12-22-ghost-map-phase-2-design.md`; why: `docs/research/ghost-map-phase-2-recommendation.md`.

- **Setups:** X-04 (LVT and a bull cluster armed, then a W; mirror needs `st_dir` -1), I-09 (an LVT / ST arms
  W / M breakouts for `arm_bars`), I-10 (a buying / selling end places a fade stop for `be_bars`), S-09 (two
  finished half-sessions shaped b and P place OCO stops at their joint range), IR-02 (a touch of yesterday's
  VAL / POC with the low at the lower Bollinger band and RSI under `rsi_lo` and rising; mirror).
- **Gate:** I-01 strict colour (`h_min` of zone, body, wick, volume), I-05 fuel as `inst` (`fuel_inst`), I-08
  session bubble bias as a score item (`bubble_score`), I-10 veto (`be_veto`), I-11 mixed cluster veto
  (`use_i11`), B-07 full set (`mixed_full`: valid bubbles, LVT, BE; the candle outranks indicators, P-02), A7 `c_bb` (`bb_score`), S-06 tight
  value area and S-08 squeeze / flat feeding the phase (`vp_comp`, `bb_phase`).
- **Data:** the flow detectors (`gti.flow` Retest, EndOfLeg, BubbleCheck, Cluster) run only on bars with
  futures ticks. The volume profile uses futures volume, else tick buy + sell; without either, or with
  volume on fewer than `vp_cover` (90 %) of its bars, it is n/a and S-09 / IR-02 / `vp_comp` never fire.
  Bollinger and RSI use index closes and work on every session. The 15m Bollinger (S-08) needs a chart of
  15 minutes or less (above: n/a); a bar belongs to the half-session holding its midpoint. Without volume,
  `h_min` asks for at most the three conditions it can see (zone, body, wick). Clusters count valid bubbles
  only, and a bubble confirmed a bar late marks its own bar in the mixed-signals window.
- **Outputs:** `gm:vp:<day>` zone (yesterday's value area, `show_profile`); panel rows "Bollinger (15m)",
  "Value area (yesterday)", "Bubbles (session net)" when their switches are on; no-trade reasons "I-10 buying
  end", "I-10 selling end", "I-11 mixed cluster"; score items "bb", "bubbles".

## Phase 3 step 1 (version 4, every switch off by default)
Defaults still give exactly the step 1b output. Design: `docs/superpowers/specs/2026-12-21-ghost-map-phase-3-step-1-design.md`.

- **Data:** futures OI per minute (the last tick OI of the session's front-month future) and ATM IV per minute
  (market-context series, mean of call and put), loaded only when a switch uses them (`needs_fut_oi`; batch runs: CLI
  backtest, worker, strategy test). The live chart has neither: those rows show n/a. Only the recorded tick
  sessions have them.
- **Rules:** `oi_score` adds "oi" when the OI over `oi_bars` built up the trade's way; T-10 (`use_t10`) a pole-and-
  flag break with rising OI and structure the same way vetoes BREAK entries that way on the break bar ("T-10 real
  flag, no chase") and later fades the move at break + `t10_r` x flag risk on a reversal; T-11 (`use_t11`) an
  up-break with falling OI shorts a close back inside the flag (stop above the highest high since the break); S-07 (`use_s07`) a low opening ATM IV (09:15-09:30,
  lowest `iv_pct` % of `iv_hist` sessions, n/a before `iv_min` and on charts above 15m) with compression counts
  as compression. A bar that rejects a flag (too deep or too long) starts the next pole.
- **Moon calendar** (`cal_on`, computed: Meeus lunar and solar series, Lahiri ayanamsa; our definitions): K-01
  Panchak, K-02 failed Panchak then Amavasya, K-04 higher high after Purnima give a bearish bias; K-03 adds a note.
  The bias only reorders candidates with equal scores (P-07).
- **Outputs:** panel rows "Futures OI (5 bars)", "ATM IV (open, percentile)", "Moon (computed)" when switched on;
  setups "T-10", "T-11"; score item "oi".

## Phase 3 step 2 (version 5, X-10 off by default)
H-01 (heavyweight breadth, our hypothesis) is not built (user decision 2026-12-21); no index weights anywhere.
- **Stock data:** `HEAVYWEIGHTS` (default `HDFCBANK,ICICIBANK,RELIANCE,INFY,BHARTIARTL,TCS`; our pick: top 5 by
  index weight, an estimate, plus TCS, the course's X-10 example). The instrument master keeps those NSE EQ rows;
  the collector records them like India VIX (FULL mode, 1m bars, gap backfill, no engines), plus every tick and the
  5-level book since version 6 (below); `nifty kite-backfill-heavyweights --from --to` downloads history (one line per stock).
- **X-10** (`use_x10`): each stock keeps its own weekly ladder zones (`gti.zones.ZoneTrack`, Nifty's settings), fed
  its own bars (the stock's minutes inside each chart bar). The lean arms when, on one bar, any stock overlaps its
  weekly `supply` / `supply_target` zone, the Nifty bar overlaps a daily sell zone, and the candle is blue and makes
  the session high so far. It lasts the rest of the session and adds score item "x10" to shorts only; it never
  opens or blocks a trade. A stock needs `w_atr_len` whole weeks before it has zones.
- **Inputs:** batch runs only (CLI backtest, worker, strategy test), loaded only when `use_x10` is on
  (`needs_stocks`); the live chart shows n/a.
- **Outputs:** panel row "Heavyweights at weekly resistance" (symbols, "none" or "n/a (no stock data)", plus
  "X-10 lean on"); score item "x10".
- **Missing data:** a stock with fewer minutes than the index inside a chart bar (a halt, a gap) is n/a for that
  bar; a stock without a bar at the session's open sits that session out, so its day / week open is always a
  real open. A bar touching both a daily buy and a daily sell zone is not "at daily resistance" (as `at_sell`).
- **Strategy test:** the X-10 row is judged on the sessions that have stock data only.
- **Limits:** the stock list is ours, not NSE's, and membership changes are not tracked; splits / bonuses in a
  stock's history are not checked (a split would shift that stock's weekly zones for a few weeks). If a stock
  misses a week's first session, its week opens on its next session's open.

## Heavyweight buying / selling (version 6)
UNTESTED: no stock ticks were recorded before this version, so there is no history to judge it on.
- **Shared calculation:** `nifty.marketdata.stock_flow` (pure) is the only copy. Any engine reads it with
  `ctx.stock_flow(bar, win)`; `option_advisor.py` reads it as "Stock orders". Per stock and minute: volume signed
  by the futures flow's classifier, and the average (bids - asks) / (bids + asks) of the 5-level book. The reading
  is an equal-weight -1..+1 over the last `win` minutes (60 % trades, 40 % book), buying from +0.25, selling from
  -0.25. A stock needs 60 % of the minutes, and four stocks are needed, else n/a. All thresholds PROVISIONAL.
- **Inputs:** live from the collector's ticks; batch from `ticks` / `tick_depth` (`db.stock_flow`), the whole run when
  `stock_score` is on (`needs_stock_flow`), else the last session for the panel row.
- **Outputs:** panel row "Heavyweight orders (5 min)", always shown. `stock_score` (off): a basket leaning the
  trade's way adds score item "stocks"; it never opens or blocks a trade by itself.

## Live safety
The first exception switches the engine off (plots NaN) and shows the error on the panel. `warmup_sessions` is 60.

## On the stored sessions
Run 2026-12-21, 750 sessions, 3m, `scripts/research/ghost_map_run.py`. Descriptive only.
- **Bars by phase:**

  | Phase | Bars | Share |
  |---|---|---|
  | none | 41,494 | 44 % |
  | manipulation | 39,448 | 42 % |
  | correction | 8,043 | 9 % |
  | compression | 3,750 | 4 % |
  | accumulation | 851 | 1 % |
  | distribution | 56 | – |

  Distribution needs ticks, which exist on only 16 sessions.
- **Compression** on 30 of 750 days (27 ZONE, 3 LEVEL).
- **M / W:**

  | Tag | Count |
  |---|---|
  | M FAKE | 866 |
  | W FAKE | 554 |
  | M | 452 |
  | W | 50 |
  | W (shark) | 10 |
  | W (whale) | 5 |

- **Manipulation is broad** even with outer edges only. A proxy yellow candle (wide range, small body) opens a
  90-minute window on most days. Step 1b's setups, not the phase, have to carry the selectivity.

## Limits
- Step 1b trades one unit with no partial booking (R-02's 50 %, C-02's 80 % are not modelled).
- C-08 places only E2; C-12 and the I-03 confirm are stop orders where the brief reads as close rules.
- Compression uses cross-timeframe overlap by default; the volume-profile version (S-06) is the Phase 2
  `vp_comp` switch and needs futures volume.
- At 09:15 the 4H zones repeat the daily ones, so the decision is in practice daily against weekly.
- The gap line uses the gap bars' wicks; his "two top points" variant is not built.
- Distribution needs futures flow, so it never fires in backtests without ticks.

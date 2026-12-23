# Futures VWAP and flow candles (`pine.fut_vwap` C20, `pine.flow_candles` C21) – display only

Neither engine trades. Both use NIFTY monthly futures data on an index chart (the index has no volume on Kite).

## Data (Step 0 findings, 2026-12-05)
- The collector subscribes, per underlying, the **nearest-expiry monthly future** (`front_month_future`, chosen
  when the collector starts) in **FULL** mode. Every tick goes to `ticks`: last price, cumulative `volume_traded`,
  OI, best bid/ask and their quantities (depth level 1). C20 adds `last_qty`, `total_buy_qty`, `total_sell_qty`
  (migration 0010; older rows NULL).
- Futures 1m bars (`bars`, `kite:NFO:NIFTYyyMMMFUT`) come from the live ticks plus Kite historical backfill; dev DB
  from 2026-11-30 (main from 2026-11-26; both measured 2026-12-09). Ticks exist only for sessions the collector ran (dev: 2026-11-30..12-04).
- **Roll (C21b, user choice)**: the collector also records the **next-month NIFTY future** (FULL mode, same tick
  fields; bars and ticks only, no engines). Two rules in `nifty.db.fut_volume`:
  - `nearest` – NVS and every engine without `fut_roll`: the nearest month stored that session. Pinned, so NVS
    never picks up next month (before C21b only the nearest month was recorded, so this is what NVS always used).
  - `volume` – default `fut_roll` of `pine.fut_vwap` and `pine.flow_candles` (param, alternative `nearest`): the
    nearest month, unless a later month traded more over the **previous** session (no same-day lookahead).
    Live: chosen at collector start from the stored volumes of the last session (`live_contract`); index bars wait
    for the minute of every weighting future in use.
  - Until next-month data exists (first recorded session after this change) both rules give the same contract,
    so nothing changes in practice; the first real difference is expected in the days before the 29 Dec 2026 expiry.

## `pine.fut_vwap`
Contract by `fut_roll` (default `volume`). Each 1m bar of the chart bar adds its hlc3 weighted by that minute's futures volume; missing minutes are left out
(counted in the panel); a session with no futures volume is TWAP, drawn as plot `twap`, not `vwap`.
MVWAP (C21e, user choice): `mvwap_reset="session"` (default) = mean of today's VWAP values only, expanding
until `mvwap_len` (50) bars then rolling, line broken at each open; `"continuous"` = the old SMA(50) across sessions. On a 1m chart this equals NVS's VWAP; on 5m it differs
(NVS weights the whole 5m bar's hlc3 by the 5m volume; up to ~20 pts early in a session on 2026-11-30..12-04).
NVS is untouched.
MVWAP note (C21d, applies to `mvwap_reset="continuous"`): after each session open the VWAP restarts at the new level, and a 50-bar SMA of that step
is a straight ramp for 50 bars (on 5m about 4 hours), e.g. 2 Dec 2026: VWAP 228 pts lower at the open, MVWAP
25958 -> 25663. That is the formula, not missing data. The chart breaks the VWAP line at each session (no joiner).

## Buy/sell classification (`nifty.marketdata.flow`)
Volume of a tick = rise of the day's cumulative volume since the previous tick (the day's first tick is a
baseline: it includes the pre-open). Quote rule with the previous tick's best bid/ask; inside the spread or no
depth: tick rule (up = buy, down = sell, unchanged = last direction); no direction yet = split 50/50.
A FULL tick is a snapshot: trades between two snapshots are signed together by the last price (approximation).
Check on 2026-11-30..12-04: per-minute tick volume equals the 1m bar volume (median ratio 1.00), buy share 49.6 %.

## `pine.flow_candles` (thresholds PROVISIONAL)
| Colour | Code | Rule (chart bar direction) |
|---|---|---|
| Strong buying (blue) | 1 | delta z >= k and close > open |
| Strong selling (magenta; was black) | 2 | delta z <= -k and close < open |
| Operator / absorption (yellow) | 3 | \|z\| >= k with delta against the candle (`yellow_src`: volume (default, as briefed) or delta, as ladder-notes §12.3), or volume z >= k with body <= 0.3 x range |
| Exhaustion (parrot green) | 4 | the yellow rule on an up bar, when `exhaustion_green` |

z: rolling over the last 50 bars that have flow (20 needed), or vs the same time of day over 20 earlier sessions
(`tod_baseline`, 5 needed). k = 2.0. Bubbles: volume z bands 3/6/9/12 (marker at the low for net buying, high for
net selling since version 3, the other way round before; radius by band). On 2026-11-30..12-04 (5m): 6 strong buying, 12 strong selling, 9 operator of 375 bars, 10 bubbles.
The rules are inferred (ladder-notes §1, §11.2, §12.3–12.4); test them as signals only with ~60 sessions of ticks (~Mar 2027).

## GTI marks (version 2, every switch off by default)
These come from `nifty.engines.gti.flow` (GTI_EXECUTION_FORMULAS I-02..I-12). They are display labels only, with
ids `flow:gti:<t>:<kind>` and no trades or events. At defaults the output equals version 1 (golden test
`flow_golden_v1.json`), and the candle colours are unchanged.
- **The detectors' colour.** They read the GTI colour `zone_reader.rules.base_color`: blue or black when delta z is
  at least k with volume z above 0, whatever the candle's direction, and yellow when volume z is at least k. A label
  can therefore disagree with the colour drawn on the candle.
- **Which bars they see.** Every bar. A bar without ticks has no colour and no z, so it never starts a mark or
  passes a flow test, but it still counts in price windows: trap hold, lock box and break, swings, the BE / SE high
  window, two-black adjacency, and the bar after a bubble (a bubble whose next bar has no ticks, with no match
  before, is invalid). Bubbles in the cluster sets are any bubble, valid or not (B-07 says "buy bubble").
- **Zones.** These are the daily ladder, built as zone_reader builds it (`atr_method`, `d_atr_len`, `d_slope`). A bar
  is at a buy or sell zone when it overlaps zones of one side only. Zone marks need `d_atr_len` sessions of warm-up
  (`warmup_sessions` 60), and the panel says "warming up" until then.
- **ATR.** Session-adjusted RMA(`atr_len` 14) of the chart bars. The price tolerance eps is 0.05 ATR.

| Switch | Mark | Rule (defaults) |
|---|---|---|
| `show_lock` | yellow lock box; lock break ↑ / ↓ / whipsaw | A yellow bar locks for `lock_min` 90 minutes (bar start times, so it works on any timeframe). The box spans the lock's high and low and is drawn once the lock ends. The first bar through it marks the break (through both sides = whipsaw). A yellow during the lock is ignored. |
| `show_trap` | trapped sellers / trapped buyers | A black bar at a buy zone whose low holds within eps for the next `trap_bars` 3 bars; a blue bar at a sell zone mirrors it. |
| `show_fuel` | fuel n; "n blacks, close above" | Black bars counted in the current visit of a buy zone. Once there are `fuel_n` 3, the first close above their highest body top fires. Blues at a sell zone mirror it. |
| `show_retest` | LVT; ST ↑ (or ↓) | A level is retested when price has left it by `retest_atr` 0.5 ATR and is back within `touch_atr` 0.15 ATR. Levels are the day's zone edges, today's blue and black highs and lows, and swings. LVT = quiet (volume z ≤ `lvt_zv` −0.5) and closes at or above support. ST = quiet with \|delta z\| < `st_zd` 1, either from below a level or on the first such bar of a sell-zone visit. `st_dir` (+1 sellers turn buyers / −1 sell initiation) only sets the label and role. These marks arm a setup only. |
| `show_end` | BE / SE | BE: in an up leg (close above the last swing low), on a new `end_bars` 5 bar high, with delta z below the last swing high's by more than `end_div` 1, or a climax (volume z ≥ k with an upper wick ≥ `end_wick` 0.4 of the range). SE mirrors it. Swings are pivots of `swing_len` 3. |
| `show_bubble_check` | valid / invalid | A bubble is valid when bar i−1, i or i+1 has its side's colour, so it can be decided one bar late. The session net sums the bands of valid buy bubbles minus valid sell bubbles. The bias appears in the panel when \|net\| ≥ `bias_min` 2. |
| `show_cluster` | bull / bear cluster; mixed: sideways | At least 2 bars with a bull signal (blue, buy bubble, LVT, trapped sellers) within `cluster_bars` 5 flow bars, with their closes spanning ≤ `cluster_atr` 0.5 ATR. Bear signals (black, sell bubble, BE, trapped buyers) mirror it. Bull and bear together = mixed. |
| `show_two_black` | 2 blacks: sweep / retrace / sell on rise | After two black bars in a row, the next `two_black_bars` 20 flow bars are watched for the first of: sweep (low below both by eps, close back above), retrace (close above both), sell on rise (high back between the 2nd bar's low and the 1st bar's mid, with a bearish structure read). |

Every switch runs all the detectors, because clusters use trap, LVT, BE and bubbles; the switches only choose what is
drawn. A session roll drops any open lock, trap, watch or pending bubble.

Descriptive counts on the 16 tick sessions are in `docs/research/gti-flow-candles-marks.md`. They are too few to read:
LVT came out slightly positive, ST read as a buy came out negative (`st_dir` is disputed), and the lock breaks mostly
reversed.

## Chart
`PlotSpec.kind = "color"` is a per-bar code the web applies to the candles (`barColors`, `FLOW_COLORS`) when the run is
on the chart's own timeframe; toggles `show_colors`, `show_bubbles`, `show_delta`, `show_panel`; colours are display settings (C21c) `color_strong_buy` #2962ff, `color_strong_sell` #e040fb (magenta: black was invisible on the user's dark chart; teal too close to blue), `color_operator` #ffd600, `color_exhaustion` #76ff03, `color_bubble_buy` / `color_bubble_sell` (codes unchanged); VWAP toggles
`show_vwap`, `show_mvwap`. Bars without flow keep the normal colours.
`pine.zone_reader` reuses these codes and colour settings with its own rule (colour by who was active, any candle
direction; `docs/engines/zone-reader.md`). With both on, switch `show_colors` off on one of them.

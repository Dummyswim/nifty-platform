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
(`tod_baseline`, 5 needed). k = 2.0. Bubbles: volume z bands 3/6/9/12 (marker at the high for net buying, low for
net selling, radius by band). On 2026-11-30..12-04 (5m): 6 strong buying, 12 strong selling, 9 operator of 375 bars, 10 bubbles.
The rules are inferred (ladder-notes §1, §11.2, §12.3–12.4); test them as signals only with ~60 sessions of ticks (~Mar 2027).

## Chart
`PlotSpec.kind = "color"` is a per-bar code the web applies to the candles (`barColors`, `FLOW_COLORS`) when the run is
on the chart's own timeframe; toggles `show_colors`, `show_bubbles`, `show_delta`, `show_panel`; colours are display settings (C21c) `color_strong_buy` #2962ff, `color_strong_sell` #e040fb (magenta: black was invisible on the user's dark chart; teal too close to blue), `color_operator` #ffd600, `color_exhaustion` #76ff03, `color_bubble_buy` / `color_bubble_sell` (codes unchanged); VWAP toggles
`show_vwap`, `show_mvwap`. Bars without flow keep the normal colours.
`pine.zone_reader` reuses these codes and colour settings with its own rule (colour by who was active, any candle
direction; `docs/engines/zone-reader.md`). With both on, switch `show_colors` off on one of them.

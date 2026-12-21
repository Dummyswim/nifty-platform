# Ghost Map (`research.ghost_map`), step 1a: the map

The GTI rules (GHOST_MAP_BUILD_BRIEF.md, Part B) drawn as one map on the NIFTY index chart (default 3m). **Nothing
in it has a tested edge; every [G]/[I] threshold is a PROVISIONAL setting.** Step 1a reads and draws only: no
signals and no trades. Those come in step 1b: setups, the confirmation score, no-trade reasons, GTI day rules by
default, trades and the strategy test. Design: `docs/superpowers/specs/2026-12-21-ghost-map-design.md`.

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
  distribution 4, correction 5), `score` (step 1b), `bias` (golden side) and `golden`.
- **Overlays** (`gm:` ids, every element has `meta.rule`), with display switches:
  - `show_states`: battlefield box (projected), compression box, golden line per day.
  - `show_patterns`: M / W legs, neck and tag (FAKE marked), flags, double trap, stall.
  - `show_candles` (off by default): candle labels.
  - `show_gaps`: gap labels, gap lines and dashed extensions to each touch, touch / broken / invalid marks.
- **Events:** `state` {phase, compression, day_type, proxy} on each change.
- **Panel:**
  - phase, day type, today's compression, accumulation gap, zone timeframes
  - golden line, side and magnet; structure
  - the last bar's read and class, colour source, last pattern, last gap
  - the PROVISIONAL warning; the engine error, if any.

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
- Compression uses cross-timeframe overlap only. The volume-profile version (S-06) is Phase 2.
- At 09:15 the 4H zones repeat the daily ones, so the decision is in practice daily against weekly.
- The gap line uses the gap bars' wicks; his "two top points" variant is not built.
- Distribution needs futures flow, so it never fires in backtests without ticks.

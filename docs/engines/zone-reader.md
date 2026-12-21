# Zone reader (`pine.zone_reader`) – display only, PROVISIONAL

Reads candles against the daily ladder zones, the way the vendor's material describes ("GTI candles", ladder-notes
§1, §12.3, §13; the vendor's before/after picture; podcast EP-75 of 13 Dec 2026, auto-captions). It trades nothing
and emits no events. Every threshold is a guess: the vendor's rules are not published and nothing here has a tested
edge. Code: `backend/src/nifty/engines/zone_reader/{rules,patterns,engine}.py`.

## What it draws
- **Candle colours** (plot `flow_color`, kind `color`; the codes and colour settings of `pine.flow_candles`).
- **A reading** on every coloured candle (overlay `label`, id `zr:read:<bar start>`, drawn at the candle's high in the
  candle's colour; meta: `code`, `zone`, `shape`, `first_touch`).
- **M and W patterns** (ids `zr:pat:<second top or bottom>:<M|W>:leg<n>` lines, `:neck` dashed neckline, `:tag` marker
  "M", "W", or "M at Supply Zone" when a top touched a daily zone).
- A card: the day's zones, the data source, the last bar's z-scores, today's counts, the last reading and pattern.

It draws **no zones**. It works the four daily zones out itself with the ladder's formula (`ladder/zones.py`) and its
own copies of the three daily settings (`atr_method`, `d_atr_len`, `d_slope`): keep them equal to the ladder's.
Test `test_daily_zones_are_the_ladders`.

## Data
Buy / sell volume of the NIFTY future per chart bar (`fut_roll`, default `volume`), from one of two sources
(`delta_src`):
- `ticks` (default): each trade signed against the previous bid/ask, exactly as `pine.flow_candles` (`ctx.flow`). Only
  sessions the collector recorded have ticks.
- `bars`: built from 1m bars, as a TradingView script has to: a minute's futures volume goes to the side its **index**
  1m bar closed on (a flat minute is split). Engines see the future's 1m volume but not its 1m open/close, so the index
  minute stands in for the future's. On a 1m chart this is the bar's whole volume on one side.

A bar with a missing minute gets no colour, and neither does a bar without a range (a minute the index feed froze:
nothing to read, though its flow still enters the z-scores). z-scores: rolling over the last `z_len` (50) bars that have flow, shown after
`z_min` (20). "Strong" and "unusual" both mean z >= `k` (2.0).

## Candle colour (who was active, whichever way the candle closed)
| Colour | Code | Vendor says | Rule |
|---|---|---|---|
| Blue | 1 | above-average buying pressure and higher volume | delta z >= k and volume z > 0 |
| Magenta (their black) | 2 | elevated selling pressure, potential weakness | delta z <= -k and volume z > 0 |
| Yellow | 3 | unusual activity before volatility; no direction | volume z >= k and neither of the above |
| Parrot green | 4 | (not in the current vendor material) | only at Supply, see below |

This differs from `pine.flow_candles`, which needs the candle to close with the flow. The vendor's before/after
picture colours a falling candle blue ("Major Buyer", at Demand) and a rising one black ("Major Seller", under Supply),
which that rule cannot produce. The picture is a marketing illustration, not indicator output.

## A doji, hammer or shooting star at a daily zone
Hammer: lower wick >= `wick_frac` (0.5) of the range and close >= `close_frac` (0.6) of the range above the low.
Shooting star: the mirror. Doji: body <= `doji_body` (0.1) of the range. "At a zone" = the bar overlaps Demand or
Demand Target (Supply or Supply Target); a bar overlapping both sides is at neither. These rows win over the table
above; they are this platform's addition (the vendor names doji and hammer but gives no colour rule for them).

| At | Shape | Inside the candle | Colour | Reading on the chart |
|---|---|---|---|---|
| Demand | hammer, doji | blue by the rule above | blue | hammer: Demand defended |
| Demand | hammer, doji | net selling, with volume z >= k or magenta by the rule above | yellow | hammer: selling absorbed (then wait for a blue candle) |
| Supply | shooting star, doji | magenta by the rule above | magenta | shooting star: Supply defended |
| Supply | shooting star, doji | net buying, with volume z >= k or blue by the rule above | parrot green | shooting star: buying exhausted |

## Readings on the other coloured candles (the vendor's stated rule for the colour)
| Reading | When | Source |
|---|---|---|
| break of high / break of low | blue / magenta | Scribd guide: trade the break of the candle's high or low with a small stop |
| skip: first touch of Supply | blue at Supply or Supply Target on that zone's first visit today | Scribd guide: don't buy a blue candle there on the first attempt |
| skip: first touch of Demand | magenta at Demand or Demand Target, first visit | the mirror |
| wait for the next colour | yellow | podcast: yellow gives no direction, the next coloured candle does |

A visit = a run of bars overlapping the zone. The vendor also reads these on a 3m chart, stops on a 3m close beyond
the zone, and says a zone works once; none of that is drawn.

## M and W (`patterns.py`, price only: needs no futures data)
A swing high (low) beats `swing_len` (3) bars on each side, so it is known that many bars late. **M** = two swing highs
no more than `pat_tol_atr` (0.5) ATR and `pat_max_bars` (40) bars apart, with a swing low at least `pat_depth_atr`
(1.0) ATR under the lower of them in between. It is drawn when a bar **closes below that low** (the neckline). A close
above the tops, or `pat_max_bars` bars after the second top, drops it. **W** is the mirror. The second top of a drawn M
never opens the next one, so a triple top is one M. ATR = session-adjusted
ATR(`pat_atr_len` 14) of the chart bars. Swings restart every session. The drawing appears at the break, never earlier
(overlay `avail_at_utc` = that bar's end), so replay shows it when it was knowable.

## GTI rules (version 2, `nifty.engines.gti`)
The narrator's rules (`GTI_RULES_CATALOG.md` ids; formulas `GHOST_MAP_BUILD_BRIEF.md` Part B), each behind a setting.
Every number is a guess unless tagged [S] (his) in the setting's title; nothing has a tested edge. Settings
`mw_mode="equal"`, `gti_candles=false`, `gti_patterns=false` (and `stall_marks`, `proxy_colors` off, their defaults)
give version 1's output exactly (test `test_legacy_settings_reproduce_v1`, golden `legacy_v1.json`).

| Rule | Setting (default) | What it does |
|---|---|---|
| T-03 M | `mw_mode` (`gti`) | swings low0, top1, neck, top2 on 1-bar pivots (`gti_swing_len`) within `m_max_bars` (8); second swing >= `m_ratio` (1.5) x the first; counts on the first close below the neck. Tops within `equal_atr` (0.2) ATR: drawn grey "M FAKE" |
| T-05 W | `mw_mode` | three attempts (`w_attempts`, [S]) at one low (within `w_touch_atr` 0.15 ATR, no close below it), then, from the second attempt on, a close above the highest high between the attempts; two attempts = grey "W FAKE"; `w_max_bars` (12) |
| T-06 | `mw_mode` | W tagged "(whale)" when its low is under the nearest daily Demand zone, "(shark)" when attempt 1 swept the lowest low of the `shark_lookback` (20) bars before |
| C-01, C-03 | `gti_candles` (on) | hammer / shooting star also need range >= `pin_size` (1.5) x the median range of the last 5 bars, the long wick <= `pin_wick_max` (0.85) and the other wick <= `opp_wick_max` (0.15) of the range. An inverted hammer is a shooting-star shape, which is never read as bullish (C-03 holds without a label) |
| C-04 belan | `gti_candles` | wicks within `belan_diff` (0.2) of each other, both >= `belan_min_wick` (0.25), body 0.1-`belan_bf_max` (0.5): no zone reading (`meta.shape = "belan"`) |
| C-05 | `gti_candles` | doji with range >= `strong_atr` (1) ATR and volume z >= `strong_zv` (1) = "strong doji"; range <= `master_atr` (0.5) ATR after `master_run` (3) bars one way = "master doji"; both read at a zone as a doji |
| T-01 3-flag | `gti_patterns` (on) | three bars with the same structure read and body >= `flag_bf` (0.5); the first bar within `flag_wait` (5) reading the other way: marker + dashed line at the first bar's open |
| T-02 4-flag | `gti_patterns` | four bars of one colour, each with a body >= `flag_bf` (0.5) of its range, ranges varying <= `flag_cv` (0.25): marker toward the first bar's open |
| T-09 double trap | `gti_patterns` | a sweep (wick through, close back, `eps_atr` 0.05 ATR) of an outer daily zone edge (Demand bottoms, Supply tops) or the previous day's low / high (plus the last swing when `trap_pivots`, off), then one on the other side within `trap_bars` (20): marker against the side trapped second |
| T-08 stall | `stall_marks` (off: inside bars are frequent on 3m) | diamond, equal opposite bodies (`equal_body` 0.1), inside bar |
| A3 proxy colour | `proxy_colors` (off) | without futures flow: blue / magenta for a body >= 0.6 of a range >= `proxy_size` (1.5) x the median of the last 20 ranges, yellow for a body <= `proxy_yellow_bf` (0.3) of a range >= `proxy_yellow` (2) x; labels carry `meta.proxy` and the delta plots stay empty |

Overlays: M / W keep the ids `zr:pat:<second top>:<M|W>:leg<n>|neck|tag` (meta adds `rule`, `fake`, `whale`,
`shark`); flags and traps are `zr:pat:gti:<kind>:<bar>` markers (+ `:target` dashed line); stall marks
`zr:pat:stall:<bar>`. All start `zr:pat:`, so "Show M and W patterns" hides them (no new web switch). The card adds
a GTI row and the last GTI mark when any GTI setting is on. Every detector restarts each session.
Not done: the morning star counted as a 4-flag (T-02), the inverted-hammer label.

## Switches (`ui`, not in the config hash)
`show_colors`, `show_labels`, `show_patterns`, `show_panel`, `color_strong_buy` #2962ff, `color_strong_sell` #e040fb,
`color_operator` #ffd600, `color_exhaustion` #76ff03.

## With the other indicators
- `pine.ladder_zones` draws the zones this engine reads against. Switch it on.
- `pine.flow_candles` and `research.scalp_map` also colour candles. With two of them on, the later engine id wins bar
  by bar, so switch `show_colors` off on all but one (the scalp map got this switch with this change).
  The flow candles' bubbles and delta histogram are unaffected.
- Colours apply only when the run is on the chart's own timeframe (true for every `pine.*` engine on 1m–1h).

## What it gave on 1–4 Dec 2026 (export `data/exports/nifty_2026-12-01_04/`, 3m, 496 bars with flow)
- `ticks`: 10 blue, 15 magenta, 9 yellow, 0 green (`pine.flow_candles`' rule on the same bars: 8 / 11 / 8). 2 of the
  blue are falling candles and 4 of the magenta rising ones. Readings: 10 break of high, 12 break of low,
  3 skip: first touch of Demand, 7 wait for the next colour, 2 hammer: selling absorbed.
- `bars`: 9 blue, 13 magenta, 14 yellow. **The two sources disagree**: 26 candles are coloured by both, 17 of them the
  same colour; of the 11 that are blue or magenta in both, 2 are on opposite sides.
- M / W: 5 in the four days on 3m (28 on 1m, 5 on 5m). No candle touched a Supply zone with a shape, so no parrot green.
- Readings are plain text at the candle's high: they overlap where coloured candles cluster (the first minutes of
  4 Dec). `show_labels` hides them; the card keeps the last one.

Four sessions describe the rule; they test nothing.

## Limits
- Not the vendor's rules: a reconstruction from their words and one picture. Fitting it needs a dated log of the
  vendor's coloured candles from sessions this platform recorded.
- No "Money Flow" line (the vendor's entry rule is a coloured candle plus that line; it is option selling across
  strikes, podcast). `context/flows.py` computes writer flows for the context box, but engines cannot read it.
- No gamma. Flags, double trap and stall marks are GTI version 2 (above), display only.
- First error switches the engine off and shows on the card (the live collector runs engines inside the transaction
  that stores each 1m bar).
- Live: needs 60 sessions of warm-up for the daily ATR, as the ladder (`warmup_sessions`).

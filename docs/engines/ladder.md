# Ladder engine (`pine.ladder_zones`, C16)

Rebuild of the vendor "GTI" zone ladder and pivot lines (user renamed it "ladder"). Evidence:
`ladder-evidence.md` (scorecard), `ladder-notes.md` (§3, §11–13). The Pine draft in
`reference/pine/ladder_replica_draft.pine` is a visual cross-check only.

## What it draws
- **Daily ladder** (always), optional **4H** (`ladder_4h`) and **weekly** (`ladder_weekly`): four
  boxes per zone bar, fixed at its first bar (overlay `kind=zone`, id `ladder:<tf>:<start>:<zone>`,
  text `D Supply Zone` …, `meta.tf`, targets dashed).
- Step lines `daily_pivot` (**Daily POC**, blue: previous session (H+L+C)/3), `weekly_open` (**Weekly POC**,
  gold: this week's open; see below) and `weekly_pivot` (previous week (H+L+C)/3, grey). A run that enters a week
  midway draws no `weekly_open` that week and no `weekly_pivot` the week after (engine version 2).
- Events: `ladder` (tf, anchor_pts, atr_pts, sigma_pts, zones), `zone_touch` (tf, zone, side,
  first_touch, bot, top: emitted when a bar starts overlapping a zone), `zone_close_beyond` (once per
  zone: a close beyond the far edge). Panel: anchors, ATR/σ, zones, Daily POC, Weekly POC, previous week pivot.

## Formula (pure, `zones.py`)
```
sigma = slope × ATR(n) of COMPLETED zone bars      D: n 20, slope 0.69 · W: 5, 0.68
Supply/Demand        = open ± sigma/(2√2), width sigma/(4·1.618)
Supply/Demand Target = open ± sigma,       width sigma/4
```

## Settled by data (Kite 1m, 133 sessions 2026-05-25 … 12-04)
| Question | Answer | Evidence |
|---|---|---|
| ATR RMA vs SMA | **RMA (Wilder)**, current day excluded | worst edge error RMA 6.3 pts vs SMA 40 pts over 9 dated days (test `test_atr_method_rma_fits_measurements`) |
| Anchor | first 1m bar's open | centre = open within 0.5–3.7 pts every dated day |
| 6 Nov "outlier" | not an outlier | the brief's 24518.2 open was wrong; Kite's stored open is 24538.20, centre 24537.6 |
| 4H σ | **daily** ATR (default `h4_daily_atr=true`) | 15 Oct 13:15: measured u≈74; daily-ATR u 73.1, 4H-ATR(20) u 54.5. One data point only |
| Weekly gold line | this week's **open** (gold since 2026-12-13); last week's pivot kept as a grey line | old screenshot steps 23,060 → 22,535 at Mon 5 Oct; week opens 23,064.9 / 22,532.4; prior-week pivots 23,216.8 / 22,573.2. Two weeks from one screenshot: thin. The open script's notes say "weekly pivot" and the vendor calls it the "average price of buyers and sellers", so a volume-based level is not ruled out (both readings lie inside the previous week's range). Over 27 weeks the open and the pivot differ by a median of 93 pts |
| Live warm-up | engine attr `warmup_sessions = 60` | RMA(20) seeded 60 sessions back is within ~3 pts of full history (21 sessions: up to 40 pts off) |

## Strategy test (vendor rules; `nifty strategy-test --ladder`)
3m, entry next open, stop = 3m close beyond the far edge (exit next open), target 1.7R or next
level, one trade per zone per ladder, one position at a time, flat at the close, 3 pts cost, random
twin with the same risk/target distances. Report: `docs/research/ladder-strategy-test.md`.

Judged by the user's rules (2026-12-05, `analytics.strategy_test.scorecard`, `LADDER_RULES`):
- **Gate:** zones within ±4 pts on the 8 dated days (`engines/ladder/parity.py`), else the backtest
  does not count. Result: 7/8; **3 Nov fails** (the whole ladder is shifted ~4 pts; its widths match).
- **PASS** needs all of: ≥ 60 sessions, ≥ ~100 trades, avg R after cost ≥ +1.5R, share of random
  strategies as good < 0.05, net > 0 in tuning (first 75 % of sessions) and held-out (last 25 %),
  profit factor > 1.3, total minus best month > 0. **FAIL** = avg net ≤ 0 or ≥ half the random
  strategies as good. Otherwise **EDGE NOT ESTABLISHED**.
- Also reported: win %, break-even win % (avg loss / (avg win + avg loss), after cost), max
  drawdown, longest losing streak.

Result (133 sessions): every variant **EDGE NOT ESTABLISHED** (and does not count while the gate
fails). Best: daily 1.7R, +2.8 pts/trade, PF 1.13, 52 % wins vs 49 % break-even, ≈ 0R per trade
(stops average −1.5R because the exit is the next open after the close-beyond).

## Zones as a filter on NVS / Balu (`nifty strategy-test --zone-filter`)
The strategy test's own NVS / Balu trades (3m, 5m, 15m), with sessions limited to those that have a daily
ladder, filtered by `at_zone` (a same-side zone touched on the signal bar or the 2 before it) or
`not_into_zone` (drop a long closing inside a Supply zone or within one Supply Zone width below it;
mirrored for shorts). A filter shows **LIFT** only if the kept trades beat the unfiltered ones, beat 95 % of
random same-size subsets, improve the held-out quarter too, and number at least 30.
Report: `docs/research/ladder-zone-filter.md`. Result: **42 tests, no LIFT** (about 2 were
expected by chance). The few large lifts all rest on 7–19 trades.

## Decision (user, 2026-12-05)
Zones were kept only if they worked as signals, as a filter, or combined with the volume-delta candles. The first
two failed. The candles cannot be tested yet: only 5 sessions of NIFTY futures 1m volume are
stored, and Kite has no intraday history for expired contracts. They need about 60 recorded
sessions (around early March 2027). Until then the ladder is display only.

## C16b: scalper candle stop (`strategy-test --ladder --stop candle`)
Same first touches, but with a stop beyond the trigger candle ± buffer, a 1.7R or "min(+80, next edge)" target, on 1m and 3m,
using the touch or reject trigger, inner or all zones, and buffers of 2 / 1 / 0.5 ATR (48 rows). **No row passes. 46 FAIL (negative
after cost) and 2 are positive only on 8–9 trades.** The candle stop now loses exactly 1R gross (2 gap fills in the
grid), yet losers still net about −1.5R. Risk is about 5–7 pts, so the 3-pt cost alone costs about 0.5R a trade. Win rates of
29–33 % sit below the 43–49 % break-even. The reject trigger fires only 6–9 times in 133 sessions.
**GTI (ladder) goes back to display-only** (the brief said this was the last test before the candle data).

## GTI switches (version 3, `nifty.engines.gti.zones`)

Every switch is off by default. With all of them off, the output equals version 2: pinned by
`test_ladder.py::test_defaults_reproduce_v2`, which ignores only the identity fields. Fidelity tags: [S] stated by
GTI, [I] our reading, [G] our guess. All values are PROVISIONAL.

| Rule | Setting (default) | Behaviour |
|---|---|---|
| S-01 battlefield | `show_battlefield` off | A neutral box from the Demand zone's top to the Supply zone's bottom, per drawn ladder (id `ladder:<tf>:<start>:battlefield`). |
| S-03 / S-05 / S-04 state | `show_state` off; `acc_atr` 1.0, `level_r` 0.25, `zone_r` 1.0, `area_span` 2.0, `area_count` 3 | Measured across the drawn ladders only, so it needs the 4H or weekly ladder switched on. It shows as a hidden plot `gti_state` (1 / 2 / 3 = compression of type level / zone / area, −1 = accumulation, 0 = neither, empty with one timeframe) and a panel row naming the overlapping pair. Compression is a buy zone of one timeframe overlapping a sell zone of another; accumulation is the smallest cross-timeframe gap of at least `acc_atr` daily ATRs. Within one timeframe the gap is always about 0.38 ATR, so accumulation is cross-timeframe only. |
| B-01 golden line source | `golden_src` week_open / fut_vwap_week / vp_poc_week; `vp_bin_pts` 5 | The gold line (`weekly_open` plot) shows the chosen candidate. VWAP and POC weigh the index's hlc3 by futures 1m volume (a proxy), are empty for a week the run entered midway, and are empty when there is no futures volume. |
| F29 zone to zone (strategy test) | variant "ladder D, target zone to zone (GTI F29)" | Same entries and close-beyond-the-far-edge stop; the target is the near edge of the next zone (demand → supply bottom, demand target → demand bottom, mirror for supply). |

Zone-to-zone result (2026-12-21, `nifty strategy-test --ladder`, 3m, 3-pt cost): 1146 trades, 35 % wins (break-even 39 %),
−4.67 points a trade, FAIL; 1.7R −4.87, next level −4.16. The zone accuracy gate still fails (6 of 8 dated days), so
by the rule none of these rows count.

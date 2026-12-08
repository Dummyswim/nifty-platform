# Balu v3 (phase 1) vs Balu v2.2

NIFTY 50, 5m candles, 739 trading days (2023-12-04 to 2026-12-04), cost 3 points per round trip, one trade at a time, entry at the next candle's open.

| setup | trades | days with a trade | win % | avg R per trade | avg points | total points | profit factor | random entries avg points | share of random as good | pass rule v2 |
|---|---|---|---|---|---|---|---|---|---|---|
| v3: sweep + reclaim at a zone, target next fresh level | 129 | 119 | 28 | -0.09 | -2.10 | -271 | +0.91 | -3.82 | +0.33 | fail (avg R >= +0.20 after cost; profit factor > 1.3; better than random (p < 0.05); net > 0 in dev; >= 60 sessions, >= 100 trades, >= 30 held-out trades) |
| v3, target any level on the chart | 101 | 94 | 29 | -0.10 | -2.65 | -267 | +0.88 | -3.47 | +0.41 | fail (avg R >= +0.20 after cost; profit factor > 1.3; better than random (p < 0.05); net > 0 in dev; >= 60 sessions, >= 100 trades, >= 30 held-out trades) |
| v3, projected zones allowed too | 130 | 120 | 28 | -0.08 | -0.67 | -87 | +0.97 | -4.33 | +0.21 | fail (avg R >= +0.20 after cost; profit factor > 1.3; better than random (p < 0.05); net > 0 in dev; >= 60 sessions, >= 100 trades, >= 30 held-out trades) |
| v2.2 zone held | 702 | 473 | 36 | -0.25 | -3.16 | -2219 | +0.75 | -3.01 | +0.58 | fail (avg R >= +0.20 after cost; profit factor > 1.3; better than random (p < 0.05); net > 0 in dev; net > 0 in held-out) |
| v2.2 confirmed zone sweep | 505 | 390 | 38 | -0.20 | -2.91 | -1470 | +0.76 | -3.14 | +0.40 | fail (avg R >= +0.20 after cost; profit factor > 1.3; better than random (p < 0.05); net > 0 in dev; net > 0 in held-out) |
| v2.2 buy/sell pressure (today's badge) | 5 | 5 | 20 | -0.65 | -14.56 | -73 | +0.10 | -1.45 | +0.83 | fail (avg R >= +0.20 after cost; profit factor > 1.3; better than random (p < 0.05); net > 0 in dev; net > 0 in held-out; >= 60 sessions, >= 100 trades, >= 30 held-out trades) |

## Why v3 setups were skipped (NO TRADE reasons)

- 312 x The next candle did not confirm the turn.
- 122 x <level> was swept away from any Balu demand (buy) zone.
- 117 x <level> was swept away from any Balu supply (sell) zone.
- 47 x Target too close
- 39 x No untouched level left to aim for in that direction.
- 5 x The day ended before the next candle could confirm.
- 2 x The candle swept levels on both sides: no clear direction.

## Exits and skips

- v3: sweep + reclaim at a zone, target next fresh level: exits {'TARGET': 20, 'STOP': 89, 'EOD': 20}, skipped {'in_trade': 1}
- v3, target any level on the chart: exits {'TARGET': 20, 'STOP': 69, 'EOD': 12}, skipped none
- v3, projected zones allowed too: exits {'TARGET': 20, 'STOP': 89, 'EOD': 21}, skipped {'in_trade': 1}
- v2.2 zone held: exits {'TARGET': 237, 'STOP': 441, 'EOD': 24}, skipped {'r_above_1atr': 1111, 'in_trade': 49, 'no_next_bar': 26, 'r_below_3pts': 3}
- v2.2 confirmed zone sweep: exits {'TARGET': 183, 'STOP': 309, 'EOD': 13}, skipped {'r_above_1atr': 428, 'in_trade': 5, 'no_next_bar': 8}
- v2.2 buy/sell pressure (today's badge): exits {'TARGET': 0, 'STOP': 3, 'EOD': 2}, skipped {'r_above_1atr': 13}

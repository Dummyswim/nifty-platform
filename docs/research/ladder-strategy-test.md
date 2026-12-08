# Strategy test: NIFTY 50 (3m)

Data: 739 sessions with stored 1m bars, 2023-12-04 to 2026-12-04. NVS settings changed: none. Index points, one unit, round-trip cost 3 points per trade (an assumption for option spread + charges, not measured). Entry at the next bar's open after a closed-bar signal; no position is held overnight.

How to read it: **Avg net** is the average result per trade after cost. **Random** is the average of 300 random strategies trading the same days with the same exits; **Random as good** is the share of them that did at least as well (below 0.05 = unlikely to be luck). **Eval** is the untouched last quarter of the sessions with its 95 % range. A verdict needs every condition: positive evaluation range, validation agrees, no single day carries it, >= 60 sessions, >= 30 evaluation trades, and beating random entries.

Ladder: 719 sessions have a daily ladder (the first ~20 sessions warm up the ATR). Benchmark: +1.5R per trade after the 3-point cost. **Avg R** is net points divided by the initial risk (entry to the zone's far edge).

**6 strategy/timeframe combinations were tested**: with that many, about one can pass by chance, so a single CANDIDATE is a reason to keep watching, not to trade.

## Zone accuracy gate (within +-4 pts on 8 dated days): **FAILED** (6/8 days)

| Day | Open | ATR(20) | Worst edge error | Within tolerance |
|---|---|---|---|---|
| 2026-09-22 | 23454.05 | 190.0 | 1.1 | yes |
| 2026-09-24 | 23221.80 | 188.1 | 1.0 | yes |
| 2026-09-29 | 22732.45 | 205.0 | 1.4 | yes |
| 2026-09-30 | 22665.00 | 205.3 | 1.3 | yes |
| 2026-10-01 | 22543.70 | 205.7 | 3.6 | yes |
| 2026-10-23 | 22742.20 | 268.4 | 4.0 | **no** |
| 2026-10-28 | 22678.00 | 275.9 | 1.6 | yes |
| 2026-11-03 | 23582.25 | 280.0 | 6.1 | **no** |
| 2026-11-06 | 24538.20 | 300.3 | 5.7 | not gated |

By the rule, **the backtest below does not count** while this gate fails.

## Strategies (3m, 3 pts cost per trade)

| Strategy | Trades | Win % | Break-even win % | Avg net | Avg R | Profit factor | Random avg | Random as good | Tuning net | Held-out net | Max drawdown | Longest losing streak | Verdict |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| ladder D, target 1.7R | 1225 | 44 | 49 | -4.88 | -0.21 | 0.81 | -3.11 | 0.90 | -6853 | +874 | 7749 | 11 | **FAIL**: not profitable after cost (does not count: zone accuracy gate failed) |
| ladder D, target next level | 1274 | 44 | 49 | -4.28 | +0.47 | 0.81 | -3.00 | 0.84 | -5857 | +400 | 6137 | 9 | **FAIL**: not profitable after cost (does not count: zone accuracy gate failed) |
| ladder D + 4H, target 1.7R | 1686 | 45 | 50 | -4.59 | -0.19 | 0.81 | -3.15 | 0.89 | -8085 | +343 | 8973 | 11 | **FAIL**: not profitable after cost (does not count: zone accuracy gate failed) |
| ladder D, entries from 09:20, 1.7R | 904 | 43 | 48 | -4.81 | -0.18 | 0.81 | -3.16 | 0.87 | -4898 | +552 | 5295 | 12 | **FAIL**: not profitable after cost (does not count: zone accuracy gate failed) |
| ladder D Supply/Demand only, 1.7R | 862 | 46 | 50 | -3.74 | -0.20 | 0.85 | -3.28 | 0.65 | -3208 | -16 | 4267 | 10 | **FAIL**: not profitable after cost (does not count: zone accuracy gate failed) |
| ladder D Targets only, 1.7R | 382 | 40 | 47 | -7.69 | -0.25 | 0.75 | -2.41 | 0.95 | -3786 | +850 | 3871 | 10 | **FAIL**: not profitable after cost (does not count: zone accuracy gate failed) |

Rules per strategy (yes / no, value):

- **ladder D, target 1.7R**: at least 60 sessions: yes (739); about 100 or more trades: yes (1225); average R after cost >= +1.5R: no (-0.21R); clearly better than random (share as good < 0.05): no (0.90); profitable in the tuning period: no (-6853 pts); profitable in the held-out period: yes (+874 pts); profit factor > 1.3: no (0.81); no single month makes all the profit: no (total -5980, best month +417)
- **ladder D, target next level**: at least 60 sessions: yes (739); about 100 or more trades: yes (1274); average R after cost >= +1.5R: no (+0.47R); clearly better than random (share as good < 0.05): no (0.84); profitable in the tuning period: no (-5857 pts); profitable in the held-out period: yes (+400 pts); profit factor > 1.3: no (0.81); no single month makes all the profit: no (total -5456, best month +493)
- **ladder D + 4H, target 1.7R**: at least 60 sessions: yes (739); about 100 or more trades: yes (1686); average R after cost >= +1.5R: no (-0.19R); clearly better than random (share as good < 0.05): no (0.89); profitable in the tuning period: no (-8085 pts); profitable in the held-out period: yes (+343 pts); profit factor > 1.3: no (0.81); no single month makes all the profit: no (total -7742, best month +441)
- **ladder D, entries from 09:20, 1.7R**: at least 60 sessions: yes (739); about 100 or more trades: yes (904); average R after cost >= +1.5R: no (-0.18R); clearly better than random (share as good < 0.05): no (0.87); profitable in the tuning period: no (-4898 pts); profitable in the held-out period: yes (+552 pts); profit factor > 1.3: no (0.81); no single month makes all the profit: no (total -4346, best month +297)
- **ladder D Supply/Demand only, 1.7R**: at least 60 sessions: yes (739); about 100 or more trades: yes (862); average R after cost >= +1.5R: no (-0.20R); clearly better than random (share as good < 0.05): no (0.65); profitable in the tuning period: no (-3208 pts); profitable in the held-out period: no (-16 pts); profit factor > 1.3: no (0.85); no single month makes all the profit: no (total -3224, best month +455)
- **ladder D Targets only, 1.7R**: at least 60 sessions: yes (739); about 100 or more trades: yes (382); average R after cost >= +1.5R: no (-0.25R); clearly better than random (share as good < 0.05): no (0.95); profitable in the tuning period: no (-3786 pts); profitable in the held-out period: yes (+850 pts); profit factor > 1.3: no (0.75); no single month makes all the profit: no (total -2937, best month +278)


# C16b: ladder first touches with a scalper candle stop

Data: 739 sessions, 2023-12-04 to 2026-12-04; 3 pts cost per trade. Daily ladder, first touch of each zone per day, entry at the next bar's open, stop = trigger bar's low - buffer (long) / high + buffer (short), resting stop and target from the entry bar (a bar hitting both = stop; a gap through the stop fills at the open), flat at the close. Skipped: R < 3 pts or R > 1 x ATR(14) of the chart timeframe. R2 target = min(entry + 80 pts, next ladder edge).

Pass rules (all): >= 60 sessions, >= ~100 trades, avg R >= +1.5R after cost, better than random entries (share < 0.05), profitable in tuning AND held-out, profit factor > 1.3, no single month makes all the profit. Note: with a 1.7R target no trade can earn more than ~+1.7R, so a +1.5R AVERAGE needs ~95 % winners.

**16 main rows + 32 buffer-sensitivity rows**: chance alone would pass about 2.4 of them. A pass counts only if its neighbours (same version on the other timeframe, or with the other buffers) are positive too.

**Verdict:** no version passes. **GTI (ladder) goes back to display-only.**

## 1m

| Version | Trades | Skipped | Win % | BE win % | Avg net | Avg R | Avg loser R | Avg winner R | PF | Max DD | Losing streak | Gap stops (avg overshoot) | Beat random (p) | Tuning / held-out avg net | Verdict |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| touch / r1 / inner / buf 2 pts | 591 | in_trade 2, no_next_bar 3, r_above_1atr 279, r_below_3pts 154 | 36 | 48 | -2.63 | -0.54 | -1.53 | +1.21 | 0.60 | 1656 | 12 | 0 (n/a) | no (0.24) | -2.46 / -3.15 | **FAIL**: not profitable after cost |
| touch / r1 / inner / buf 1 pts *(sensitivity)* | 509 | in_trade 2, no_next_bar 3, r_above_1atr 254, r_below_3pts 261 | 36 | 48 | -2.64 | -0.54 | -1.52 | +1.20 | 0.60 | 1404 | 10 | 0 (n/a) | no (0.26) | -2.49 / -3.11 | **FAIL**: not profitable after cost |
| touch / r1 / inner / buf 0.5 ATR *(sensitivity)* | 578 | in_trade 1, no_next_bar 3, r_above_1atr 440, r_below_3pts 7 | 36 | 49 | -3.74 | -0.40 | -1.36 | +1.33 | 0.57 | 2259 | 14 | 2 (1.8) | no (0.99) | -3.07 / -5.67 | **FAIL**: not profitable after cost |
| touch / r1 / all / buf 2 pts | 836 | in_trade 12, no_next_bar 7, r_above_1atr 348, r_below_3pts 221 | 36 | 49 | -2.58 | -0.55 | -1.54 | +1.19 | 0.59 | 2241 | 14 | 1 (1.0) | no (0.17) | -2.50 / -2.86 | **FAIL**: not profitable after cost |
| touch / r1 / all / buf 1 pts *(sensitivity)* | 706 | in_trade 10, no_next_bar 7, r_above_1atr 307, r_below_3pts 394 | 35 | 48 | -2.71 | -0.58 | -1.54 | +1.20 | 0.58 | 1955 | 13 | 1 (0.7) | no (0.30) | -2.73 / -2.66 | **FAIL**: not profitable after cost |
| touch / r1 / all / buf 0.5 ATR *(sensitivity)* | 829 | in_trade 10, no_next_bar 7, r_above_1atr 568, r_below_3pts 10 | 37 | 50 | -3.51 | -0.38 | -1.36 | +1.32 | 0.58 | 2979 | 12 | 3 (1.2) | no (0.95) | -2.93 / -5.23 | **FAIL**: not profitable after cost |
| touch / r2 / inner / buf 2 pts | 591 | in_trade 2, no_next_bar 3, r_above_1atr 279, r_below_3pts 154 | 16 | 20 | -1.76 | -0.35 | -1.53 | +5.80 | 0.79 | 1523 | 37 | 0 (n/a) | no (0.16) | -1.18 / -3.56 | **FAIL**: not profitable after cost |
| touch / r2 / inner / buf 1 pts *(sensitivity)* | 509 | in_trade 2, no_next_bar 3, r_above_1atr 254, r_below_3pts 261 | 16 | 20 | -1.98 | -0.38 | -1.53 | +5.54 | 0.77 | 1477 | 30 | 0 (n/a) | no (0.32) | -1.34 / -3.96 | **FAIL**: not profitable after cost |
| touch / r2 / inner / buf 0.5 ATR *(sensitivity)* | 578 | in_trade 1, no_next_bar 3, r_above_1atr 440, r_below_3pts 7 | 17 | 22 | -3.35 | -0.36 | -1.36 | +4.69 | 0.69 | 2138 | 35 | 2 (1.8) | no (0.89) | -2.85 / -4.82 | **FAIL**: not profitable after cost |
| touch / r2 / all / buf 2 pts | 836 | in_trade 12, no_next_bar 7, r_above_1atr 348, r_below_3pts 221 | 15 | 18 | -1.41 | -0.35 | -1.55 | +6.38 | 0.83 | 1644 | 37 | 1 (1.0) | no (0.13) | -0.92 / -2.92 | **FAIL**: not profitable after cost |
| touch / r2 / all / buf 1 pts *(sensitivity)* | 706 | in_trade 10, no_next_bar 7, r_above_1atr 307, r_below_3pts 394 | 16 | 18 | -1.45 | -0.34 | -1.54 | +6.13 | 0.82 | 1475 | 42 | 2 (0.7) | no (0.19) | -1.06 / -2.63 | **FAIL**: not profitable after cost |
| touch / r2 / all / buf 0.5 ATR *(sensitivity)* | 829 | in_trade 10, no_next_bar 7, r_above_1atr 568, r_below_3pts 10 | 15 | 20 | -3.21 | -0.37 | -1.37 | +5.22 | 0.70 | 2731 | 24 | 4 (1.1) | no (0.90) | -2.74 / -4.61 | **FAIL**: not profitable after cost |
| reject / r1 / inner / buf 2 pts | 38 | not_rejected 935, r_above_1atr 56 | 18 | 49 | -9.08 | -0.82 | -1.32 | +1.38 | 0.23 | 364 | 17 | 0 (n/a) | no (1.00) | -8.15 / -10.88 | **FAIL**: not profitable after cost |
| reject / r1 / inner / buf 1 pts *(sensitivity)* | 40 | not_rejected 935, r_above_1atr 53, r_below_3pts 1 | 18 | 50 | -8.94 | -0.87 | -1.34 | +1.34 | 0.21 | 358 | 17 | 0 (n/a) | no (1.00) | -8.29 / -10.30 | **FAIL**: not profitable after cost |
| reject / r1 / inner / buf 0.5 ATR *(sensitivity)* | 7 | not_rejected 935, r_above_1atr 87 | 14 | 43 | -9.86 | -0.89 | -1.29 | +1.48 | 0.22 | 71 | 5 | 0 (n/a) | no (1.00) | -14.27 / +1.19 | **FAIL**: not profitable after cost |
| reject / r1 / all / buf 2 pts | 54 | not_rejected 1283, r_above_1atr 87 | 28 | 49 | -6.28 | -0.57 | -1.33 | +1.38 | 0.39 | 375 | 13 | 0 (n/a) | no (1.00) | -7.04 / -4.64 | **FAIL**: not profitable after cost |
| reject / r1 / all / buf 1 pts *(sensitivity)* | 59 | not_rejected 1283, r_above_1atr 81, r_below_3pts 1 | 27 | 51 | -6.31 | -0.62 | -1.35 | +1.34 | 0.36 | 400 | 13 | 0 (n/a) | no (1.00) | -6.74 / -5.33 | **FAIL**: not profitable after cost |
| reject / r1 / all / buf 0.5 ATR *(sensitivity)* | 10 | not_rejected 1283, r_above_1atr 131 | 20 | 47 | -8.29 | -0.74 | -1.29 | +1.43 | 0.29 | 99 | 7 | 0 (n/a) | no (0.97) | -14.11 / +5.27 | **FAIL**: not profitable after cost |
| reject / r2 / inner / buf 2 pts | 38 | not_rejected 935, r_above_1atr 56 | 13 | 31 | -7.69 | -0.77 | -1.33 | +2.94 | 0.34 | 330 | 21 | 0 (n/a) | no (0.98) | -5.75 / -11.43 | **FAIL**: not profitable after cost |
| reject / r2 / inner / buf 1 pts *(sensitivity)* | 40 | not_rejected 935, r_above_1atr 53, r_below_3pts 1 | 15 | 29 | -6.11 | -0.57 | -1.34 | +3.81 | 0.44 | 299 | 21 | 0 (n/a) | no (0.93) | -4.00 / -10.50 | **FAIL**: not profitable after cost |
| reject / r2 / inner / buf 0.5 ATR *(sensitivity)* | 7 | not_rejected 935, r_above_1atr 87 | 0 | n/a | -15.05 | -1.28 | -1.28 | n/a | 0.00 | 105 | 7 | 0 (n/a) | no (1.00) | -14.27 / -17.01 | **FAIL**: not profitable after cost |
| reject / r2 / all / buf 2 pts | 54 | not_rejected 1283, r_above_1atr 87 | 17 | 28 | -5.56 | -0.55 | -1.33 | +3.35 | 0.51 | 324 | 17 | 0 (n/a) | no (0.93) | -5.79 / -5.07 | **FAIL**: not profitable after cost |
| reject / r2 / all / buf 1 pts *(sensitivity)* | 59 | not_rejected 1283, r_above_1atr 81, r_below_3pts 1 | 19 | 26 | -3.65 | -0.32 | -1.35 | +4.17 | 0.65 | 316 | 18 | 0 (n/a) | no (0.74) | -3.06 / -5.00 | **FAIL**: not profitable after cost |
| reject / r2 / all / buf 0.5 ATR *(sensitivity)* | 10 | not_rejected 1283, r_above_1atr 131 | 0 | n/a | -14.54 | -1.28 | -1.28 | n/a | 0.00 | 145 | 10 | 0 (n/a) | no (1.00) | -14.11 / -15.56 | **FAIL**: not profitable after cost |

## 3m

| Version | Trades | Skipped | Win % | BE win % | Avg net | Avg R | Avg loser R | Avg winner R | PF | Max DD | Losing streak | Gap stops (avg overshoot) | Beat random (p) | Tuning / held-out avg net | Verdict |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| touch / r1 / inner / buf 2 pts | 668 | no_next_bar 4, r_above_1atr 274, r_below_3pts 83 | 32 | 46 | -4.12 | -0.53 | -1.41 | +1.33 | 0.55 | 2796 | 15 | 0 (n/a) | no (0.97) | -3.84 / -4.99 | **FAIL**: not profitable after cost |
| touch / r1 / inner / buf 1 pts *(sensitivity)* | 620 | no_next_bar 4, r_above_1atr 257, r_below_3pts 148 | 32 | 48 | -4.51 | -0.54 | -1.41 | +1.30 | 0.51 | 2831 | 16 | 1 (0.1) | no (1.00) | -4.32 / -5.10 | **FAIL**: not profitable after cost |
| touch / r1 / inner / buf 0.5 ATR *(sensitivity)* | 557 | in_trade 1, no_next_bar 4, r_above_1atr 467 | 33 | 45 | -5.28 | -0.31 | -1.21 | +1.48 | 0.60 | 3012 | 12 | 0 (n/a) | no (1.00) | -4.49 / -7.42 | **FAIL**: not profitable after cost |
| touch / r1 / all / buf 2 pts | 957 | in_trade 11, no_next_bar 11, r_above_1atr 325, r_below_3pts 120 | 32 | 47 | -4.07 | -0.54 | -1.42 | +1.32 | 0.54 | 3949 | 14 | 1 (3.2) | no (0.99) | -4.10 / -3.99 | **FAIL**: not profitable after cost |
| touch / r1 / all / buf 1 pts *(sensitivity)* | 886 | in_trade 10, no_next_bar 11, r_above_1atr 301, r_below_3pts 216 | 31 | 47 | -4.33 | -0.56 | -1.43 | +1.31 | 0.52 | 3871 | 18 | 3 (1.4) | no (1.00) | -4.37 / -4.21 | **FAIL**: not profitable after cost |
| touch / r1 / all / buf 0.5 ATR *(sensitivity)* | 810 | in_trade 8, no_next_bar 11, r_above_1atr 595 | 34 | 45 | -4.77 | -0.29 | -1.21 | +1.47 | 0.63 | 3972 | 14 | 0 (n/a) | no (0.99) | -4.34 / -5.91 | **FAIL**: not profitable after cost |
| touch / r2 / inner / buf 2 pts | 668 | no_next_bar 4, r_above_1atr 274, r_below_3pts 83 | 19 | 25 | -3.22 | -0.37 | -1.41 | +4.14 | 0.69 | 2169 | 31 | 1 (0.1) | no (0.71) | -2.37 / -5.87 | **FAIL**: not profitable after cost |
| touch / r2 / inner / buf 1 pts *(sensitivity)* | 620 | no_next_bar 4, r_above_1atr 257, r_below_3pts 148 | 19 | 26 | -3.07 | -0.36 | -1.42 | +4.02 | 0.70 | 1959 | 30 | 2 (0.6) | no (0.76) | -2.43 / -5.06 | **FAIL**: not profitable after cost |
| touch / r2 / inner / buf 0.5 ATR *(sensitivity)* | 557 | in_trade 1, no_next_bar 4, r_above_1atr 467 | 23 | 31 | -4.84 | -0.25 | -1.20 | +2.93 | 0.67 | 2885 | 20 | 0 (n/a) | no (0.97) | -3.95 / -7.26 | **FAIL**: not profitable after cost |
| touch / r2 / all / buf 2 pts | 957 | in_trade 11, no_next_bar 11, r_above_1atr 325, r_below_3pts 120 | 17 | 22 | -2.77 | -0.35 | -1.42 | +4.72 | 0.73 | 2729 | 24 | 3 (1.2) | no (0.70) | -2.73 / -2.89 | **FAIL**: not profitable after cost |
| touch / r2 / all / buf 1 pts *(sensitivity)* | 886 | in_trade 10, no_next_bar 11, r_above_1atr 301, r_below_3pts 216 | 18 | 23 | -2.70 | -0.36 | -1.43 | +4.54 | 0.74 | 2523 | 39 | 5 (1.2) | no (0.72) | -2.96 / -1.92 | **FAIL**: not profitable after cost |
| touch / r2 / all / buf 0.5 ATR *(sensitivity)* | 810 | in_trade 8, no_next_bar 11, r_above_1atr 595 | 21 | 28 | -4.61 | -0.27 | -1.21 | +3.18 | 0.69 | 3947 | 24 | 0 (n/a) | no (0.99) | -4.65 / -4.51 | **FAIL**: not profitable after cost |
| reject / r1 / inner / buf 2 pts | 32 | not_rejected 927, r_above_1atr 70 | 47 | 46 | +0.31 | +0.06 | -1.20 | +1.49 | 1.03 | 125 | 4 | 0 (n/a) | no (0.10) | +0.14 / +0.77 | **EDGE NOT ESTABLISHED**: too few sessions/trades |
| reject / r1 / inner / buf 1 pts *(sensitivity)* | 35 | not_rejected 927, r_above_1atr 67 | 43 | 46 | -1.43 | -0.06 | -1.21 | +1.47 | 0.87 | 174 | 5 | 0 (n/a) | no (0.24) | -2.02 / +0.27 | **FAIL**: not profitable after cost |
| reject / r1 / inner / buf 0.5 ATR *(sensitivity)* | 7 | not_rejected 927, r_above_1atr 95 | 14 | 45 | -18.24 | -0.75 | -1.13 | +1.56 | 0.21 | 128 | 4 | 0 (n/a) | no (0.96) | -25.16 / -13.05 | **FAIL**: not profitable after cost |
| reject / r1 / all / buf 2 pts | 63 | no_next_bar 1, not_rejected 1263, r_above_1atr 97 | 41 | 47 | -2.25 | -0.10 | -1.21 | +1.47 | 0.80 | 226 | 6 | 1 (3.2) | no (0.32) | -1.99 / -2.86 | **FAIL**: not profitable after cost |
| reject / r1 / all / buf 1 pts *(sensitivity)* | 70 | no_next_bar 1, not_rejected 1263, r_above_1atr 90 | 39 | 47 | -3.24 | -0.19 | -1.23 | +1.45 | 0.72 | 300 | 7 | 1 (4.2) | no (0.52) | -3.00 / -3.85 | **FAIL**: not profitable after cost |
| reject / r1 / all / buf 0.5 ATR *(sensitivity)* | 15 | no_next_bar 1, not_rejected 1263, r_above_1atr 145 | 20 | 54 | -14.60 | -0.68 | -1.16 | +1.24 | 0.21 | 236 | 5 | 0 (n/a) | no (0.99) | -13.72 / -15.61 | **FAIL**: not profitable after cost |
| reject / r2 / inner / buf 2 pts | 32 | not_rejected 927, r_above_1atr 70 | 28 | 38 | -4.97 | -0.32 | -1.21 | +1.95 | 0.63 | 249 | 6 | 0 (n/a) | no (0.76) | -3.47 / -8.78 | **FAIL**: not profitable after cost |
| reject / r2 / inner / buf 1 pts *(sensitivity)* | 35 | not_rejected 927, r_above_1atr 67 | 29 | 39 | -4.77 | -0.35 | -1.22 | +1.83 | 0.62 | 283 | 6 | 0 (n/a) | no (0.71) | -3.65 / -8.00 | **FAIL**: not profitable after cost |
| reject / r2 / inner / buf 0.5 ATR *(sensitivity)* | 7 | not_rejected 927, r_above_1atr 95 | 0 | n/a | -26.46 | -1.13 | -1.13 | n/a | 0.00 | 185 | 7 | 0 (n/a) | no (1.00) | -25.16 / -27.44 | **FAIL**: not profitable after cost |
| reject / r2 / all / buf 2 pts | 63 | no_next_bar 1, not_rejected 1263, r_above_1atr 97 | 27 | 34 | -3.78 | -0.16 | -1.22 | +2.71 | 0.73 | 322 | 8 | 1 (3.2) | no (0.75) | -2.30 / -7.22 | **FAIL**: not profitable after cost |
| reject / r2 / all / buf 1 pts *(sensitivity)* | 70 | no_next_bar 1, not_rejected 1263, r_above_1atr 90 | 26 | 34 | -4.27 | -0.19 | -1.23 | +2.83 | 0.68 | 397 | 8 | 1 (4.2) | no (0.81) | -3.14 / -7.10 | **FAIL**: not profitable after cost |
| reject / r2 / all / buf 0.5 ATR *(sensitivity)* | 15 | no_next_bar 1, not_rejected 1263, r_above_1atr 145 | 13 | 41 | -15.69 | -0.62 | -1.16 | +2.86 | 0.22 | 293 | 9 | 0 (n/a) | no (0.97) | -8.56 / -23.83 | **FAIL**: not profitable after cost |


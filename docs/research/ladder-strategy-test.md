# Strategy test: NIFTY 50 (3m)

Data: 133 sessions with stored 1m bars, 2026-05-25 to 2026-12-04. NVS settings changed: none. Index points, one unit, round-trip cost 3 points per trade (an assumption for option spread + charges, not measured). Entry at the next bar's open after a closed-bar signal; no position is held overnight.

How to read it: **Avg net** is the average result per trade after cost. **Random** is the average of 300 random strategies trading the same days with the same exits; **Random as good** is the share of them that did at least as well (below 0.05 = unlikely to be luck). **Eval** is the untouched last quarter of the sessions with its 95 % range. A verdict needs every condition: positive evaluation range, validation agrees, no single day carries it, >= 60 sessions, >= 30 evaluation trades, and beating random entries.

Ladder: 113 sessions have a daily ladder (the first ~20 sessions warm up the ATR). Benchmark: +1.5R per trade after the 3-point cost. **Avg R** is net points divided by the initial risk (entry to the zone's far edge).

**6 strategy/timeframe combinations were tested**: with that many, about one can pass by chance, so a single CANDIDATE is a reason to keep watching, not to trade.

## Zone accuracy gate (within +-4 pts on 8 dated days): **FAILED** (7/8 days)

| Day | Open | ATR(20) | Worst edge error | Within tolerance |
|---|---|---|---|---|
| 2026-09-22 | 23454.05 | 189.1 | 1.6 | yes |
| 2026-09-24 | 23221.80 | 187.2 | 1.3 | yes |
| 2026-09-29 | 22732.45 | 204.3 | 1.6 | yes |
| 2026-09-30 | 22665.00 | 204.6 | 0.8 | yes |
| 2026-10-01 | 22543.70 | 205.1 | 3.9 | yes |
| 2026-10-23 | 22742.20 | 268.1 | 3.8 | yes |
| 2026-10-28 | 22678.00 | 275.6 | 1.5 | yes |
| 2026-11-03 | 23582.25 | 279.8 | 6.3 | **no** |
| 2026-11-06 | 24538.20 | 300.1 | 5.6 | not gated |

By the rule, **the backtest below does not count** while this gate fails.

## Strategies (3m, 3 pts cost per trade)

| Strategy | Trades | Win % | Break-even win % | Avg net | Avg R | Profit factor | Random avg | Random as good | Tuning net | Held-out net | Max drawdown | Longest losing streak | Verdict |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| ladder D, target 1.7R | 187 | 52 | 49 | +2.82 | +0.02 | 1.13 | -3.69 | 0.04 | +481 | +46 | 533 | 8 | **EDGE NOT ESTABLISHED**: average R after cost >= +1.5R; profit factor > 1.3 (does not count: zone accuracy gate failed) |
| ladder D, target next level | 198 | 47 | 46 | +0.49 | -0.02 | 1.03 | -3.02 | 0.14 | -8 | +105 | 427 | 6 | **EDGE NOT ESTABLISHED**: average R after cost >= +1.5R; clearly better than random (share as good < 0.05); profitable in the tuning period; profit factor > 1.3 (does not count: zone accuracy gate failed) |
| ladder D + 4H, target 1.7R | 242 | 52 | 50 | +1.45 | -0.03 | 1.07 | -3.40 | 0.06 | +369 | -18 | 516 | 6 | **EDGE NOT ESTABLISHED**: average R after cost >= +1.5R; clearly better than random (share as good < 0.05); profitable in the held-out period; profit factor > 1.3 (does not count: zone accuracy gate failed) |
| ladder D, entries from 09:20, 1.7R | 129 | 51 | 50 | +1.10 | +0.01 | 1.05 | -3.47 | 0.11 | +333 | -191 | 415 | 5 | **EDGE NOT ESTABLISHED**: average R after cost >= +1.5R; clearly better than random (share as good < 0.05); profitable in the held-out period; profit factor > 1.3; no single month makes all the profit (does not count: zone accuracy gate failed) |
| ladder D Supply/Demand only, 1.7R | 128 | 55 | 50 | +3.71 | +0.04 | 1.19 | -3.16 | 0.04 | +507 | -32 | 569 | 7 | **EDGE NOT ESTABLISHED**: average R after cost >= +1.5R; profitable in the held-out period; profit factor > 1.3 (does not count: zone accuracy gate failed) |
| ladder D Targets only, 1.7R | 62 | 47 | 46 | +0.56 | -0.06 | 1.02 | -2.87 | 0.32 | -52 | +86 | 408 | 7 | **EDGE NOT ESTABLISHED**: too few sessions/trades (does not count: zone accuracy gate failed) |

Rules per strategy (yes / no, value):

- **ladder D, target 1.7R**: at least 60 sessions: yes (133); about 100 or more trades: yes (187); average R after cost >= +1.5R: no (+0.02R); clearly better than random (share as good < 0.05): yes (0.04); profitable in the tuning period: yes (+481 pts); profitable in the held-out period: yes (+46 pts); profit factor > 1.3: no (1.13); no single month makes all the profit: yes (total +527, best month +387)
- **ladder D, target next level**: at least 60 sessions: yes (133); about 100 or more trades: yes (198); average R after cost >= +1.5R: no (-0.02R); clearly better than random (share as good < 0.05): no (0.14); profitable in the tuning period: no (-8 pts); profitable in the held-out period: yes (+105 pts); profit factor > 1.3: no (1.03); no single month makes all the profit: yes (total +98, best month +80)
- **ladder D + 4H, target 1.7R**: at least 60 sessions: yes (133); about 100 or more trades: yes (242); average R after cost >= +1.5R: no (-0.03R); clearly better than random (share as good < 0.05): no (0.06); profitable in the tuning period: yes (+369 pts); profitable in the held-out period: no (-18 pts); profit factor > 1.3: no (1.07); no single month makes all the profit: yes (total +351, best month +185)
- **ladder D, entries from 09:20, 1.7R**: at least 60 sessions: yes (133); about 100 or more trades: yes (129); average R after cost >= +1.5R: no (+0.01R); clearly better than random (share as good < 0.05): no (0.11); profitable in the tuning period: yes (+333 pts); profitable in the held-out period: no (-191 pts); profit factor > 1.3: no (1.05); no single month makes all the profit: no (total +142, best month +290)
- **ladder D Supply/Demand only, 1.7R**: at least 60 sessions: yes (133); about 100 or more trades: yes (128); average R after cost >= +1.5R: no (+0.04R); clearly better than random (share as good < 0.05): yes (0.04); profitable in the tuning period: yes (+507 pts); profitable in the held-out period: no (-32 pts); profit factor > 1.3: no (1.19); no single month makes all the profit: yes (total +475, best month +381)
- **ladder D Targets only, 1.7R**: at least 60 sessions: yes (133); about 100 or more trades: no (62); average R after cost >= +1.5R: no (-0.06R); clearly better than random (share as good < 0.05): no (0.32); profitable in the tuning period: no (-52 pts); profitable in the held-out period: yes (+86 pts); profit factor > 1.3: no (1.02); no single month makes all the profit: no (total +35, best month +145)


# C16b: ladder first touches with a scalper candle stop

Data: 133 sessions, 2026-05-25 to 2026-12-04; 3 pts cost per trade. Daily ladder, first touch of each zone per day, entry at the next bar's open, stop = trigger bar's low - buffer (long) / high + buffer (short), resting stop and target from the entry bar (a bar hitting both = stop; a gap through the stop fills at the open), flat at the close. Skipped: R < 3 pts or R > 1 x ATR(14) of the chart timeframe. R2 target = min(entry + 80 pts, next ladder edge).

Pass rules (all): >= 60 sessions, >= ~100 trades, avg R >= +1.5R after cost, better than random entries (share < 0.05), profitable in tuning AND held-out, profit factor > 1.3, no single month makes all the profit. Note: with a 1.7R target no trade can earn more than ~+1.7R, so a +1.5R AVERAGE needs ~95 % winners.

**16 main rows + 32 buffer-sensitivity rows**: chance alone would pass about 2.4 of them. A pass counts only if its neighbours (same version on the other timeframe, or with the other buffers) are positive too.

**Verdict:** no version passes. **GTI (ladder) goes back to display-only.**

## 1m

| Version | Trades | Skipped | Win % | BE win % | Avg net | Avg R | Avg loser R | Avg winner R | PF | Max DD | Losing streak | Gap stops (avg overshoot) | Beat random (p) | Tuning / held-out avg net | Verdict |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| touch / r1 / inner / buf 2 pts | 90 | no_next_bar 1, r_above_1atr 46, r_below_3pts 24 | 30 | 49 | -3.79 | -0.71 | -1.54 | +1.23 | 0.45 | 341 | 13 | 0 (n/a) | no (0.81) | -2.74 / -6.11 | **FAIL**: not profitable after cost |
| touch / r1 / inner / buf 1 pts *(sensitivity)* | 75 | no_next_bar 1, r_above_1atr 44, r_below_3pts 41 | 31 | 50 | -3.94 | -0.68 | -1.52 | +1.22 | 0.44 | 296 | 11 | 0 (n/a) | no (0.86) | -2.65 / -6.87 | **FAIL**: not profitable after cost |
| touch / r1 / inner / buf 0.5 ATR *(sensitivity)* | 87 | no_next_bar 1, r_above_1atr 72, r_below_3pts 1 | 30 | 47 | -4.53 | -0.56 | -1.38 | +1.36 | 0.49 | 407 | 16 | 0 (n/a) | no (0.96) | -3.65 / -6.60 | **FAIL**: not profitable after cost |
| touch / r1 / all / buf 2 pts | 120 | in_trade 1, no_next_bar 5, r_above_1atr 65, r_below_3pts 38 | 29 | 48 | -3.82 | -0.74 | -1.55 | +1.21 | 0.45 | 489 | 16 | 1 (1.0) | no (0.88) | -3.13 / -5.43 | **FAIL**: not profitable after cost |
| touch / r1 / all / buf 1 pts *(sensitivity)* | 106 | in_trade 1, no_next_bar 5, r_above_1atr 56, r_below_3pts 61 | 30 | 49 | -3.82 | -0.72 | -1.54 | +1.20 | 0.44 | 435 | 8 | 0 (n/a) | no (0.81) | -3.01 / -5.80 | **FAIL**: not profitable after cost |
| touch / r1 / all / buf 0.5 ATR *(sensitivity)* | 123 | in_trade 1, no_next_bar 5, r_above_1atr 98, r_below_3pts 2 | 29 | 48 | -4.79 | -0.58 | -1.37 | +1.31 | 0.44 | 590 | 9 | 1 (0.1) | no (0.98) | -4.07 / -6.42 | **FAIL**: not profitable after cost |
| touch / r2 / inner / buf 2 pts | 90 | no_next_bar 1, r_above_1atr 46, r_below_3pts 24 | 16 | 22 | -2.91 | -0.52 | -1.54 | +5.00 | 0.65 | 287 | 15 | 0 (n/a) | no (0.58) | -1.39 / -6.27 | **FAIL**: not profitable after cost |
| touch / r2 / inner / buf 1 pts *(sensitivity)* | 75 | no_next_bar 1, r_above_1atr 44, r_below_3pts 41 | 17 | 23 | -2.39 | -0.32 | -1.52 | +5.37 | 0.72 | 223 | 13 | 0 (n/a) | no (0.39) | -0.71 / -6.18 | **FAIL**: not profitable after cost |
| touch / r2 / inner / buf 0.5 ATR *(sensitivity)* | 87 | no_next_bar 1, r_above_1atr 72, r_below_3pts 1 | 18 | 25 | -3.37 | -0.37 | -1.38 | +4.14 | 0.67 | 341 | 16 | 0 (n/a) | no (0.66) | -1.92 / -6.76 | **FAIL**: not profitable after cost |
| touch / r2 / all / buf 2 pts | 120 | in_trade 1, no_next_bar 5, r_above_1atr 65, r_below_3pts 38 | 17 | 21 | -1.92 | -0.45 | -1.55 | +5.08 | 0.76 | 308 | 18 | 1 (1.0) | no (0.37) | -1.60 / -2.68 | **FAIL**: not profitable after cost |
| touch / r2 / all / buf 1 pts *(sensitivity)* | 106 | in_trade 1, no_next_bar 5, r_above_1atr 56, r_below_3pts 61 | 18 | 21 | -1.49 | -0.25 | -1.54 | +5.66 | 0.82 | 277 | 19 | 0 (n/a) | no (0.23) | -1.35 / -1.83 | **FAIL**: not profitable after cost |
| touch / r2 / all / buf 0.5 ATR *(sensitivity)* | 123 | in_trade 1, no_next_bar 5, r_above_1atr 98, r_below_3pts 2 | 16 | 24 | -3.67 | -0.49 | -1.38 | +4.09 | 0.63 | 479 | 20 | 1 (0.1) | no (0.80) | -2.56 / -6.15 | **FAIL**: not profitable after cost |
| reject / r1 / inner / buf 2 pts | 6 | not_rejected 147, r_above_1atr 8 | 33 | 58 | -6.77 | -0.39 | -1.24 | +1.31 | 0.36 | 48 | 3 | 0 (n/a) | no (0.89) | +2.62 / -16.17 | **FAIL**: not profitable after cost |
| reject / r1 / inner / buf 1 pts *(sensitivity)* | 6 | not_rejected 147, r_above_1atr 8 | 33 | 60 | -6.67 | -0.43 | -1.27 | +1.25 | 0.33 | 46 | 3 | 0 (n/a) | no (0.82) | +1.82 / -15.17 | **FAIL**: not profitable after cost |
| reject / r1 / inner / buf 0.5 ATR *(sensitivity)* | 0 | not_rejected 147, r_above_1atr 14 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | 0 | 0 | 0 (n/a) | n/a | n/a / n/a | **FAIL**: no trades |
| reject / r1 / all / buf 2 pts | 8 | not_rejected 205, r_above_1atr 16 | 50 | 57 | -2.07 | +0.03 | -1.24 | +1.30 | 0.74 | 48 | 3 | 0 (n/a) | no (0.38) | +6.39 / -16.17 | **FAIL**: not profitable after cost |
| reject / r1 / all / buf 1 pts *(sensitivity)* | 9 | not_rejected 205, r_above_1atr 15 | 44 | 61 | -4.13 | -0.15 | -1.25 | +1.22 | 0.52 | 63 | 4 | 0 (n/a) | no (0.62) | +1.38 / -15.17 | **FAIL**: not profitable after cost |
| reject / r1 / all / buf 0.5 ATR *(sensitivity)* | 0 | not_rejected 205, r_above_1atr 24 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | 0 | 0 | 0 (n/a) | n/a | n/a / n/a | **FAIL**: no trades |
| reject / r2 / inner / buf 2 pts | 6 | not_rejected 147, r_above_1atr 8 | 17 | 34 | -7.96 | -0.23 | -1.25 | +4.89 | 0.38 | 62 | 4 | 0 (n/a) | no (0.73) | +0.25 / -16.17 | **FAIL**: not profitable after cost |
| reject / r2 / inner / buf 1 pts *(sensitivity)* | 6 | not_rejected 147, r_above_1atr 8 | 17 | 33 | -7.12 | -0.08 | -1.27 | +5.86 | 0.41 | 58 | 4 | 0 (n/a) | no (0.57) | +0.92 / -15.17 | **FAIL**: not profitable after cost |
| reject / r2 / inner / buf 0.5 ATR *(sensitivity)* | 0 | not_rejected 147, r_above_1atr 14 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | 0 | 0 | 0 (n/a) | n/a | n/a / n/a | **FAIL**: no trades |
| reject / r2 / all / buf 2 pts | 8 | not_rejected 205, r_above_1atr 16 | 38 | 34 | +1.63 | +1.24 | -1.25 | +5.38 | 1.17 | 48 | 3 | 0 (n/a) | no (0.20) | +12.31 / -16.17 | **EDGE NOT ESTABLISHED**: too few sessions/trades |
| reject / r2 / all / buf 1 pts *(sensitivity)* | 9 | not_rejected 205, r_above_1atr 15 | 33 | 33 | +0.02 | +1.36 | -1.26 | +6.61 | 1.00 | 63 | 4 | 0 (n/a) | no (0.24) | +7.62 / -15.17 | **EDGE NOT ESTABLISHED**: too few sessions/trades |
| reject / r2 / all / buf 0.5 ATR *(sensitivity)* | 0 | not_rejected 205, r_above_1atr 24 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | 0 | 0 | 0 (n/a) | n/a | n/a / n/a | **FAIL**: no trades |

## 3m

| Version | Trades | Skipped | Win % | BE win % | Avg net | Avg R | Avg loser R | Avg winner R | PF | Max DD | Losing streak | Gap stops (avg overshoot) | Beat random (p) | Tuning / held-out avg net | Verdict |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| touch / r1 / inner / buf 2 pts | 100 | no_next_bar 1, r_above_1atr 39, r_below_3pts 21 | 33 | 43 | -2.81 | -0.51 | -1.44 | +1.38 | 0.66 | 281 | 10 | 0 (n/a) | no (0.38) | -1.45 / -6.31 | **FAIL**: not profitable after cost |
| touch / r1 / inner / buf 1 pts *(sensitivity)* | 94 | no_next_bar 1, r_above_1atr 37, r_below_3pts 29 | 35 | 45 | -2.74 | -0.47 | -1.45 | +1.33 | 0.65 | 258 | 10 | 0 (n/a) | no (0.42) | -1.37 / -5.98 | **FAIL**: not profitable after cost |
| touch / r1 / inner / buf 0.5 ATR *(sensitivity)* | 91 | in_trade 1, no_next_bar 1, r_above_1atr 68 | 33 | 47 | -5.66 | -0.34 | -1.23 | +1.45 | 0.55 | 515 | 9 | 0 (n/a) | no (0.96) | -3.20 / -10.93 | **FAIL**: not profitable after cost |
| touch / r1 / all / buf 2 pts | 146 | no_next_bar 7, r_above_1atr 46, r_below_3pts 30 | 32 | 44 | -3.21 | -0.59 | -1.46 | +1.32 | 0.59 | 498 | 9 | 0 (n/a) | no (0.50) | -2.87 / -3.95 | **FAIL**: not profitable after cost |
| touch / r1 / all / buf 1 pts *(sensitivity)* | 133 | no_next_bar 7, r_above_1atr 43, r_below_3pts 46 | 32 | 44 | -3.28 | -0.60 | -1.48 | +1.32 | 0.58 | 465 | 9 | 0 (n/a) | no (0.53) | -2.96 / -3.89 | **FAIL**: not profitable after cost |
| touch / r1 / all / buf 0.5 ATR *(sensitivity)* | 137 | in_trade 1, no_next_bar 7, r_above_1atr 84 | 31 | 45 | -5.27 | -0.39 | -1.24 | +1.46 | 0.57 | 722 | 10 | 0 (n/a) | no (0.95) | -4.78 / -6.23 | **FAIL**: not profitable after cost |
| touch / r2 / inner / buf 2 pts | 100 | no_next_bar 1, r_above_1atr 39, r_below_3pts 21 | 20 | 28 | -3.47 | -0.54 | -1.43 | +3.01 | 0.64 | 356 | 7 | 0 (n/a) | no (0.72) | -1.94 / -7.41 | **FAIL**: not profitable after cost |
| touch / r2 / inner / buf 1 pts *(sensitivity)* | 94 | no_next_bar 1, r_above_1atr 37, r_below_3pts 29 | 21 | 28 | -2.71 | -0.40 | -1.45 | +3.49 | 0.71 | 278 | 7 | 0 (n/a) | no (0.51) | -1.08 / -6.55 | **FAIL**: not profitable after cost |
| touch / r2 / inner / buf 0.5 ATR *(sensitivity)* | 91 | in_trade 1, no_next_bar 1, r_above_1atr 68 | 22 | 32 | -5.46 | -0.27 | -1.20 | +3.05 | 0.61 | 524 | 12 | 0 (n/a) | no (0.89) | -3.97 / -8.66 | **FAIL**: not profitable after cost |
| touch / r2 / all / buf 2 pts | 146 | no_next_bar 7, r_above_1atr 46, r_below_3pts 30 | 18 | 22 | -1.93 | -0.45 | -1.47 | +4.05 | 0.79 | 383 | 10 | 1 (0.5) | no (0.45) | -2.33 / -1.05 | **FAIL**: not profitable after cost |
| touch / r2 / all / buf 1 pts *(sensitivity)* | 133 | no_next_bar 7, r_above_1atr 43, r_below_3pts 46 | 20 | 22 | -0.93 | -0.22 | -1.47 | +4.70 | 0.90 | 301 | 10 | 0 (n/a) | no (0.27) | -1.36 / -0.09 | **FAIL**: not profitable after cost |
| touch / r2 / all / buf 0.5 ATR *(sensitivity)* | 137 | in_trade 1, no_next_bar 7, r_above_1atr 84 | 21 | 27 | -3.52 | -0.25 | -1.22 | +3.37 | 0.74 | 496 | 10 | 0 (n/a) | no (0.82) | -4.24 / -2.09 | **FAIL**: not profitable after cost |
| reject / r1 / inner / buf 2 pts | 6 | not_rejected 148, r_above_1atr 7 | 67 | 55 | +5.00 | +0.59 | -1.16 | +1.46 | 1.62 | 31 | 1 | 0 (n/a) | no (0.07) | +11.78 / -8.56 | **EDGE NOT ESTABLISHED**: too few sessions/trades |
| reject / r1 / inner / buf 1 pts *(sensitivity)* | 6 | not_rejected 148, r_above_1atr 7 | 67 | 56 | +4.20 | +0.57 | -1.17 | +1.44 | 1.55 | 30 | 1 | 0 (n/a) | no (0.08) | +10.76 / -8.91 | **EDGE NOT ESTABLISHED**: too few sessions/trades |
| reject / r1 / inner / buf 0.5 ATR *(sensitivity)* | 1 | not_rejected 148, r_above_1atr 12 | 0 | n/a | -23.38 | -1.15 | -1.15 | n/a | 0.00 | 23 | 1 | 0 (n/a) | no (0.98) | n/a / -23.38 | **FAIL**: not profitable after cost |
| reject / r1 / all / buf 2 pts | 8 | not_rejected 213, r_above_1atr 8 | 62 | 52 | +3.82 | +0.44 | -1.23 | +1.44 | 1.52 | 31 | 1 | 0 (n/a) | no (0.08) | +11.78 / -4.13 | **EDGE NOT ESTABLISHED**: too few sessions/trades |
| reject / r1 / all / buf 1 pts *(sensitivity)* | 8 | not_rejected 213, r_above_1atr 8 | 62 | 54 | +3.14 | +0.41 | -1.25 | +1.41 | 1.45 | 30 | 1 | 0 (n/a) | no (0.06) | +10.76 / -4.48 | **EDGE NOT ESTABLISHED**: too few sessions/trades |
| reject / r1 / all / buf 0.5 ATR *(sensitivity)* | 3 | not_rejected 213, r_above_1atr 13 | 0 | n/a | -20.02 | -1.18 | -1.18 | n/a | 0.00 | 60 | 3 | 0 (n/a) | no (0.99) | n/a / -20.02 | **FAIL**: not profitable after cost |
| reject / r2 / inner / buf 2 pts | 6 | not_rejected 148, r_above_1atr 7 | 33 | 42 | -4.21 | -0.18 | -1.21 | +1.89 | 0.68 | 44 | 2 | 0 (n/a) | no (0.49) | +4.79 / -22.20 | **FAIL**: not profitable after cost |
| reject / r2 / inner / buf 1 pts *(sensitivity)* | 6 | not_rejected 148, r_above_1atr 7 | 33 | 41 | -3.54 | -0.14 | -1.23 | +2.04 | 0.71 | 42 | 2 | 0 (n/a) | no (0.44) | +5.29 / -21.20 | **FAIL**: not profitable after cost |
| reject / r2 / inner / buf 0.5 ATR *(sensitivity)* | 1 | not_rejected 148, r_above_1atr 12 | 0 | n/a | -23.38 | -1.15 | -1.15 | n/a | 0.00 | 23 | 1 | 0 (n/a) | no (0.98) | n/a / -23.38 | **FAIL**: not profitable after cost |
| reject / r2 / all / buf 2 pts | 8 | not_rejected 213, r_above_1atr 8 | 25 | 39 | -6.02 | -0.47 | -1.26 | +1.89 | 0.52 | 67 | 4 | 0 (n/a) | no (0.69) | +4.79 / -16.83 | **FAIL**: not profitable after cost |
| reject / r2 / all / buf 1 pts *(sensitivity)* | 8 | not_rejected 213, r_above_1atr 8 | 25 | 37 | -5.27 | -0.45 | -1.29 | +2.04 | 0.56 | 63 | 4 | 0 (n/a) | no (0.59) | +5.29 / -15.83 | **FAIL**: not profitable after cost |
| reject / r2 / all / buf 0.5 ATR *(sensitivity)* | 3 | not_rejected 213, r_above_1atr 13 | 0 | n/a | -20.02 | -1.18 | -1.18 | n/a | 0.00 | 60 | 3 | 0 (n/a) | no (0.98) | n/a / -20.02 | **FAIL**: not profitable after cost |


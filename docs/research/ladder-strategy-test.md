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


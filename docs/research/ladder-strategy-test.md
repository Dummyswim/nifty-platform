# Strategy test: NIFTY 50 (3m)

Data: 133 sessions with stored 1m bars, 2026-05-25 to 2026-12-04. NVS settings changed: none. Index points, one unit, round-trip cost 3 points per trade (an assumption for option spread + charges, not measured). Entry at the next bar's open after a closed-bar signal; no position is held overnight.

How to read it: **Avg net** is the average result per trade after cost. **Random** is the average of 300 random strategies trading the same days with the same exits; **Random as good** is the share of them that did at least as well (below 0.05 = unlikely to be luck). **Eval** is the untouched last quarter of the sessions with its 95 % range. A verdict needs every condition: positive evaluation range, validation agrees, no single day carries it, >= 60 sessions, >= 30 evaluation trades, and beating random entries.

Ladder: 113 sessions have a daily ladder (the first ~20 sessions warm up the ATR). Benchmark: +1.5R per trade after the 3-point cost. **Avg R** is net points divided by the initial risk (entry to the zone's far edge).

**6 strategy/timeframe combinations were tested**: with that many, about one can pass by chance, so a single CANDIDATE is a reason to keep watching, not to trade.

## 3m

| Strategy | Trades | Days | Win % | Avg gross | Avg net | Avg R | Random | Random as good | Eval (net, 95 % range) | Verdict |
|---|---|---|---|---|---|---|---|---|---|---|
| ladder D, target 1.7R | 187 | 111 | 52 | +5.82 | +2.82 | +0.02 | -3.69 | 0.04 | +0.87 [-15.7, +20.6] (53 trades) | **FAIL**: evaluation CI lower bound > 0; survives leave-one-session-out on evaluation |
| ladder D, target next level | 198 | 111 | 47 | +3.49 | +0.49 | -0.02 | -3.02 | 0.14 | +1.79 [-12.9, +16.9] (59 trades) | **FAIL**: evaluation CI lower bound > 0; survives leave-one-session-out on evaluation; beats random entries (share as good < 0.05) |
| ladder D + 4H, target 1.7R | 242 | 111 | 52 | +4.45 | +1.45 | -0.03 | -3.40 | 0.06 | -0.23 [-12.3, +12.9] (78 trades) | **FAIL**: evaluation CI lower bound > 0; survives leave-one-session-out on evaluation; beats random entries (share as good < 0.05) |
| ladder D, entries from 09:20, 1.7R | 129 | 96 | 51 | +4.10 | +1.10 | +0.01 | -3.47 | 0.11 | -5.03 [-22.7, +12.3] (38 trades) | **FAIL**: evaluation CI lower bound > 0; survives leave-one-session-out on evaluation; beats random entries (share as good < 0.05) |
| ladder D Supply/Demand only, 1.7R | 128 | 100 | 55 | +6.71 | +3.71 | +0.04 | -3.16 | 0.04 | -0.91 [-22.5, +25.8] (35 trades) | **FAIL**: evaluation CI lower bound > 0; survives leave-one-session-out on evaluation |
| ladder D Targets only, 1.7R | 62 | 62 | 47 | +3.56 | +0.56 | -0.06 | -2.87 | 0.32 | +4.31 [-24.9, +31.2] (20 trades) | **FAIL**: evaluation CI lower bound > 0; survives leave-one-session-out on evaluation; at least 30 evaluation trades; beats random entries (share as good < 0.05) |


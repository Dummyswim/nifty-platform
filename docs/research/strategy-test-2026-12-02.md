# Strategy test: NIFTY 50 (3m, 5m, 15m)

Data: 131 sessions with stored 1m bars, 2026-05-25 to 2026-12-02. Index points, one unit, round-trip cost 3 points per trade (an assumption for option spread + charges, not measured). Entry at the next bar's open after a closed-bar signal; no position is held overnight.

How to read it: **Avg net** is the average result per trade after cost. **Random** is the average of 300 random strategies trading the same days with the same exits; **Random as good** is the share of them that did at least as well (below 0.05 = unlikely to be luck). **Eval** is the untouched last quarter of the sessions with its 95 % range. A verdict needs every condition: positive evaluation range, validation agrees, no single day carries it, >= 60 sessions, >= 30 evaluation trades, and beating random entries.

**21 strategy/timeframe combinations were tested**: with that many, about one can pass by chance, so a single CANDIDATE is a reason to keep watching, not to trade.

## 3m

| Strategy | Trades | Days | Win % | Avg gross | Avg net | Random | Random as good | Eval (net, 95 % range) | Verdict |
|---|---|---|---|---|---|---|---|---|---|
| nvs (own exits) | 109 | 78 | 50 | +1.34 | -1.66 | -3.22 | 0.23 | +2.86 [-5.1, +10.9] (29 trades) | **FAIL**: evaluation CI lower bound > 0; validation expectancy agrees in sign (> 0); at least 30 evaluation trades; beats random entries (share as good < 0.05) |
| nvs entries + fixed exit | 109 | 78 | 34 | +4.45 | +1.45 | -2.24 | 0.05 | +6.64 [-5.7, +23.2] (29 trades) | **FAIL**: evaluation CI lower bound > 0; at least 30 evaluation trades; beats random entries (share as good < 0.05) |
| nvs entries + swing exit | 16 | 16 | 56 | +8.28 | +5.28 | -2.35 | 0.12 | +38.93 [+16.8, +56.0] (3 trades) | **FAIL**: validation expectancy agrees in sign (> 0); at least 30 evaluation trades; beats random entries (share as good < 0.05) |
| nvs entries + trail exit | 16 | 16 | 56 | +8.01 | +5.01 | -2.26 | 0.11 | +38.46 [+16.8, +56.0] (3 trades) | **FAIL**: validation expectancy agrees in sign (> 0); at least 30 evaluation trades; beats random entries (share as good < 0.05) |
| balu zone held + fixed exit | 480 | 128 | 30 | +3.14 | +0.14 | -1.86 | 0.04 | +4.13 [-2.5, +12.3] (121 trades) | **FAIL**: evaluation CI lower bound > 0 |
| balu zone held + swing exit | 42 | 33 | 38 | +6.28 | +3.28 | -2.11 | 0.07 | +37.54 [+18.2, +58.9] (7 trades) | **NOT ENOUGH DATA**: too few evaluation trades (7 < 30) |
| balu zone held + trail exit | 42 | 33 | 38 | +4.63 | +1.63 | -1.98 | 0.13 | +35.56 [+15.4, +61.3] (7 trades) | **NOT ENOUGH DATA**: too few evaluation trades (7 < 30) |

## 5m

| Strategy | Trades | Days | Win % | Avg gross | Avg net | Random | Random as good | Eval (net, 95 % range) | Verdict |
|---|---|---|---|---|---|---|---|---|---|
| nvs (own exits) | 80 | 61 | 55 | +3.00 | +0.00 | -2.99 | 0.17 | +0.69 [-12.0, +15.1] (26 trades) | **FAIL**: evaluation CI lower bound > 0; survives leave-one-session-out on evaluation; at least 30 evaluation trades; beats random entries (share as good < 0.05) |
| nvs entries + fixed exit | 80 | 61 | 30 | +2.45 | -0.55 | -1.84 | 0.32 | -4.72 [-12.4, +4.6] (26 trades) | **FAIL**: evaluation CI lower bound > 0; survives leave-one-session-out on evaluation; at least 30 evaluation trades; beats random entries (share as good < 0.05) |
| nvs entries + swing exit | 12 | 12 | 50 | +0.55 | -2.45 | -2.49 | 0.47 | +13.47 [-41.8, +47.6] (3 trades) | **FAIL**: evaluation CI lower bound > 0; validation expectancy agrees in sign (> 0); survives leave-one-session-out on evaluation; at least 30 evaluation trades; beats random entries (share as good < 0.05) |
| nvs entries + trail exit | 12 | 12 | 50 | -0.05 | -3.05 | -1.67 | 0.52 | +11.05 [-41.8, +44.9] (3 trades) | **FAIL**: evaluation CI lower bound > 0; validation expectancy agrees in sign (> 0); survives leave-one-session-out on evaluation; at least 30 evaluation trades; beats random entries (share as good < 0.05) |
| balu zone held + fixed exit | 301 | 119 | 22 | +0.00 | -3.00 | -2.54 | 0.64 | -2.56 [-9.7, +6.2] (65 trades) | **FAIL**: evaluation CI lower bound > 0; validation expectancy agrees in sign (> 0); survives leave-one-session-out on evaluation; beats random entries (share as good < 0.05) |
| balu zone held + swing exit | 43 | 37 | 42 | -0.52 | -3.52 | -2.43 | 0.57 | -10.27 [-31.5, +15.5] (7 trades) | **FAIL**: evaluation CI lower bound > 0; survives leave-one-session-out on evaluation; at least 30 evaluation trades; beats random entries (share as good < 0.05) |
| balu zone held + trail exit | 43 | 37 | 51 | +1.58 | -1.42 | -2.15 | 0.42 | -9.06 [-29.8, +14.0] (7 trades) | **FAIL**: evaluation CI lower bound > 0; survives leave-one-session-out on evaluation; at least 30 evaluation trades; beats random entries (share as good < 0.05) |

## 15m

| Strategy | Trades | Days | Win % | Avg gross | Avg net | Random | Random as good | Eval (net, 95 % range) | Verdict |
|---|---|---|---|---|---|---|---|---|---|
| nvs (own exits) | 45 | 42 | 38 | -2.41 | -5.41 | -3.38 | 0.59 | -1.36 [-36.3, +32.0] (13 trades) | **FAIL**: evaluation CI lower bound > 0; validation expectancy agrees in sign (> 0); survives leave-one-session-out on evaluation; at least 30 evaluation trades; beats random entries (share as good < 0.05) |
| nvs entries + fixed exit | 45 | 42 | 16 | +0.59 | -2.41 | -1.68 | 0.55 | -5.58 [-15.0, +15.6] (13 trades) | **FAIL**: evaluation CI lower bound > 0; survives leave-one-session-out on evaluation; at least 30 evaluation trades; beats random entries (share as good < 0.05) |
| nvs entries + swing exit | 9 | 8 | 56 | +33.67 | +30.67 | -1.60 | 0.06 | -69.06 [-69.1, -69.1] (1 trades) | **FAIL**: evaluation CI lower bound > 0; survives leave-one-session-out on evaluation; at least 30 evaluation trades; beats random entries (share as good < 0.05) |
| nvs entries + trail exit | 9 | 8 | 56 | +33.67 | +30.67 | +0.28 | 0.07 | -69.06 [-69.1, -69.1] (1 trades) | **FAIL**: evaluation CI lower bound > 0; survives leave-one-session-out on evaluation; at least 30 evaluation trades; beats random entries (share as good < 0.05) |
| balu zone held + fixed exit | 117 | 89 | 22 | +4.38 | +1.38 | -1.44 | 0.16 | -1.02 [-10.6, +11.8] (29 trades) | **FAIL**: evaluation CI lower bound > 0; validation expectancy agrees in sign (> 0); survives leave-one-session-out on evaluation; at least 30 evaluation trades; beats random entries (share as good < 0.05) |
| balu zone held + swing exit | 15 | 14 | 40 | +4.07 | +1.07 | -1.02 | 0.40 | -7.77 [-60.3, +44.8] (2 trades) | **FAIL**: evaluation CI lower bound > 0; survives leave-one-session-out on evaluation; at least 30 evaluation trades; beats random entries (share as good < 0.05) |
| balu zone held + trail exit | 15 | 14 | 40 | +6.29 | +3.29 | -1.86 | 0.33 | -7.77 [-60.3, +44.8] (2 trades) | **FAIL**: evaluation CI lower bound > 0; survives leave-one-session-out on evaluation; at least 30 evaluation trades; beats random entries (share as good < 0.05) |


## What this means (written 2026-12-02)

- **Nothing passed.** No NVS or Balu setup, with any of the exit rules, on 3m, 5m or 15m, showed an edge
  that survives costs, the untouched last quarter and the random comparison.
- **The cost is the hurdle.** Random entries average about 0 points before cost, so they lose the cost
  (2-3 points a trade). A setup must earn clearly more than ~3 index points a trade before cost to be
  worth anything for an option buyer.
- **Closest, still not enough:**
  - 3m Balu "zone held" with the fixed 12-point stop: 480 trades, +3.14 before cost, +0.14 after; it did
    beat random entries (0.04), but the evaluation range still includes losing money. It roughly pays its
    costs and no more.
  - 3m NVS entries with the fixed stop: +1.45 after cost, borderline against random (0.05), but it lost
    money in the first half of the data and its evaluation range includes losses.
- **Results swing with the market.** Most setups lost in July-September and made money in October-November.
  A setup that only works in one kind of month is not an edge yet.
- **hybrid.pine's swing stop with a 1.5 ATR cap** skips 85-90 % of trades on these timeframes (the 5-bar
  swing is usually wider), and the few kept are too few to judge. Trailing after +1R rarely changed results.
- **Data limits:** 131 sessions with usable 1m bars, many of them partial (collector not running all day).
  Re-run monthly (`nifty strategy-test`); the verdicts get firmer as days accumulate.

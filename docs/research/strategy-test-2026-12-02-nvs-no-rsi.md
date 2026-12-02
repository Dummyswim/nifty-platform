# Strategy test: NIFTY 50 (1m, 3m, 5m)

Data: 131 sessions with stored 1m bars, 2026-05-25 to 2026-12-02. NVS settings changed: {'use_rsi': False}. Index points, one unit, round-trip cost 3 points per trade (an assumption for option spread + charges, not measured). Entry at the next bar's open after a closed-bar signal; no position is held overnight.

How to read it: **Avg net** is the average result per trade after cost. **Random** is the average of 300 random strategies trading the same days with the same exits; **Random as good** is the share of them that did at least as well (below 0.05 = unlikely to be luck). **Eval** is the untouched last quarter of the sessions with its 95 % range. A verdict needs every condition: positive evaluation range, validation agrees, no single day carries it, >= 60 sessions, >= 30 evaluation trades, and beating random entries.

**21 strategy/timeframe combinations were tested**: with that many, about one can pass by chance, so a single CANDIDATE is a reason to keep watching, not to trade.

## 1m

| Strategy | Trades | Days | Win % | Avg gross | Avg net | Random | Random as good | Eval (net, 95 % range) | Verdict |
|---|---|---|---|---|---|---|---|---|---|
| nvs (own exits) | 175 | 86 | 55 | +3.11 | +0.11 | -3.02 | 0.01 | +0.55 [-3.7, +4.6] (73 trades) | **FAIL**: evaluation CI lower bound > 0; survives leave-one-session-out on evaluation |
| nvs entries + fixed exit | 175 | 86 | 44 | +3.31 | +0.31 | -2.19 | 0.03 | +2.55 [-2.6, +7.8] (73 trades) | **FAIL**: evaluation CI lower bound > 0 |
| nvs entries + swing exit | 27 | 26 | 41 | +0.05 | -2.95 | -1.11 | 0.66 | -4.57 [-16.5, +9.0] (10 trades) | **FAIL**: evaluation CI lower bound > 0; validation expectancy agrees in sign (> 0); survives leave-one-session-out on evaluation; at least 30 evaluation trades; beats random entries (share as good < 0.05) |
| nvs entries + trail exit | 27 | 26 | 41 | -0.61 | -3.61 | -1.00 | 0.75 | -7.48 [-17.0, +2.5] (10 trades) | **FAIL**: evaluation CI lower bound > 0; validation expectancy agrees in sign (> 0); survives leave-one-session-out on evaluation; at least 30 evaluation trades; beats random entries (share as good < 0.05) |
| balu zone held + fixed exit | 1590 | 131 | 33 | +0.14 | -2.86 | -2.42 | 0.86 | -1.98 [-4.0, +0.0] (433 trades) | **FAIL**: evaluation CI lower bound > 0; validation expectancy agrees in sign (> 0); survives leave-one-session-out on evaluation; beats random entries (share as good < 0.05) |
| balu zone held + swing exit | 166 | 98 | 36 | +0.58 | -2.42 | -1.99 | 0.62 | -2.05 [-8.2, +5.2] (38 trades) | **FAIL**: evaluation CI lower bound > 0; validation expectancy agrees in sign (> 0); survives leave-one-session-out on evaluation; beats random entries (share as good < 0.05) |
| balu zone held + trail exit | 166 | 98 | 39 | +0.26 | -2.74 | -2.03 | 0.76 | -4.59 [-9.8, +1.6] (38 trades) | **FAIL**: evaluation CI lower bound > 0; survives leave-one-session-out on evaluation; beats random entries (share as good < 0.05) |

## 3m

| Strategy | Trades | Days | Win % | Avg gross | Avg net | Random | Random as good | Eval (net, 95 % range) | Verdict |
|---|---|---|---|---|---|---|---|---|---|
| nvs (own exits) | 279 | 118 | 48 | +1.91 | -1.09 | -2.97 | 0.07 | +1.85 [-2.6, +6.5] (75 trades) | **FAIL**: evaluation CI lower bound > 0; validation expectancy agrees in sign (> 0); beats random entries (share as good < 0.05) |
| nvs entries + fixed exit | 279 | 118 | 30 | +3.37 | +0.37 | -1.80 | 0.07 | +2.44 [-4.1, +10.8] (75 trades) | **FAIL**: evaluation CI lower bound > 0; validation expectancy agrees in sign (> 0); beats random entries (share as good < 0.05) |
| nvs entries + swing exit | 69 | 51 | 43 | +4.85 | +1.85 | -2.21 | 0.11 | +12.70 [-6.6, +37.0] (21 trades) | **FAIL**: evaluation CI lower bound > 0; validation expectancy agrees in sign (> 0); at least 30 evaluation trades; beats random entries (share as good < 0.05) |
| nvs entries + trail exit | 69 | 51 | 46 | +5.62 | +2.62 | -2.04 | 0.06 | +12.63 [-6.6, +37.0] (21 trades) | **FAIL**: evaluation CI lower bound > 0; validation expectancy agrees in sign (> 0); at least 30 evaluation trades; beats random entries (share as good < 0.05) |
| balu zone held + fixed exit | 480 | 128 | 30 | +3.14 | +0.14 | -1.86 | 0.04 | +4.13 [-2.5, +12.3] (121 trades) | **FAIL**: evaluation CI lower bound > 0 |
| balu zone held + swing exit | 42 | 33 | 38 | +6.28 | +3.28 | -2.11 | 0.07 | +37.54 [+18.2, +58.9] (7 trades) | **NOT ENOUGH DATA**: too few evaluation trades (7 < 30) |
| balu zone held + trail exit | 42 | 33 | 38 | +4.63 | +1.63 | -1.98 | 0.13 | +35.56 [+15.4, +61.3] (7 trades) | **NOT ENOUGH DATA**: too few evaluation trades (7 < 30) |

## 5m

| Strategy | Trades | Days | Win % | Avg gross | Avg net | Random | Random as good | Eval (net, 95 % range) | Verdict |
|---|---|---|---|---|---|---|---|---|---|
| nvs (own exits) | 243 | 113 | 49 | -0.49 | -3.49 | -3.06 | 0.60 | -1.23 [-9.1, +7.6] (65 trades) | **FAIL**: evaluation CI lower bound > 0; validation expectancy agrees in sign (> 0); survives leave-one-session-out on evaluation; beats random entries (share as good < 0.05) |
| nvs entries + fixed exit | 243 | 113 | 26 | +0.39 | -2.61 | -2.12 | 0.61 | -1.75 [-7.7, +5.5] (65 trades) | **FAIL**: evaluation CI lower bound > 0; survives leave-one-session-out on evaluation; beats random entries (share as good < 0.05) |
| nvs entries + swing exit | 64 | 54 | 42 | +0.12 | -2.88 | -2.47 | 0.53 | +8.88 [-13.8, +31.0] (17 trades) | **FAIL**: evaluation CI lower bound > 0; at least 30 evaluation trades; beats random entries (share as good < 0.05) |
| nvs entries + trail exit | 64 | 54 | 42 | +0.22 | -2.78 | -2.30 | 0.55 | +10.10 [-13.2, +32.0] (17 trades) | **FAIL**: evaluation CI lower bound > 0; at least 30 evaluation trades; beats random entries (share as good < 0.05) |
| balu zone held + fixed exit | 301 | 119 | 22 | +0.00 | -3.00 | -2.54 | 0.64 | -2.56 [-9.7, +6.2] (65 trades) | **FAIL**: evaluation CI lower bound > 0; validation expectancy agrees in sign (> 0); survives leave-one-session-out on evaluation; beats random entries (share as good < 0.05) |
| balu zone held + swing exit | 43 | 37 | 42 | -0.52 | -3.52 | -2.43 | 0.57 | -10.27 [-31.5, +15.5] (7 trades) | **FAIL**: evaluation CI lower bound > 0; survives leave-one-session-out on evaluation; at least 30 evaluation trades; beats random entries (share as good < 0.05) |
| balu zone held + trail exit | 43 | 37 | 51 | +1.58 | -1.42 | -2.15 | 0.42 | -9.06 [-29.8, +14.0] (7 trades) | **FAIL**: evaluation CI lower bound > 0; survives leave-one-session-out on evaluation; at least 30 evaluation trades; beats random entries (share as good < 0.05) |


## What this means: NVS with RSI off vs on (written 2026-12-02)

NVS's own exits, 3 points cost (RSI-on numbers from the same command without `--nvs-params`):

| TF | RSI on: trades / avg net / random as good | RSI off: trades / avg net / random as good |
|---|---|---|
| 1m | 100 / -0.19 / 0.03 | 175 / +0.11 / **0.01** |
| 3m | 109 / -1.66 / 0.23 | 279 / -1.09 / 0.07 |
| 5m | 80 / +0.00 / 0.17 | 243 / -3.49 / 0.60 |

- Turning RSI off gives 2-3x more trades. On 5m the extra trades are worse than random; on 3m about the same.
- **1m without RSI is the most interesting result so far:** 175 trades on 86 days, +3.1 points before cost,
  and only 1 % of random strategies did as well, so the entries do pick direction better than chance. But
  the edge is about the size of the assumed 3-point cost: +0.1 after it, and the evaluation range
  (-3.7 to +4.6) still includes losing. With NVS's entries and the fixed 12-point stop: +0.3 after cost,
  also beats random (0.03), fails only on the evaluation range.
- Still no PASS. The open question is cost: on 1m a real option trade's spread and charges decide
  whether +3 points before cost is anything at all.

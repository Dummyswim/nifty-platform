# Strategy test: research.scalp_map (3m)

Data: 750 sessions of stored 1m bars, 2023-12-04 to 2026-12-21. Index points, one unit, flat round-trip cost 3 points per trade (an assumption, not measured). scalp_map's own entries and exits; R = net points / the signal's stop distance. Random = the same number of random trades per day, held as long.

**Price only** runs every session with no futures flow (candle colours from price when `proxy_colors` is on, else none). **Futures flow** runs only the 16 sessions with stored futures ticks (the engine runs over every session, so zones and the previous day are real; only trades on flow days count), so it cannot reach the 60-session rule yet.

Descriptive research, not advice: every setting is PROVISIONAL and nothing here has a proven edge. With this many rows, one can pass by chance.

| Set | Data | Sessions | Trades | Win % | Break-even win % | Avg net | Avg R | Profit factor | Random avg | Random as good | Tuning net | Held-out net | Max drawdown | Verdict |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| defaults | price only | 750 | 785 | 42 | 49 | -2.46 | -0.12 | 0.77 | -2.90 | 0.31 | -1089 | -845 | 2125 | **FAIL**: not profitable after cost |
| defaults | futures flow | 16 | 12 | 25 | 46 | -6.24 | -0.65 | 0.39 | -3.16 | 0.70 | -80 | +5 | 80 | **FAIL**: not profitable after cost |
| golden veto | price only | 750 | 449 | 41 | 48 | -2.39 | -0.16 | 0.77 | -2.98 | 0.30 | -648 | -427 | 1294 | **FAIL**: not profitable after cost |
| golden veto | futures flow | 16 | 9 | 33 | 46 | -3.82 | -0.43 | 0.59 | -3.23 | 0.51 | -51 | +17 | 56 | **FAIL**: not profitable after cost |
| score 3 | price only | 750 | 403 | 41 | 49 | -2.79 | -0.16 | 0.74 | -2.98 | 0.44 | -565 | -558 | 1205 | **FAIL**: not profitable after cost |
| score 3 | futures flow | 16 | 6 | 33 | 50 | -5.11 | -0.46 | 0.51 | -3.25 | 0.59 | -31 | +0 | 47 | **FAIL**: not profitable after cost |
| gti setups | price only | 750 | 878 | 42 | 49 | -2.59 | -0.14 | 0.76 | -2.97 | 0.34 | -1304 | -971 | 2566 | **FAIL**: not profitable after cost |
| gti setups | futures flow | 16 | 15 | 27 | 46 | -6.34 | -0.60 | 0.43 | -2.81 | 0.80 | -100 | +5 | 122 | **FAIL**: not profitable after cost |
| gti exits | price only | 750 | 808 | 47 | 55 | -2.34 | -0.15 | 0.71 | -2.98 | 0.17 | -1102 | -788 | 2028 | **FAIL**: not profitable after cost |
| gti exits | futures flow | 16 | 13 | 31 | 50 | -4.81 | -0.50 | 0.45 | -2.72 | 0.67 | -67 | +5 | 72 | **FAIL**: not profitable after cost |

Settings and trades per setup:

- **defaults**: `{}`
- **golden veto**: `{"golden_mode": "veto"}`
- **score 3**: `{"golden_mode": "score", "proxy_colors": true, "use_score": true}`
- **gti setups**: `{"proxy_colors": true, "setup_c09": true, "setup_first": true, "setup_trap2": true}`
- **gti exits**: `{"exit_stall": true, "exit_unstructured": true}`
- defaults (price only): reaction 785
- defaults (futures flow): reaction 12
- golden veto (price only): reaction 449
- golden veto (futures flow): reaction 9
- score 3 (price only): reaction 403
- score 3 (futures flow): reaction 6
- gti setups (price only): reaction 775, T-09 79, C-09 24
- gti setups (futures flow): reaction 12, T-09 3
- gti exits (price only): reaction 808
- gti exits (futures flow): reaction 13

Rules per row (yes / no, value):

- **defaults (price only)**: at least 60 sessions: yes (750); about 100 or more trades: yes (785); average R after cost >= +1.5R: no (-0.12R); clearly better than random (share as good < 0.05): no (0.31); profitable in the tuning period: no (-1089 pts); profitable in the held-out period: no (-845 pts); profit factor > 1.3: no (0.77); no single month makes all the profit: no (total -1934, best month +171)
- **defaults (futures flow)**: at least 60 sessions: no (16); about 100 or more trades: no (12); average R after cost >= +1.5R: no (-0.65R); clearly better than random (share as good < 0.05): no (0.70); profitable in the tuning period: no (-80 pts); profitable in the held-out period: yes (+5 pts); profit factor > 1.3: no (0.39); no single month makes all the profit: no (total -75, best month -24)
- **golden veto (price only)**: at least 60 sessions: yes (750); about 100 or more trades: yes (449); average R after cost >= +1.5R: no (-0.16R); clearly better than random (share as good < 0.05): no (0.30); profitable in the tuning period: no (-648 pts); profitable in the held-out period: no (-427 pts); profit factor > 1.3: no (0.77); no single month makes all the profit: no (total -1075, best month +220)
- **golden veto (futures flow)**: at least 60 sessions: no (16); about 100 or more trades: no (9); average R after cost >= +1.5R: no (-0.43R); clearly better than random (share as good < 0.05): no (0.51); profitable in the tuning period: no (-51 pts); profitable in the held-out period: yes (+17 pts); profit factor > 1.3: no (0.59); no single month makes all the profit: no (total -34, best month -9)
- **score 3 (price only)**: at least 60 sessions: yes (750); about 100 or more trades: yes (403); average R after cost >= +1.5R: no (-0.16R); clearly better than random (share as good < 0.05): no (0.44); profitable in the tuning period: no (-565 pts); profitable in the held-out period: no (-558 pts); profit factor > 1.3: no (0.74); no single month makes all the profit: no (total -1123, best month +206)
- **score 3 (futures flow)**: at least 60 sessions: no (16); about 100 or more trades: no (6); average R after cost >= +1.5R: no (-0.46R); clearly better than random (share as good < 0.05): no (0.59); profitable in the tuning period: no (-31 pts); profitable in the held-out period: no (+0 pts); profit factor > 1.3: no (0.51); no single month makes all the profit: no (total -31, best month -31)
- **gti setups (price only)**: at least 60 sessions: yes (750); about 100 or more trades: yes (878); average R after cost >= +1.5R: no (-0.14R); clearly better than random (share as good < 0.05): no (0.34); profitable in the tuning period: no (-1304 pts); profitable in the held-out period: no (-971 pts); profit factor > 1.3: no (0.76); no single month makes all the profit: no (total -2275, best month +177)
- **gti setups (futures flow)**: at least 60 sessions: no (16); about 100 or more trades: no (15); average R after cost >= +1.5R: no (-0.60R); clearly better than random (share as good < 0.05): no (0.80); profitable in the tuning period: no (-100 pts); profitable in the held-out period: yes (+5 pts); profit factor > 1.3: no (0.43); no single month makes all the profit: no (total -95, best month -24)
- **gti exits (price only)**: at least 60 sessions: yes (750); about 100 or more trades: yes (808); average R after cost >= +1.5R: no (-0.15R); clearly better than random (share as good < 0.05): no (0.17); profitable in the tuning period: no (-1102 pts); profitable in the held-out period: no (-788 pts); profit factor > 1.3: no (0.71); no single month makes all the profit: no (total -1890, best month +132)
- **gti exits (futures flow)**: at least 60 sessions: no (16); about 100 or more trades: no (13); average R after cost >= +1.5R: no (-0.50R); clearly better than random (share as good < 0.05): no (0.67); profitable in the tuning period: no (-67 pts); profitable in the held-out period: yes (+5 pts); profit factor > 1.3: no (0.45); no single month makes all the profit: no (total -63, best month -24)


## Reading (2026-12-21)

- Every row loses after the 3-point cost. No switch set turns scalp_map profitable, and none beats random entries clearly. The best "random as good" share is 0.17, with the GTI exits, which raise the win rate from 42 % to 47 % but still lose.
- The golden-line veto halves the trades (785 → 449) without improving the average (−2.39 vs −2.46 points).
- The score filter (3 confirmations) is slightly worse than no filter (−2.79).
- The new setups add 79 double-trap and 24 C-09 trades; with today's setup the average is −2.59. The first-candle setup (X-01/X-02) never fired: it needs cross-timeframe compression, the golden-line side and a coloured first candle on the same morning.
- Futures-flow rows: the engine runs over all 750 sessions (real previous days, warmed zones), and only trades on the 16 days with stored ticks count. That gives 6–15 trades per row, all losing: far too few to judge. They become meaningful once ~60 sessions of ticks are stored.
- Command: `nifty strategy-test --scalp-map --set "golden veto:golden_mode=veto" --set "score 3:use_score=true,golden_mode=score,proxy_colors=true" --set "gti setups:setup_c09=true,setup_trap2=true,setup_first=true,proxy_colors=true" --set "gti exits:exit_unstructured=true,exit_stall=true"`.

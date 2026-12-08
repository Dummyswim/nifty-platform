# Ladder zones as a filter on NVS / Balu trades: NIFTY 50

Data: 113 sessions, 2026-06-23 to 2026-12-04; only sessions with a daily ladder count (the first ~20 warm up the ATR). Index points, 3 pts cost per trade. Trades are the strategy test's own (same entries and exits); the filter only removes some.

- **at zone**: keep a long only if the signal bar or one of the 2 before it touched a Demand / Demand Target zone (shorts: Supply / Supply Target).
- **not into zone**: drop a long whose signal close is inside a Supply / Supply Target zone or less than one Supply Zone width below it (shorts mirrored).
- **Random subset**: share of 2,000 random subsets of the same size whose average is at least as good (below 0.05 = the filter beats chance). **LIFT** also needs the held-out last quarter of sessions to improve and >= 30 kept trades.

**42 filter tests were run**: about 2 can show a LIFT by chance alone.

## 3m

| Strategy | Filter | Trades all / kept | Avg net all | Avg net kept | Lift | Random subset | Held-out all / kept | Win % kept | Result |
|---|---|---|---|---|---|---|---|---|---|
| nvs (own exits) | at zone | 81 / 21 | -1.10 | -4.33 | -3.23 | 0.82 | +2.88 / -0.68 | 43 | **NOT ENOUGH DATA** |
| nvs (own exits) | not into zone | 81 / 59 | -1.10 | -1.98 | -0.88 | 0.76 | +2.88 / +3.67 | 47 | **NO LIFT** |
| nvs entries + fixed exit | at zone | 81 / 21 | +1.46 | +4.67 | +3.21 | 0.28 | +4.18 / +20.91 | 29 | **NOT ENOUGH DATA** |
| nvs entries + fixed exit | not into zone | 81 / 59 | +1.46 | +0.15 | -1.31 | 0.74 | +4.18 / +9.04 | 32 | **NO LIFT** |
| nvs entries + swing exit | at zone | 12 / 1 | +0.30 | -34.64 | -34.94 | 1.00 | +38.93 / n/a | 0 | **NOT ENOUGH DATA** |
| nvs entries + swing exit | not into zone | 12 / 9 | +0.30 | +1.33 | +1.04 | 0.39 | +38.93 / +50.00 | 44 | **NOT ENOUGH DATA** |
| nvs entries + trail exit | at zone | 12 / 1 | +0.18 | -34.64 | -34.82 | 1.00 | +38.46 / n/a | 0 | **NOT ENOUGH DATA** |
| nvs entries + trail exit | not into zone | 12 / 9 | +0.18 | +1.18 | +1.00 | 0.39 | +38.46 / +49.29 | 44 | **NOT ENOUGH DATA** |
| balu zone held + fixed exit | at zone | 426 / 110 | +0.17 | +1.60 | +1.43 | 0.26 | +2.50 / +6.26 | 28 | **NO LIFT** |
| balu zone held + fixed exit | not into zone | 426 / 300 | +0.17 | -0.70 | -0.87 | 0.82 | +2.50 / +1.67 | 27 | **NO LIFT** |
| balu zone held + swing exit | at zone | 35 / 7 | +5.29 | +33.06 | +27.77 | 0.00 | +22.08 / +23.90 | 86 | **NOT ENOUGH DATA** |
| balu zone held + swing exit | not into zone | 35 / 26 | +5.29 | +7.12 | +1.83 | 0.28 | +22.08 / +22.14 | 46 | **NOT ENOUGH DATA** |
| balu zone held + trail exit | at zone | 35 / 7 | +3.31 | +23.34 | +20.03 | 0.03 | +16.82 / +9.15 | 86 | **NOT ENOUGH DATA** |
| balu zone held + trail exit | not into zone | 35 / 26 | +3.31 | +4.46 | +1.15 | 0.38 | +16.82 / +16.01 | 46 | **NOT ENOUGH DATA** |

## 5m

| Strategy | Filter | Trades all / kept | Avg net all | Avg net kept | Lift | Random subset | Held-out all / kept | Win % kept | Result |
|---|---|---|---|---|---|---|---|---|---|
| nvs (own exits) | at zone | 61 / 15 | +2.60 | +2.22 | -0.38 | 0.50 | +3.30 / +13.76 | 40 | **NOT ENOUGH DATA** |
| nvs (own exits) | not into zone | 61 / 43 | +2.60 | +2.38 | -0.22 | 0.54 | +3.30 / +5.52 | 53 | **NO LIFT** |
| nvs entries + fixed exit | at zone | 61 / 15 | +0.33 | +0.40 | +0.07 | 0.51 | -2.85 / -4.51 | 27 | **NOT ENOUGH DATA** |
| nvs entries + fixed exit | not into zone | 61 / 43 | +0.33 | +1.80 | +1.48 | 0.25 | -2.85 / -3.46 | 33 | **NO LIFT** |
| nvs entries + swing exit | at zone | 8 / 0 | +9.80 | n/a | n/a | n/a | +13.47 / n/a | n/a | **NOT ENOUGH DATA** |
| nvs entries + swing exit | not into zone | 8 / 5 | +9.80 | +6.74 | -3.06 | 0.69 | +13.47 / -3.60 | 60 | **NOT ENOUGH DATA** |
| nvs entries + trail exit | at zone | 8 / 0 | +8.89 | n/a | n/a | n/a | +11.05 / n/a | n/a | **NOT ENOUGH DATA** |
| nvs entries + trail exit | not into zone | 8 / 5 | +8.89 | +5.84 | -3.05 | 0.67 | +11.05 / -5.86 | 60 | **NOT ENOUGH DATA** |
| balu zone held + fixed exit | at zone | 243 / 53 | -2.62 | -2.94 | -0.32 | 0.50 | -3.08 / -8.48 | 23 | **NO LIFT** |
| balu zone held + fixed exit | not into zone | 243 / 142 | -2.62 | -2.13 | +0.50 | 0.37 | -3.08 / -9.49 | 25 | **NO LIFT** |
| balu zone held + swing exit | at zone | 32 / 6 | -2.63 | -2.82 | -0.20 | 0.49 | -18.34 / n/a | 67 | **NOT ENOUGH DATA** |
| balu zone held + swing exit | not into zone | 32 / 20 | -2.63 | -9.31 | -6.69 | 0.94 | -18.34 / -43.32 | 50 | **NOT ENOUGH DATA** |
| balu zone held + trail exit | at zone | 32 / 6 | -0.61 | +7.25 | +7.86 | 0.25 | -21.12 / n/a | 83 | **NOT ENOUGH DATA** |
| balu zone held + trail exit | not into zone | 32 / 20 | -0.61 | -5.82 | -5.21 | 0.88 | -21.12 / -43.32 | 55 | **NOT ENOUGH DATA** |

## 15m

| Strategy | Filter | Trades all / kept | Avg net all | Avg net kept | Lift | Random subset | Held-out all / kept | Win % kept | Result |
|---|---|---|---|---|---|---|---|---|---|
| nvs (own exits) | at zone | 42 / 10 | -6.00 | -12.48 | -6.47 | 0.71 | +0.20 / -9.79 | 40 | **NOT ENOUGH DATA** |
| nvs (own exits) | not into zone | 42 / 19 | -6.00 | +10.13 | +16.14 | 0.01 | +0.20 / +43.40 | 53 | **NOT ENOUGH DATA** |
| nvs entries + fixed exit | at zone | 42 / 10 | -2.50 | -7.69 | -5.19 | 0.61 | -5.58 / -15.00 | 20 | **NOT ENOUGH DATA** |
| nvs entries + fixed exit | not into zone | 42 / 19 | -2.50 | +8.17 | +10.67 | 0.07 | -5.58 / +5.41 | 26 | **NOT ENOUGH DATA** |
| nvs entries + swing exit | at zone | 8 / 1 | +30.51 | +38.30 | +7.79 | 0.38 | -64.64 / n/a | 100 | **NOT ENOUGH DATA** |
| nvs entries + swing exit | not into zone | 8 / 3 | +30.51 | +80.23 | +49.72 | 0.13 | -64.64 / n/a | 100 | **NOT ENOUGH DATA** |
| nvs entries + trail exit | at zone | 8 / 1 | +30.51 | +38.30 | +7.79 | 0.38 | -64.64 / n/a | 100 | **NOT ENOUGH DATA** |
| nvs entries + trail exit | not into zone | 8 / 3 | +30.51 | +80.23 | +49.72 | 0.13 | -64.64 / n/a | 100 | **NOT ENOUGH DATA** |
| balu zone held + fixed exit | at zone | 99 / 32 | +1.97 | -0.67 | -2.64 | 0.68 | -0.47 / -10.16 | 16 | **NO LIFT** |
| balu zone held + fixed exit | not into zone | 99 / 68 | +1.97 | +0.99 | -0.98 | 0.67 | -0.47 / -5.79 | 21 | **NO LIFT** |
| balu zone held + swing exit | at zone | 13 / 3 | +8.84 | +6.45 | -2.39 | 0.49 | +44.75 / n/a | 67 | **NOT ENOUGH DATA** |
| balu zone held + swing exit | not into zone | 13 / 7 | +8.84 | +29.34 | +20.51 | 0.07 | +44.75 / +44.75 | 71 | **NOT ENOUGH DATA** |
| balu zone held + trail exit | at zone | 13 / 3 | +11.40 | +5.36 | -6.04 | 0.52 | +44.75 / n/a | 67 | **NOT ENOUGH DATA** |
| balu zone held + trail exit | not into zone | 13 / 7 | +11.40 | +24.26 | +12.85 | 0.22 | +44.75 / +44.75 | 71 | **NOT ENOUGH DATA** |


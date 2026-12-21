# Strategy test: research.ghost_map (3m)

Data: 750 sessions of stored 1m bars, 2023-12-04 to 2026-12-21. Index points, one unit, flat round-trip cost 3 points per trade (an assumption, not measured). Ghost Map's own entries (stop orders on 1m bars) and exits; R = net points / the stop distance. Random = the same number of random trades per day, held as long.

**Price only** runs every session with no futures flow: every candle colour is the OHLC proxy, so every trade is tagged `proxy`. **Futures flow** runs every session with the stored futures ticks and judges only the 16 sessions that have them (real colours), so it cannot reach the 60-session rule yet.

Descriptive research, not advice: every setting is PROVISIONAL and nothing here has a proven edge. With this many rows, one can pass by chance.

| Run | Data | Sessions | Trades | Win % | Break-even win % | Avg net | Avg R | Profit factor | Random avg | Random as good | Tuning net | Held-out net | Max drawdown | Verdict |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| defaults | price only | 750 | 15 | 80 | 37 | +9.77 | +0.63 | 6.80 | -3.20 | 0.00 | +106 | +41 | 22 | **EDGE NOT ESTABLISHED**: too few sessions/trades |
| defaults | futures flow | 16 | 0 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | +0 | +0 | 0 | **FAIL**: no trades |
| each setup | price only | 750 | 15 | 80 | 37 | +9.77 | +0.63 | 6.80 | -3.20 | 0.00 | +106 | +41 | 22 | **EDGE NOT ESTABLISHED**: too few sessions/trades |
| each setup | futures flow | 16 | 0 | n/a | n/a | n/a | n/a | n/a | n/a | n/a | +0 | +0 | 0 | **FAIL**: no trades |

Per setup (each setup run):

| Setup | Run | Data | Sessions | Trades | Win % | Break-even win % | Avg net | Avg R | Profit factor | Random avg | Random as good | Tuning net | Held-out net | Max drawdown | Verdict |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| C-08 | each setup | price only | 750 | 3 | 67 | 3 | +14.42 | +0.62 | 56.81 | -2.25 | 0.04 | +43 | +0 | 1 | **EDGE NOT ESTABLISHED**: too few sessions/trades |
| T-01 | each setup | price only | 750 | 5 | 100 | n/a | +10.98 | +0.88 | inf | -2.49 | 0.06 | +14 | +41 | 0 | **EDGE NOT ESTABLISHED**: too few sessions/trades |
| T-02 | each setup | price only | 750 | 1 | 100 | n/a | +6.25 | +0.30 | inf | -3.80 | 0.23 | +6 | +0 | 0 | **EDGE NOT ESTABLISHED**: too few sessions/trades |
| X-05 | each setup | price only | 750 | 5 | 60 | 36 | +8.31 | +0.59 | 2.70 | -3.23 | 0.02 | +42 | +0 | 22 | **EDGE NOT ESTABLISHED**: too few sessions/trades |
| X-06 | each setup | price only | 750 | 1 | 100 | n/a | +0.65 | +0.04 | inf | -2.97 | 0.44 | +1 | +0 | 0 | **EDGE NOT ESTABLISHED**: too few sessions/trades |

Settings and trades per setup:

- **defaults**: `{}`
- **each setup**: `{"max_trades": 99, "one_side": false}`
- defaults (price only): T-01 5, X-05 5, C-08 3, T-02 1, X-06 1
- defaults (futures flow): no trades
- each setup (price only): T-01 5, X-05 5, C-08 3, T-02 1, X-06 1
- each setup (futures flow): no trades


## What this shows (2026-12-21)

- Command: `nifty strategy-test --symbol "NIFTY 50" --ghost-map` (cost 3 points, seed 7).
- At GTI's rules Ghost Map is very selective: 19,307 candidates over 750 sessions, 15 trades. 6,514 candidates fall inside 09:15–11:15; the three-confirmation rule (N-03) blocks most of them (alone for 1,088), then the stop caps (N-11), the golden-side veto (N-13) and trading against structure (N-06). Score among in-window candidates: 4 → 130, 3 → 777, 2 → 1,002, lower → the rest; most 3s and 4s fail another rule.
- The "each setup" run equals the defaults: with this few trades the one-side and two-trade rules never bind.
- 15 trades (all price only, proxy colours) look good on paper (80 % wins, +9.8 points a trade after cost, random twin as good 0 %), but 15 trades over three years cannot establish anything: verdict **EDGE NOT ESTABLISHED**. Five setups traded (T-01 5, X-05 5, C-08 3, T-02 1, X-06 1); the others never passed the gate.
- Futures flow: no trades on the 16 tick sessions.
- Next honest step: loosen one rule at a time with `--set` (e.g. `min_conf=2`, `golden_mode=score`) and see whether the edge survives the larger sample. Do not read the 15 trades as a result.

### Looser runs (same data, price only; `--set`)

| Set | Trades | Win % | Break-even win % | Avg net | Avg R | Verdict |
|---|---|---|---|---|---|---|
| defaults | 15 | 80 | 37 | +9.77 | +0.63 | EDGE NOT ESTABLISHED (too few) |
| `min_conf=2` | 41 | 63 | 58 | +1.37 | +0.12 | EDGE NOT ESTABLISHED (too few) |
| `golden_mode=score` | 126 | 44 | 61 | −4.43 | −0.27 | FAIL |
| `min_conf=2,golden_mode=score` | 386 | 47 | 61 | −3.33 | −0.20 | FAIL |

The edge shrinks as the sample grows, and it is gone once there are enough trades to judge: a sign the 15 default
trades are luck or a small pocket, not a method. The golden-side veto is doing real filtering; dropping it turns
the result negative. Most trades in the loose runs are C-08 (money-candle 50 % limit) and T-01 (3-flag).

# NIFTY research export: 1–4 Dec 2026

Source: dev database (`nifty_dev`), recorded from Kite. All times are **IST**. One row per **1-minute bar**, labelled by
the bar's start time (a row at 10:00 is the bar 10:00–10:01, known at 10:01).
Every per-minute value uses only data available up to the end of that minute (no lookahead).

Re-create the export: `cd backend && PYTHONPATH=src ../.venv/bin/python -I ../data/exports/nifty_2026-12-01_04/export_days.py <out dir>`

## Files

| File | What it is |
|---|---|
| `spot_1m.csv` | NIFTY 50 index 1m OHLC (an index has no volume) |
| `vix_1m.csv` | India VIX 1m OHLC |
| `futures_1m.csv` | NIFTY Dec future 1m OHLC + volume; `oi_last_tick_in_minute` = last OI seen in ticks that minute (blank = no tick carried OI) |
| `options_1m.csv` | Every recorded NIFTY option (nearest weekly expiry, ATM ± window): close, OI, **computed** IV (Black-Scholes from the 1m close, the spot close and the rate in Settings; blank when it fails, ~0.5 % of rows), plus the previous session's last close and OI (the baselines the app uses) |
| `flow_1m.csv` | C21 futures flow: buy / sell volume per minute (each trade signed by the C21 classifier), delta, imbalance = (buy − sell)/(buy + sell). C21 candle colours are not included (display output of `pine.flow_candles`) |
| `context_existing_1m.csv` | The Market context box exactly as the app computes it, two rows per minute: `rule=iv` (OI+IV) and `rule=oi` (Raw OI). Includes score (`w_day`, from yesterday's close), 15m score, bias, reason, alert level, VIX rank, ATM IVs and verdicts, gap/move/room, OI walls |
| `alerts_existing.csv` | The pop-ups the app would have shown (same rule as the web app: first state silent, then a pop-up on each change after a 5-minute cool-down) |
| `comparison_1m.csv` | Existing vs revised readings side by side, every minute (columns below) |
| `comparison_15m.md` | The same, every 15 minutes, as readable tables |

## `comparison_1m.csv` columns

- `gap_pts` = 09:15 open − previous official close. `gap_fill_pct_now` = share of the gap given back at this minute (100 = back at yesterday's close, >100 = beyond it, negative = moved further away). `gap_fill_pct_max` = most given back so far. Blank when |gap| < 20 pts.
- `or15_*` = 09:15–09:29 high/low (filled from 09:29). `or30_*` = 09:15–09:44 (from 09:44).
- `fut_session_vwap` = volume-weighted average of the Dec future since 09:15 (typical price × volume); `vwap_slope_15m_pts` = VWAP now − 15 minutes ago.
- `fut_oi_chg_since_open`, `fut_px_chg_since_open` = since the first minute with OI.
- `fut_buildup_15m` over the last 15 minutes: price up + OI up = long buildup, price down + OI up = short buildup, price up + OI down = short covering, price down + OI down = long unwinding. Counted only beyond 10 pts and 0.25 % of OI, else `flat`.
- `flow_imbalance_15m` = (buy − sell)/(buy + sell) over the last 15 minutes.
- Option scores, +1 = all put selling (UP), −1 = all call selling (DOWN):
  `oiiv_day_prevclose_base` (what the box shows), `oiiv_roll15` (last 15 min), `oiiv_day_0915_base` (same rule, baseline = today's first tick),
  `rawoi_day_prevclose_base`, `rawoi_roll15`, `rawoi_day_0915_base`.
- `chk_*` = −1/0/+1 checks: spot vs previous close (±5 pts band), spot vs the 15m opening range, future vs its VWAP (±3 pts band).
- `price_trend` = Bullish if the checks sum ≥ 2, Bearish if ≤ −2, else Neutral.
- `options_lean_existing` = OI+IV day score beyond ±0.5 (the app's cut-off).
- `futures_15m` = direction of `fut_buildup_15m` (long buildup / short covering = Bullish; short buildup / long unwinding = Bearish).
- `final_signal`: Neutral price → stand aside; options against price and futures not with price → Conflict; options against but futures with price → price direction "(options disagree, futures agree)"; otherwise price direction, noting whether futures agree.

## Caveats

- **The revised rules are untested ideas, not signals.** On the 100 sessions before 30 Nov the price-trend label was right 53–58 % of the time over the next 30–60 minutes (a few points), and changed about 12 times a day. The option and futures parts cannot be tested before about 60 sessions are recorded (~Mar 2027).
- Thresholds (5 pts, 3 pts, 10 pts, 0.25 %, 20 pts) were chosen by hand, after looking at 3 Dec.
- Only the Dec future is recorded on these days (next-month recording started later), so the volume roll never switches here.
- Option IV is computed, not supplied by the exchange. OI on Kite updates in steps, not every tick.

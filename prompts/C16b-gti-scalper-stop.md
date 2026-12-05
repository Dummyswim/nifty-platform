# C16b – GTI ladder: scalper-stop variants (follow-up to C16)

> For Claude in VS Code on `main2` (`/home/balaji/projects/sunrise/nifty-platform-dev`). Follow `AGENTS.md`. Save as `prompts/C16b-gti-scalper-stop.md`.
> **Extend** the existing ladder engine and `nifty strategy-test --ladder`. Don't create a parallel implementation. Commit locally as `C16b: …`, never push.

## Why
C16 found every variant near 0R. The main driver: the zone-close stop exits at the next bar's open after a 3m close beyond the zone, so
**losers average about −1.5R** while winners net about +1.5R. The founder trades as a scalper with a **tight candle stop** (the trigger candle's own
high or low), a 1:1.7 target, and roughly 80 Nifty points "zone to zone". C16b tests that execution on the same first-touch entries.
This is the **last GTI test** before the candle (volume-delta) data exists. If it fails, GTI stays display-only.

## Unchanged from C16
Zone ladder (D zones, Wilder ATR(20), open anchor), first-touch rule (each zone trades at most once per day), entry at the **next bar's open**
after the signal bar closes, flat by the last bar of the session, **3-point round-trip cost**, the same random-entry twin, the dev/held-out split, and the month table.

## New dimensions (full grid; report one row each)
| Dimension | Values |
|---|---|
| Timeframe | `1m`, `3m` |
| Trigger | **T1 touch**: the bar's low ≤ Demand top (long) / the bar's high ≥ Supply bottom (short). **T2 rejection**: touch **and** the same bar closes back **inside or beyond** the zone in the trade direction (long: close ≥ Demand bottom and close > open; short: mirror) |
| Stop | **S1 candle stop**: long = trigger bar low − buffer; short = trigger bar high + buffer. Buffer `stop_buf_pts`, default **2.0** (also run 1.0 and 0.5×ATR(14) of the chart TF, as a sensitivity check only) |
| Target | **R1**: entry + 1.7R. **R2**: min(entry + 80 pts, next zone) for longs (next zone = the next ladder edge in the trade direction: Demand → day open A → Supply bottom; Demand Target → Demand bottom), mirrored for shorts |
| Zones | `inner` (Supply/Demand) and `all` (inner + Targets) |

R = entry − stop (long), measured from the **actual fill price** (the next bar's open), not the trigger close.

Fill and exit mechanics (no lookahead; use `execution/barriers.step_bar`):
- The stop and target are resting orders from the bar after entry. If a bar hits both, assume **the stop first** (conservative).
- If the next bar **gaps** through the stop, fill at that bar's open (a real overshoot. Report the overshoot so it's visible).
- **Skip** the trade if R < 3 pts (cost would dominate) or R > 1.0 × ATR(14) of the chart TF (no tightening to fit). Log the skip counts.

## Report (append to `ladder-strategy-test.md`, one table per timeframe)
Columns: version, trades, skipped, win %, break-even win % (net of cost and actual average win/loss), avg net pts, **avg R net**, avg loser R
(to confirm the stop now costs about −1R), avg winner R, profit factor, max DD pts, longest losing streak, beat-random (yes/no, p), dev and held-out
avg net, verdict.

## Pass rule (all of these must hold, same as C16)
- ≥ 60 sessions and **≥ ~100 trades** for that version;
- **avg R ≥ +1.5R after the 3-pt cost**;
- better than the random-entry twin;
- profitable in **both** the dev and held-out periods;
- **profit factor > 1.3**.

Also flag multiple-testing: the grid has 2 TF × 2 triggers × 2 targets × 2 zone sets = 16 main rows (plus the buffer sensitivity rows). State how many
passes chance alone would give (about 5 % of rows), and treat a single marginal pass as **not** a pass unless its neighbours (same row on the other TF,
or the other buffer) are also positive.

## Tests
1. A synthetic long: touch Demand, trigger low 22,480, buffer 2 → stop 22,478. The next bar opens 22,486 → R = 8. A 1.7R target sits at 22,499.6. A bar that reaches 22,500 gives +1.7R gross, minus 3 pts.
2. A same-bar stop and target gives a stop.
3. A gap through the stop fills at the open, and the overshoot is recorded.
4. A second touch of the same zone the same day gives no trade.
5. T2 rejects a touch whose bar closes below the Demand bottom.
6. The R2 target picks the 80-pt cap when the next zone is further away, and the next zone when it is nearer.

## Acceptance
`make check` green; the new CLI flags (`--stop candle --buf 2 --target r1|r2 --trigger touch|reject --tf 1m|3m`) are documented in `docs/STATE.md`; the report is written;
the verdict line states clearly whether GTI goes back to display-only.

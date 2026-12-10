# TODO / ideas to revisit

## DB storage cleanup (measured 2026-12-07, revisit before ~Mar 2027)
Two databases on the same 334 GB disk (244 GB free): `nifty` (main) 8.8 GB, `nifty_dev` (main2, the research
DB used by `nifty-lab`) 11 GB. In `nifty_dev`: `plot_points` 5.4 GB + `overlay_elements` 1.3 GB (engine chart
output), `ticks` 4.3 GB (Timescale hypertable, ~3.2 M rows ≈ 0.5 GB per session), `bars` 0.2 GB, `tick_depth`
empty until the first session after main2 `c58b456`. Expected growth with depth ≈ 1–1.5 GB/session for
`nifty_dev`, plus whatever main records: the disk fills in ≈ 135–185 sessions (Jun–Aug 2027), the same time
`nifty-lab` needs ~110 recorded sessions for its Gate D. Measure `tick_depth` per session first.

Already in place (not an option any more): Timescale compression on `ticks` (migration 0007) and `tick_depth`
(migration 0011), segment by `instrument_id`, policy `compress_after` 7 days, run every 12 h. Checked 2026-12-09 on
both DBs: policies succeed with 0 failures, 4 of 10 `ticks` chunks already compressed. Measured sizes above are
mostly the uncompressed last 7 days; re-measure growth once the depth chunks start compressing (~2026-12-16).

Options (not exclusive):
1. **Stop tick recording on main (`nifty`)** if main is kept only for charts: `nifty_dev` already records a
   superset (248 contracts per side vs 93, plus depth). Halves growth.
2. **Clear engine chart output** in `nifty_dev` (`plot_points`, `overlay_elements`, ~6.6 GB): regenerable,
   not used by `nifty-lab`; only if main2's charts are not needed.
3. **Retention** on `tick_depth` (e.g. drop chunks older than N months) once the lab has snapshotted them —
   only after the Gate C depth test (~Apr 2027) has its data.

## Option data the indicators could use (from the multi-pane work, 2026-11-25)
Options carry data the NIFTY index does not. Each item needs its own design before use.
- **Real volume:** used automatically on option panes (engines honour `volume_kind`). Revisit whether the
  index engines should take volume from the ATM options instead of the front-month future proxy.
- **Open interest (OI):** stored per tick (`ticks.oi`) and served by `/options/contract-bars` (`oi`).
  Ideas: OI change vs price (long build-up / short covering), OI overlay pane under option charts,
  call-vs-put OI shift around ATM as a flow signal for the index.
- **Bid/ask and depth quantities:** stored per tick (`bid, ask, bid_qty, ask_qty`). Ideas: spread as a
  liquidity filter for signals, bid/ask quantity imbalance as an order-flow proxy (the index has none).
- **Implied volatility / Greeks:** computed in `nifty.options.bs` (needs `options.r` set). Ideas: IV
  regime as a filter, IV crush around events, delta-adjusted option signals.
- **Put/call relationships:** CE vs PE premium divergence at the same strike as a confirmation of index
  direction.

- **Market context panel follow-ups** (spec 2026-11-27): score the bias with the research engine once
  enough sessions are recorded; SENSEX via the underlyings registry (India VIX labelled `proxy`); a params
  UI for prefs key `context` (thresholds are editable only via the pref today).

- **More underlyings** (BANKNIFTY, FINNIFTY …): one registry entry each in `nifty/underlyings.py` (+ prefs key, research defaults, tick from data).
- **Market context for SENSEX**: via the registry, India VIX labelled `proxy`.

## Known limitations
- Collector provisional-bar throttle (250 ms) is shared by all instruments, so option forming candles may
  refresh less smoothly than the index (`collector/service.py:166`).
- Option panes show only collector-recorded data; historical option candles from Kite are a later step.

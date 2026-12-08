# C21b – Volume roll for the display engines (user choice "middle")

> Commit locally as `C21b: …`, never push. NVS must stay byte-identical.

- Collector also records next month's NIFTY future (FULL mode, same tick fields, no engines).
- `pine.fut_vwap` and `pine.flow_candles`: param `fut_roll` = `volume` (default: switch to next month once it traded
  more than the current month on the previous session) or `nearest`.
- NVS (and every engine without `fut_roll`) stays on the nearest-expiry contract; the loader never auto-picks next month for it.
- Tests for the roll per engine; NVS byte-identical comparison and NVS tests re-run; docs note that nothing changes until next-month data exists.

# C20 – Futures VWAP / MVWAP (display only)

> For Claude on `main2`. Follow `AGENTS.md`. Commit locally as `C20: …`, never push. Approved by the user (display only).
> **Do not change NVS logic, parameters or outputs.** Check NVS's VWAP/trades are unchanged before committing.

## Step 0 – check the Kite collector (report, then continue)
Does it subscribe the NIFTY future in FULL mode and store, per tick, last price, cumulative `volume_traded`, last traded qty,
best bid/ask and total buy/sell qty? Which future, what roll rule, and how is futures 1m volume stored and since when?
If depth or quantities are missing, store them going forward (alembic migration, minimal change).

## Engine `pine.fut_vwap`
- Session VWAP of the index chart: each 1m bar's hlc3 weighted by the **same minute's** NIFTY futures volume
  (`ctx.proxy_volume`). A minute without futures volume is left out; a session without any falls back to TWAP,
  drawn as its own plot `twap` (labelled, never shown as VWAP).
- MVWAP = SMA(`mvwap_len`=50) of the plotted VWAP/TWAP.
- Contract: the existing rule of `nifty.db.fut_volume` (busiest stored monthly NIFTY future of the session).
- Shared helper `pinekit.SessionVwap`; NVS keeps its own inline VWAP (no NVS change).
- Plots `vwap` / `twap` (step), `mvwap` (line); UI toggles `show_vwap`, `show_mvwap`, `show_panel`.

## Acceptance
`make check` green; `make test T=tests/unit/engines/fut_vwap`; NVS plots/trades/events identical before and after on stored data.

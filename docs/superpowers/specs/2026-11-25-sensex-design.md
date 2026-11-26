# Sensex alongside NIFTY — design

Branch `feature/sensex-multiview` (worktree `nifty-platform-dev`, DB `nifty_dev`, ports 8001/8081).
Second of three pieces: panes (merged) → **Sensex** → UI refresh. Merge to `main` only after the user
has tested it on 8081 and says so.

## Intent
The user trades both NIFTY and SENSEX and wants SENSEX to get everything NIFTY has: index chart with
indicators (History and Live, every timeframe), 6 months of 1m history from Kite, live recording of its
option contracts, options page / pane picker, backtests and research. One app, so NIFTY and SENSEX
panes can sit side by side in one window.

## Goals
- A small registry of underlyings; NIFTY and SENSEX are its two entries. Everything that assumed NIFTY
  takes an underlying instead.
- Instrument master keeps BSE index rows and BFO SENSEX futures/options (as it keeps NSE + NFO NIFTY).
- Collector: for each underlying, the index feed with all live engines, the front-month future feed,
  and the ATM ± window option recording.
- Options API, Options page and the pane option picker take an underlying.
- Settings: backfill and kite-smoke per underlying. CLI defaults stay NIFTY.
- Backtests / research: SENSEX selectable as the symbol (they already take a symbol).

## Non-goals
- Historical option candles from Kite (later; recorded-only stays).
- Wiring futures volume into engines (it is not wired for NIFTY either: `proxy_volume_1m` is never
  passed; engines use their no-volume fallbacks). SENSEX behaves the same.
- Other indices (BANKNIFTY, FINNIFTY …): the registry makes them a one-line addition later, not now.
- UI restyle (third piece).

## Anti-goals
- Any change in NIFTY behaviour: with SENSEX data absent, the app must behave exactly as `main`.
- Mixing data across underlyings (a SENSEX option recorded against NIFTY spot, a NIFTY expiry offered
  under SENSEX, etc.).
- Invented facts: SENSEX tick size, lot size, strike step, expiries and holidays come from the Kite
  master or the user (AGENTS.md hard rule).

## Facts (verified 2026-11-25 against the stored Kite master in `nifty_dev`)
- Index: exchange `BSE`, segment `INDICES`, tradingsymbol `SENSEX`, tick_size listed as 0 (like NIFTY 50:
  needs a user-provided tick, `cli set-tick-size`).
- Derivatives: exchange `BFO`, `name = SENSEX`; 3 futures (`BFO-FUT`, lot 20, tick 0.05) and 2,098 CE +
  2,098 PE (`BFO-OPT`), 19 expiries (weekly + monthly).
- User confirmed the Kite subscription serves BSE/BFO (historical and live).
- NVS and Balu params are ATR / bps relative (scale-free). The research engine uses absolute points
  (`target_pts` 10, `stop_pts` 12, `cost_pts`), sized for NIFTY.
- One trading calendar (`data/calendar.yml`) is used for every instrument.

## Approaches considered
- **A. One app, multi-underlying (chosen by the user).** Registry + parameterise the NIFTY-specific code
  paths. Panes can mix NIFTY and SENSEX; one Kite login, one collector, one DB.
- B. A separate Sensex copy in its own directory/port: zero risk to NIFTY but every fix twice, no mixed
  panes, two collectors on one Kite login (unverified token/connection behaviour).
- C. Same code, one underlying per running instance (config): less duplication than B, same
  no-mixed-panes problem.

## Design (decided)
**Registry** `nifty/underlyings.py`:
`Underlying(name, index_symbol, index_exchange, deriv_exchange)`; `UNDERLYINGS = {"NIFTY": ("NIFTY 50",
"NSE", "NFO"), "SENSEX": ("SENSEX", "BSE", "BFO")}`; `DEFAULT = "NIFTY"`. Served at
`GET /api/v1/underlyings` so the web lists them without hardcoding.

**Instrument master** (`marketdata/kite/master.py`): keep `INDICES` rows of every registry index exchange
(NSE, BSE) and `FUT/CE/PE` rows whose `(exchange, name)` matches a registry entry; `underlying` = the
registry name. `nifty_index()` / `front_month_future()` become `index_of(ins, u)` /
`front_month_future(ins, today, u)`; old names kept as NIFTY wrappers only if callers remain.

**Collector** (`collector/kite_run.py`): loop over the registry: index feed (all enabled engines, all
live timeframes, as today), front-month future feed, and its own `WindowPlanner` re-centred on that
index's spot. A missing underlying in the master (e.g. never refreshed) is logged and skipped, never
fatal for the other. One WebSocket (token count ≈ 2 × (1 + 1 + window) ≪ 3,000).

**Options** (`db/options.py`, `api/options_routes.py`): `spot(conn, underlying)` uses the registry's
index symbol; `expiries` / `chain` / `contract-bars` already take `underlying` and keep defaulting to
NIFTY. Options page and the pane `OptionPicker` get an underlying selector (default NIFTY; the picker
defaults to the underlying of the active pane's index when known). Contract labels already use
`ChainOut.underlying`.

**Settings / CLI:** Settings backfill gets an underlying select (sends that index symbol); kite-smoke
checks each registry index. CLI keeps `--symbol` defaults (NIFTY 50) and gains nothing new except
`set-tick-size --instrument kite:BSE:SENSEX`.

**Data bootstrap (dev DB first):** refresh instruments, set the SENSEX index tick, backfill 6 months of
SENSEX 1m (same window as NIFTY: 2026-05-25 → today).

**Backtests / research:** no code change expected beyond the symbol list; they already take `symbol`.

## Calls made by Claude (user may override)
- Option prefs (`options.window_steps`, `options.record_kinds`, `options.max_stale_s`, `options.r`,
  strike-type offsets) stay global and apply to both underlyings; offsets are in strike *steps*, so they
  scale (SENSEX step is derived from its own chain).
- The chart symbol list shows every stored BSE index, exactly as it shows every NSE index today.
- The collector records both underlyings by default; no new switch (the existing `options.record = false`
  still turns option recording off for both).

## Left to the builder
- Exact function names beyond the registry; how the collector loop is factored.
- Tests: master parsing (BSE/BFO rows kept, other BSE indices kept like NSE, underlying tagged),
  per-underlying spot / chain isolation (a SENSEX chain never uses NIFTY spot), collector setup with one
  underlying missing, API `/underlyings`. `make check` + `make e2e` green; NIFTY e2e unchanged.
- Manual on 8081 by the user: SENSEX chart + indicators, SENSEX option pane, Options page, live session.

## Open (the user's)
- SENSEX index tick size (Kite lists 0).
- Research engine point params for SENSEX (see Facts).
- BSE holidays: assumed identical to the shared NSE calendar.

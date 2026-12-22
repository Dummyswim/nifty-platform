# Ghost Map Phase 3 step 2: heavyweight stock data and X-10

**Status:** draft for the user's approval, 2026-12-21. Follows step 1 (GM-3a, OI / IV / calendar).
**User decisions:** step 2 = (1) collect heavyweight stock data and (2) rule X-10. **H-01 (heavyweight
breadth agreement, our own hypothesis) is NOT built** (user, 2026-12-21). Stocks: **top 5 plus TCS**.

## Intent

The GTI course teaches X-10: "whenever TCS comes to its weekly resistance while Nifty is at its own
resistance, Nifty falls" (DT 02:54, 03:38; he claims 70–80 % over 3 years). We cannot test or show
that today because no stock data is recorded. This step records six heavyweight NIFTY 50 stocks and adds
X-10 to Ghost Map, switched off, so the strategy test can check the claim on our own data.

## Goals

1. **Stock data:** the six stocks' 1-minute bars (price and volume) stored like any other instrument:
   - recorded live by the collector from now on;
   - about three years of history downloaded once, so X-10 can be tested over the same sessions as the
     index (about 750).
2. **X-10 in `research.ghost_map`**, behind a switch that is off by default, with a panel row and a
   strategy-test row.

## Non-goals

- H-01, breadth scores, any index weights. X-10 needs no weights, so none are stored or guessed.
- Changing Ghost Map volume / VWAP (they stay on futures volume).
- Charts, engines or a UI for the stocks themselves (they may appear in the existing instrument picker as
  a side effect; no web changes).
- Live X-10 on the chart (see Constraints).

## Anti-goals

- Inventing data: no made-up weights, prices or membership dates. The stock list is our choice, labelled
  as such, not an NSE fact.
- Any write or order call to Kite (D19). The collector stays read-only.
- A collector crash or slowdown because of the stocks: a stock feed that fails must not take down the
  index, futures or options feeds.
- Edge claims. X-10's result is reported as data; the course's 70–80 % is his claim.

## Constraints

- Kite is the only provider (D01). Stocks are NSE cash-market rows of the Kite instrument master
  (`exchange NSE`, `instrument_type EQ`, already allowed by the Instrument contract).
- No lookahead: a chart bar sees only stock minutes inside its own `[start, end)`.
- Default Ghost Map runs must not pay for loading stock data (same pattern as `needs_fut_oi`).
- Golden test `ghost_golden_1b.json` stays green and untouched; defaults unchanged.
- No new dependencies. Shared code touched (user approved by approving this design): instrument master
  parsing, collector feed list, engine context / runner, CLI / worker run call sites, `.env.example`.
- Memory: three years of minute bars for six stocks is about 1.7 M rows; the engine must not hold all of
  them as Python objects at once (load them aggregated to the run's chart bars, or per session).

## Approaches considered

1. **Record stocks like India VIX** (chosen): the collector already records VIX as a side feed (1m bars
   only, gap refill after reconnects, no engines). The six stocks follow the same path; history via
   the existing `kite-backfill`. Smallest change, reuses tested code.
2. **Daily candles only, fetched on demand:** X-10's weekly zones only need daily bars, but "the stock is
   at its zone now" needs intraday prices, and the user asked for minute data with volume. Rejected.
3. **A separate stock collector process:** isolation, but a second Kite connection and duplicated
   reconnect / storage code. Rejected: the VIX pattern already isolates a side feed.

## Design

### Part 1: stock data

- **Setting:** `HEAVYWEIGHTS` in `Settings` (comma list, default
  `HDFCBANK,ICICIBANK,RELIANCE,INFY,BHARTIARTL,TCS`), documented in `.env.example` as "our pick: top 5 by
  index weight (estimate) plus TCS, the course's X-10 example; edit to change".
- **Instrument master:** `parse_master` also keeps `NSE` / `EQ` rows whose tradingsymbol is in
  `HEAVYWEIGHTS` (`instrument_type "EQ"`, `underlying None`). Other equities stay only in the raw dump.
- **Collector:** after the VIX feed, add one feed per heavyweight found in the master, as VIX: FULL mode
  (for volume), 1m bars only (no tick rows), gap backfill on reconnect, no engines. A heavyweight missing from the master is logged and
  skipped, never fatal.
- **History:** run the existing `kite-backfill --symbol <SYM>` for each stock back to our first index
  session (one-off, run by the user or by me with the user's Kite token in place). A small CLI helper
  `kite-backfill-heavyweights --from-date --to-date` loops over the list and prints coverage per stock.
  Kite's own limits decide how far back data exists; the output says what was stored.

### Part 2: X-10 in Ghost Map

- **Inputs:** `EngineContext(stocks=...)`: per heavyweight symbol, OHLC for each chart bar built from
  that stock's minutes inside the bar's `[start, end)` (missing minutes: no bar, the stock is n/a for that
  bar). `run_batch` / `run_incremental` take it like `fut_oi_1m`; restart carries it.
- **Loader:** `db.stocks.stocks_for(conn, ins, bars, cal)` for INDEX runs only; loaded only when the
  engine's static `needs_stocks(params)` is true (`use_x10`). Batch runs only (CLI backtest, worker,
  strategy test).
- **Weekly zones per stock:** one `gti.zones.ZoneTrack` per stock (imported unchanged), fed the stock's
  bars with the same weekly settings as Nifty (`w_atr_len`, `w_slope`). Until it has completed enough
  weeks it has no zones: n/a.
- **Rule (brief X-10):**
  - a stock is **at weekly resistance** when its bar overlaps its weekly `supply` or `supply_target`
    zone (GTI's sell zones);
  - **Nifty is at daily resistance** when the Nifty bar overlaps its daily sell zones;
  - **trapped buyers**: the Nifty bar's candle colour is BLUE (institutional buying) and the bar makes the
    session high so far;
  - when all three hold on one bar (any one stock suffices), X-10 fires: a bearish lean for the rest of
    that session.
- **Effect:** while the lean is on, short candidates get score item `"x10"` (one confirmation point).
  It never creates a trade on its own, never blocks longs, and does nothing when `use_x10` is off.
  Entry stays with the existing bearish triggers, as the brief says.
- **Params:** `use_x10: bool = False`. No new thresholds: zones and colour come from existing settings.
- **Panel:** when `use_x10` is on, row "Heavyweights at weekly resistance": the symbols at resistance
  now (e.g. "TCS, INFY"), "none", or "n/a (no stock data)"; plus "X-10 lean on" when armed.
- **State:** the per-stock zone trackers and the session lean are saved and restored like the other
  Ghost Map state; restart equals batch.
- **Strategy test:** one extra row with `use_x10` on, over all sessions that have stock data.
- **Version:** Ghost Map version bumps to "5".

### Live

The collector records the stocks live, but the live chart's engine context gets no stock bars in this
step: the X-10 row shows n/a live, like OI / IV. Wiring live stock bars into the engine is a later change
if X-10 proves worth it.

## Testing

- Master parsing keeps exactly the listed EQ rows (fixture dump, no network).
- Collector plan adds one feed per listed stock and skips a missing one without failing.
- Loader: per-bar OHLC from stock minutes, no minute outside the bar (DB test).
- X-10 unit tests: fires only with all three conditions; any one stock suffices; lasts the session;
  silent without stock data; `needs_stocks` false by default.
- Engine: restart equals batch with `use_x10` on; defaults off; golden unchanged.

## Left to the builder

- Exact helper names and where the per-bar aggregation happens (SQL bucket or Python), within the memory
  constraint.
- How the CLI helper reports coverage.
- Rulings on anything this design does not pin, recorded in the ledger as usual.

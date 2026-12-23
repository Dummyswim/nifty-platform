"""Heavyweight stock flow minutes from the recorded ticks and 5-level books (see
`marketdata.stock_flow`). Only sessions the collector recorded stock ticks in have any."""

from collections.abc import Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import Connection, text

from nifty.config import get_settings
from nifty.contracts import Bar, Instrument
from nifty.marketdata.flow import FlowClassifier, FlowTick
from nifty.marketdata.stock_flow import StockMinute, StockMinutes
from nifty.timeutil import Calendar

_TICKS = """
SELECT ts_exchange, ltp, volume_traded, bid, ask FROM ticks
WHERE instrument_id = :i AND ts_exchange >= :lo AND ts_exchange < :hi
ORDER BY ts_exchange, ts_received
"""
# per tick (bids - asks) / (bids + asks) over the five levels, averaged per minute
_BOOK = """
SELECT date_trunc('minute', d.ts_exchange), avg((q.b - q.a) / (q.b + q.a))
FROM tick_depth d CROSS JOIN LATERAL (
  SELECT coalesce((SELECT sum(x) FROM unnest(d.bid_qty) x), 0)::float8 AS b,
         coalesce((SELECT sum(x) FROM unnest(d.ask_qty) x), 0)::float8 AS a) q
WHERE d.instrument_id = :i AND d.ts_exchange >= :lo AND d.ts_exchange < :hi AND q.b + q.a > 0
GROUP BY 1
"""


def stock_flow_1m(
    conn: Connection, symbols: Sequence[str], start: datetime, end: datetime
) -> StockMinutes:
    """{1m start: {symbol: StockMinute}} in [start, end) for the NSE stocks in `symbols`. `start`
    should be a session open: each stock's first tick only sets its volume baseline."""
    out: StockMinutes = {}
    for sym in symbols:
        p = {"i": f"kite:NSE:{sym}", "lo": start, "hi": end}
        fc, seen = FlowClassifier(), set()
        for ts, ltp, vol, bid, ask in conn.execute(text(_TICKS), p):
            fc.add(FlowTick(ts, float(ltp), None if vol is None else float(vol), bid, ask))
            seen.add(ts.replace(second=0, microsecond=0))
        if not seen:
            continue
        book = {m: float(v) for m, v in conn.execute(text(_BOOK), p)}
        for m in seen:
            buy, sell = fc.minutes.get(m, (0.0, 0.0))
            out.setdefault(m, {})[sym] = StockMinute(buy, sell, book.get(m))
    return out


def stock_flow_for(
    conn: Connection, ins: Instrument, bars: Sequence[Bar], cal: Calendar, engine: Any, params: Any
) -> dict[str, Any]:
    """The run_batch keyword `stock_flow_1m` for an index run of an engine that reads the stocks.
    All the run's minutes when the params trade on them, else the last session (the panel row)."""
    needs = getattr(engine, "needs_stock_flow", None)
    if needs is None or ins.instrument_type != "INDEX" or not bars:
        return {}
    first = bars[0] if needs(params) else bars[-1]
    start = cal.session_bounds(cal.session_date(first.bar_start_utc))[0]
    return {"stock_flow_1m": stock_flow_1m(conn, get_settings().heavyweight_list, start,
                                           bars[-1].bar_end_utc)}  # fmt: skip

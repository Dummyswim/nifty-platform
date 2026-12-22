"""Heavyweight stock minutes for engine runs (Ghost Map X-10): the stored 1m bars of the HEAVYWEIGHTS
NSE stocks as compact arrays (`StockSeries`). A stock without bars is absent, never filled in."""

from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime
from typing import Any

import numpy as np
from sqlalchemy import Connection, text

from nifty.config import get_settings
from nifty.contracts import Bar, Instrument
from nifty.engines.context import StockSeries

_SQL = """
SELECT DISTINCT ON (bar_start_utc) extract(epoch FROM bar_start_utc)::bigint, open, high, low, close
FROM bars
WHERE instrument_id = :i AND timeframe = '1m' AND bar_start_utc >= :lo AND bar_start_utc < :hi
ORDER BY bar_start_utc, revision DESC
"""  # the latest revision of each minute, as read_bars


def stock_series(
    conn: Connection, symbols: Sequence[str], start: datetime, end: datetime
) -> dict[str, StockSeries]:
    """{symbol: its 1m bars in [start, end)} for the NSE stocks in `symbols` that have any; one query
    per stock, so only one stock's rows are held as Python objects at a time."""
    out: dict[str, StockSeries] = {}
    for sym in symbols:
        rows = conn.execute(text(_SQL), {"i": f"kite:NSE:{sym}", "lo": start, "hi": end}).all()
        if rows:
            a = np.array(rows, dtype=np.float64)
            out[sym] = StockSeries(a[:, 0].astype(np.int64), a[:, 1], a[:, 2], a[:, 3], a[:, 4])
    return out


def stock_days(
    stocks: dict[str, StockSeries] | None, session_date: Callable[[datetime], date]
) -> set[date]:
    """The sessions with at least one stock minute (the X-10 strategy-test row is judged on these)."""
    out: set[date] = set()
    for s in (stocks or {}).values():
        _, first = np.unique((s.t + 19800) // 86400, return_index=True)  # one minute per IST day
        out |= {session_date(datetime.fromtimestamp(int(s.t[i]), UTC)) for i in first}
    return out


def stocks_for(conn: Connection, ins: Instrument, bars: Sequence[Bar]) -> dict[str, Any]:
    """The run_batch keyword `stocks` for an engine whose `needs_stocks`: only an index run."""
    if ins.instrument_type != "INDEX" or not bars:
        return {"stocks": None}
    return {"stocks": stock_series(conn, get_settings().heavyweight_list,
                                   bars[0].bar_start_utc, bars[-1].bar_end_utc)}  # fmt: skip

"""Buy/sell volume per 1m of the NIFTY future chosen per session (C21), from the recorded ticks.

Contract per session by roll rule, as the VWAP weight (`fut_volume`). Only sessions the live collector
recorded have ticks; every other minute is absent, and the flow candles leave those bars alone.
"""

from collections import defaultdict
from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import Connection, text

from nifty.contracts import Bar, Instrument
from nifty.db.fut_volume import Roll, fut_contracts
from nifty.marketdata.flow import FlowClassifier, FlowTick
from nifty.timeutil import Calendar

_SQL = """
SELECT instrument_id, ts_exchange, ltp, volume_traded, bid, ask FROM ticks
WHERE instrument_id = ANY(:ids) AND ts_exchange >= :lo
  AND (CAST(:hi AS timestamptz) IS NULL OR ts_exchange < :hi)
ORDER BY instrument_id, ts_exchange, ts_received
"""


def fut_flow_1m(
    conn: Connection, start: datetime, end: datetime | None, cal: Calendar, roll: Roll = "nearest"
) -> dict[datetime, tuple[float, float]]:
    """{1m start: (buy volume, sell volume)} in [start, end) of each session's chosen future."""
    picks = fut_contracts(conn, start, end, cal, roll)
    if not picks:
        return {}
    lo = cal.session_bounds(cal.session_date(start))[0].replace(hour=0, minute=0)
    rows = conn.execute(text(_SQL), {"ids": sorted(set(picks.values())), "lo": lo, "hi": end})
    by_iid: dict[str, FlowClassifier] = defaultdict(FlowClassifier)
    for iid, ts, ltp, vol, bid, ask in rows:
        by_iid[iid].add(FlowTick(ts, float(ltp), None if vol is None else float(vol), bid, ask))
    out: dict[datetime, tuple[float, float]] = {}
    for iid, fc in by_iid.items():
        for m, (b, s) in fc.minutes.items():
            if m >= start and picks.get(cal.session_date(m)) == iid:
                out[m] = (b, s)
    return out


def fut_flow_for(
    conn: Connection, ins: Instrument, bars: Sequence[Bar], cal: Calendar, roll: Roll = "nearest"
) -> dict[datetime, tuple[float, float]] | None:
    """Flow for an engine run over `bars` of `ins`: only an index (as `fut_volume_for`)."""
    if ins.instrument_type != "INDEX" or not bars:
        return None
    return fut_flow_1m(conn, bars[0].bar_start_utc, bars[-1].bar_end_utc, cal, roll)

"""Futures OI and ATM IV per minute for engine runs (Ghost Map Phase 3), from the recorded ticks.

OI: the last `oi` of each minute of the NIFTY future chosen per session (the futures-flow roll rule).
ATM IV: the market-context series (nearest expiry), the mean of the call and put ATM IV of a minute.
Only recorded sessions have them; every other minute is absent (n/a), never filled in.
"""

from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import Connection, text

from nifty.context.params import ContextParams
from nifty.context.series import build_series
from nifty.contracts import Bar, Instrument
from nifty.db.context import load_day
from nifty.db.fut_volume import Roll, fut_contracts
from nifty.timeutil import Calendar

_SQL = """
SELECT instrument_id, ts_exchange, oi FROM ticks
WHERE instrument_id = ANY(:ids) AND ts_exchange >= :lo AND oi IS NOT NULL
  AND (CAST(:hi AS timestamptz) IS NULL OR ts_exchange < :hi)
ORDER BY instrument_id, ts_exchange, ts_received
"""


def fut_oi_1m(
    conn: Connection, start: datetime, end: datetime | None, cal: Calendar, roll: Roll = "nearest"
) -> dict[datetime, float]:
    """{1m start: last OI in that minute} in [start, end) of each session's chosen future."""
    picks = fut_contracts(conn, start, end, cal, roll)
    if not picks:
        return {}
    rows = conn.execute(text(_SQL), {"ids": sorted(set(picks.values())), "lo": start, "hi": end})
    out: dict[datetime, float] = {}
    for iid, ts, oi in rows:
        m = ts.replace(second=0, microsecond=0)
        if picks.get(cal.session_date(m)) == iid:
            out[m] = float(oi)  # rows are in time order: the last one of the minute wins
    return out


def fut_oi_for(
    conn: Connection, ins: Instrument, bars: Sequence[Bar], cal: Calendar, roll: Roll = "nearest"
) -> dict[datetime, float] | None:
    """OI for an engine run over `bars` of `ins`: only an index (as `fut_flow_for`)."""
    if ins.instrument_type != "INDEX" or not bars:
        return None
    return fut_oi_1m(conn, bars[0].bar_start_utc, bars[-1].bar_end_utc, cal, roll)


def oi_iv_for(
    conn: Connection, ins: Instrument, bars: Sequence[Bar], cal: Calendar, roll: Roll = "nearest"
) -> dict[str, Any]:
    """The run_batch keywords `fut_oi_1m` and `atm_iv_1m`, for an engine whose `needs_fut_oi`."""
    return {"fut_oi_1m": fut_oi_for(conn, ins, bars, cal, roll),
            "atm_iv_1m": atm_iv_for(conn, ins, bars, cal)}  # fmt: skip


def atm_iv_for(
    conn: Connection, ins: Instrument, bars: Sequence[Bar], cal: Calendar,
    prefs: dict[str, Any] | None = None,
) -> dict[datetime, float] | None:  # fmt: skip
    """{1m start: ATM IV (vol points)} over the sessions of `bars`; only an index."""
    if ins.instrument_type != "INDEX" or not bars:
        return None
    days = sorted({cal.session_date(b.bar_start_utc) for b in bars})
    out: dict[datetime, float] = {}
    p = ContextParams()
    for d in days:
        inp = load_day(conn, "NIFTY", d, cal.session_bounds(d)[1], prefs)
        if not inp.options:
            continue
        _, states, _ = build_series(inp, p)
        for st in states:
            ivs = [x for x in (st["ce"]["iv"], st["pe"]["iv"]) if x is not None]
            if ivs:
                out[datetime.fromtimestamp(st["t"], UTC)] = sum(ivs) / len(ivs)
    return out

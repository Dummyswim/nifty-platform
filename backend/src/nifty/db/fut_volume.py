"""NIFTY front-month future 1m volume, used as the volume weight for indices (D20 + deviation).

Every index (NIFTY and SENSEX) is weighted by NIFTY futures volume: it only says when the market
was busy, and SENSEX futures trade too thinly to be a better weight. Prices stay the index's own.
"""

from collections import defaultdict
from collections.abc import Sequence
from datetime import date, datetime

from sqlalchemy import Connection, text

from nifty.contracts import Bar, Instrument
from nifty.timeutil import Calendar
from nifty.underlyings import UNDERLYINGS

_U = UNDERLYINGS["NIFTY"]
# monthly contracts only (NIFTY26DECFUT); NIFTYNXT50 futures do not match
FUT_ID_RE = rf"^kite:{_U.deriv_exchange}:{_U.name}[0-9]{{2}}[A-Z]{{3}}FUT$"

_SQL = """
SELECT DISTINCT ON (instrument_id, bar_start_utc) instrument_id, bar_start_utc, volume
FROM bars
WHERE instrument_id ~ :re AND timeframe = '1m'
  AND bar_start_utc >= :lo AND (CAST(:hi AS timestamptz) IS NULL OR bar_start_utc < :hi)
ORDER BY instrument_id, bar_start_utc, revision DESC
"""


def _total(minutes: dict[datetime, float]) -> float:
    return sum(minutes.values())


def fut_volume_1m(
    conn: Connection, start: datetime, end: datetime | None, cal: Calendar
) -> dict[datetime, float]:
    """{1m bar start: volume} of the NIFTY future in [start, end). If a session has bars of more
    than one contract (a roll), the one that traded most that session is used for the whole day."""
    rows = conn.execute(text(_SQL), {"re": FUT_ID_RE, "lo": start, "hi": end}).all()
    by_day: dict[date, dict[str, dict[datetime, float]]] = defaultdict(lambda: defaultdict(dict))
    for iid, ts, vol in rows:
        by_day[cal.session_date(ts)][iid][ts] = float(vol)
    out: dict[datetime, float] = {}
    for contracts in by_day.values():
        best: dict[datetime, float] = max(contracts.values(), key=_total)
        out.update(best)
    return out


def fut_volume_for(
    conn: Connection, ins: Instrument, bars: Sequence[Bar], cal: Calendar
) -> dict[datetime, float] | None:
    """The weight for an engine run over `bars` of `ins`: only an index (it has no volume)."""
    if ins.instrument_type != "INDEX" or not bars:
        return None
    return fut_volume_1m(conn, bars[0].bar_start_utc, bars[-1].bar_end_utc, cal)


def fut_contracts(
    conn: Connection, start: datetime, end: datetime | None, cal: Calendar
) -> dict[date, str]:
    """{session: contract} with the same rule as `fut_volume_1m` (the busiest stored contract of
    the session), for data that must follow the VWAP weight's contract (C21 flow)."""
    rows = conn.execute(text(_SQL), {"re": FUT_ID_RE, "lo": start, "hi": end}).all()
    by_day: dict[date, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    for iid, ts, vol in rows:
        by_day[cal.session_date(ts)][iid] += float(vol)
    return {d: max(c, key=lambda k: c[k]) for d, c in by_day.items()}

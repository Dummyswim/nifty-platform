"""NIFTY monthly future 1m volume, used as the volume weight for indices (D20 + deviation).

Every index (NIFTY and SENSEX) is weighted by NIFTY futures volume: it only says when the market
was busy, and SENSEX futures trade too thinly to be a better weight. Prices stay the index's own.

Contract per session (C21b), by roll rule:
- `nearest` (NVS and every engine without a `fut_roll` param): the nearest month stored that
  session. The collector records the next month too from C21b; this keeps NVS on the contract it
  always used (before C21b only the nearest month was recorded).
- `volume` (`pine.fut_vwap`, `pine.flow_candles` default): the nearest month, unless a later month
  traded more than it over the previous stored session; then the busiest of those. Only the
  previous session is looked at, so a backtest never picks a contract with that day's own volume.
"""

import re
from collections import defaultdict
from collections.abc import Sequence
from datetime import date, datetime, timedelta
from typing import Any, Literal

from sqlalchemy import Connection, text

from nifty.contracts import Bar, Instrument
from nifty.timeutil import Calendar
from nifty.underlyings import UNDERLYINGS

Roll = Literal["nearest", "volume"]
ROLLS: tuple[Roll, ...] = ("nearest", "volume")

_U = UNDERLYINGS["NIFTY"]
# monthly contracts only (NIFTY26DECFUT); NIFTYNXT50 futures do not match
FUT_ID_RE = rf"^kite:{_U.deriv_exchange}:{_U.name}[0-9]{{2}}[A-Z]{{3}}FUT$"
_MONTHS = ("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC")
_YM = re.compile(r"([0-9]{2})([A-Z]{3})FUT$")
_LOOKBACK = timedelta(days=10)  # the previous stored session must be in the loaded window

_SQL = """
SELECT DISTINCT ON (instrument_id, bar_start_utc) instrument_id, bar_start_utc, volume
FROM bars
WHERE instrument_id ~ :re AND timeframe = '1m'
  AND bar_start_utc >= :lo AND (CAST(:hi AS timestamptz) IS NULL OR bar_start_utc < :hi)
ORDER BY instrument_id, bar_start_utc, revision DESC
"""


def month_key(iid: str) -> tuple[int, int]:
    """(yy, month) of a monthly future id such as kite:NFO:NIFTY26DECFUT."""
    m = _YM.search(iid)
    if m is None or m.group(2) not in _MONTHS:
        raise ValueError(f"not a monthly future id: {iid}")
    return int(m.group(1)), _MONTHS.index(m.group(2)) + 1


def roll_of(params: Any) -> Roll:
    """An engine's roll rule: its `fut_roll` param, else `nearest`."""
    r = getattr(params, "fut_roll", None)
    if r is None and isinstance(params, dict):
        r = params.get("fut_roll")
    return "volume" if r == "volume" else "nearest"


def pick_contracts(daily: dict[date, dict[str, float]], roll: Roll) -> dict[date, str]:
    """{session: contract} from {session: {contract stored that session: its volume}}."""
    out: dict[date, str] = {}
    prev: dict[str, float] = {}
    for d in sorted(daily):
        vols = daily[d]
        if not vols:
            continue
        near = min(vols, key=month_key)
        later = [
            c
            for c in vols
            if month_key(c) > month_key(near) and prev.get(c, 0.0) > prev.get(near, 0.0)
        ]
        out[d] = max(later, key=lambda c: prev[c]) if roll == "volume" and later else near
        prev = vols
    return out


def _load(
    conn: Connection, start: datetime, end: datetime | None, cal: Calendar
) -> tuple[dict[date, dict[str, float]], dict[str, dict[datetime, float]]]:
    rows = conn.execute(text(_SQL), {"re": FUT_ID_RE, "lo": start - _LOOKBACK, "hi": end}).all()
    daily: dict[date, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    minutes: dict[str, dict[datetime, float]] = defaultdict(dict)
    for iid, ts, vol in rows:
        daily[cal.session_date(ts)][iid] += float(vol)
        minutes[iid][ts] = float(vol)
    return daily, minutes


def fut_contracts(
    conn: Connection, start: datetime, end: datetime | None, cal: Calendar, roll: Roll = "nearest"
) -> dict[date, str]:
    """{session: contract} for the sessions in [start, end)."""
    daily, _ = _load(conn, start, end, cal)
    first = cal.session_date(start)
    return {d: c for d, c in pick_contracts(daily, roll).items() if d >= first}


def fut_volume_1m(
    conn: Connection, start: datetime, end: datetime | None, cal: Calendar, roll: Roll = "nearest"
) -> dict[datetime, float]:
    """{1m bar start: volume} in [start, end) of each session's contract under `roll`."""
    daily, minutes = _load(conn, start, end, cal)
    picks = pick_contracts(daily, roll)
    out: dict[datetime, float] = {}
    for iid, by_min in minutes.items():
        for ts, v in by_min.items():
            if ts >= start and picks.get(cal.session_date(ts)) == iid:
                out[ts] = v
    return out


def live_contract(
    conn: Connection, candidates: Sequence[Instrument], today: date, cal: Calendar, roll: Roll
) -> Instrument | None:
    """Today's weighting future among the subscribed NIFTY monthly futures, by `roll`, with the
    stored volumes of the last session before today."""
    ids = {i.instrument_id: i for i in candidates if re.match(FUT_ID_RE, i.instrument_id)}
    if not ids:
        return None
    lo = cal.session_bounds(today)[0]
    daily, _ = _load(conn, lo, lo, cal)
    days: dict[date, dict[str, float]] = {today: dict.fromkeys(ids, 0.0)}
    last = max((d for d in daily if d < today), default=None)
    if last is not None:
        days[last] = dict(daily[last])
    return ids[pick_contracts(days, roll)[today]]


def fut_volume_for(
    conn: Connection, ins: Instrument, bars: Sequence[Bar], cal: Calendar, roll: Roll = "nearest"
) -> dict[datetime, float] | None:
    """The weight for an engine run over `bars` of `ins`: only an index (it has no volume)."""
    if ins.instrument_type != "INDEX" or not bars:
        return None
    return fut_volume_1m(conn, bars[0].bar_start_utc, bars[-1].bar_end_utc, cal, roll)

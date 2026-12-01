"""Official session closes (the exchange's close, e.g. NSE's index closing value), per instrument.

The last 1m bar of a session is not the official close: NSE computes the closing value from the
last 30 minutes, and a frozen feed can leave the last bars stale. Readers prefer these rows and
fall back to the last 1m bar when a day has none.
"""

from collections.abc import Iterable
from datetime import date

from sqlalchemy import Connection, text


def upsert_closes(
    conn: Connection, iid: str, provider: str, rows: Iterable[tuple[date, float]]
) -> int:
    params = [{"i": iid, "d": d, "c": c, "p": provider} for d, c in rows]
    if params:
        conn.execute(
            text(
                "INSERT INTO session_closes (instrument_id, session_date, close, provider) "
                "VALUES (:i, :d, :c, :p) ON CONFLICT (instrument_id, session_date) DO UPDATE "
                "SET close = EXCLUDED.close, provider = EXCLUDED.provider, fetched_at = now()"
            ),
            params,
        )
    return len(params)


def official_closes(conn: Connection, iid: str, lo: date, hi: date) -> dict[date, float]:
    """Official closes for session dates in [lo, hi]."""
    rows = conn.execute(
        text(
            "SELECT session_date, close FROM session_closes WHERE instrument_id = :i "
            "AND session_date >= :lo AND session_date <= :hi"
        ),
        {"i": iid, "lo": lo, "hi": hi},
    )
    return {r[0]: float(r[1]) for r in rows}

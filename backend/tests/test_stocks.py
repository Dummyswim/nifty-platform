"""Heavyweight stock minutes for engine runs (Ghost Map X-10): stored 1m bars of the listed NSE stocks
in a time range, as compact arrays; other symbols and other times are not loaded."""

from datetime import timedelta

import pytest
from sqlalchemy import Connection

from nifty.contracts import Instrument
from nifty.db.bars import upsert_bars
from nifty.db.instruments import upsert_instrument
from nifty.db.stocks import stock_series, stocks_for
from tests.helpers import CAL
from tests.test_fut_volume import D1, IDX, NOV, fut_ins, mins

pytestmark = pytest.mark.db


def eq(sym: str) -> Instrument:
    return Instrument(instrument_id=f"kite:NSE:{sym}", provider="kite", tradingsymbol=sym,
                      instrument_type="EQ", exchange="NSE", segment="NSE", tick_size=0.05)  # fmt: skip


def test_stock_series_loads_only_listed_symbols_in_range(db_conn: Connection) -> None:
    for sym in ("TCS", "WIPRO"):
        upsert_instrument(db_conn, eq(sym))
    upsert_bars(db_conn, mins(D1, 10, "kite:NSE:TCS") + mins(D1, 10, "kite:NSE:WIPRO"))
    o = CAL.session_bounds(D1)[0]
    got = stock_series(db_conn, ["TCS", "INFY"], o + timedelta(minutes=2), o + timedelta(minutes=5))
    assert set(got) == {"TCS"}  # WIPRO not listed, INFY has no bars
    s = got["TCS"]
    assert [int(x) for x in s.t] == [int((o + timedelta(minutes=k)).timestamp()) for k in (2, 3, 4)]
    ref = mins(D1, 10, "kite:NSE:TCS")[2]
    assert (s.o[0], s.h[0], s.l[0], s.c[0]) == (ref.open, ref.high, ref.low, ref.close)


def test_stocks_for_non_index_is_none(db_conn: Connection) -> None:
    assert stocks_for(
        db_conn,
        fut_ins(NOV),
        mins(D1, 3, NOV),
    ) == {"stocks": None}
    assert stocks_for(db_conn, IDX, []) == {"stocks": None}


def test_stock_series_takes_the_latest_revision(db_conn: Connection) -> None:
    """Review fix: a corrected (revised) minute replaces the live one; never both."""
    upsert_instrument(db_conn, eq("TCS"))
    live = mins(D1, 3, "kite:NSE:TCS")
    upsert_bars(db_conn, live)
    fixed = live[1].model_copy(update={"high": live[1].high + 50, "volume": live[1].volume + 1})
    upsert_bars(db_conn, [fixed])
    o = CAL.session_bounds(D1)[0]
    s = stock_series(db_conn, ["TCS"], o, o + timedelta(minutes=3))["TCS"]
    assert len(s.t) == 3 and s.h[1] == fixed.high

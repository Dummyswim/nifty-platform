"""Futures OI and ATM IV per minute for Ghost Map Phase 3: the session's contract only, the last
OI of each minute; ATM IV from the market-context series, absent where it is n/a."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import Connection

from nifty.collector.packets import PacketTick
from nifty.contracts import Instrument
from nifty.db.bars import read_bars, upsert_bars
from nifty.db.fut_oi import atm_iv_for, fut_oi_1m, fut_oi_for
from nifty.db.instruments import upsert_instrument
from nifty.db.live import insert_ticks
from tests.helpers import CAL
from tests.test_context_api import DAY, SPOT_ID, seed
from tests.test_fut_volume import D1, DEC, IDX, NOV, fut_ins, mins

pytestmark = pytest.mark.db
OPEN = CAL.session_bounds(D1)[0]


def oi_ticks(start_oi: float) -> list[PacketTick]:
    """A tick every 20 s from the open, OI rising by 10 each tick."""
    return [PacketTick(1, 25000.0, exchange_ts=OPEN + timedelta(seconds=20 * i), volume=100.0 + i,
                       oi=start_oi + 10 * i, bid=24999.5, ask=25000.0, size=184)
            for i in range(7)]  # fmt: skip


def test_oi_loader_takes_last_oi_per_minute_of_the_sessions_contract(db_conn: Connection) -> None:
    for iid in (NOV, DEC):
        upsert_instrument(db_conn, fut_ins(iid))
    upsert_bars(db_conn, mins(D1, 10, NOV, 500) + mins(D1, 10, DEC, 50))  # NOV is the weight
    recv = datetime(2026, 11, 2, 4, 0, tzinfo=UTC)
    insert_ticks(db_conn, [(NOV, t, recv) for t in oi_ticks(1000.0)])
    insert_ticks(db_conn, [(DEC, t, recv) for t in oi_ticks(5.0)])
    got = fut_oi_1m(db_conn, OPEN, None, CAL)
    m = [OPEN + timedelta(minutes=k) for k in range(3)]
    assert got == {m[0]: 1020.0, m[1]: 1050.0, m[2]: 1060.0}  # ticks 0-2, 3-5, 6


def test_oi_for_non_index_is_none(db_conn: Connection) -> None:
    bars = mins(D1, 3, NOV, 500)
    assert fut_oi_for(db_conn, fut_ins(NOV), bars, CAL) is None
    assert fut_oi_for(db_conn, IDX, [], CAL) is None


def test_atm_iv_for_seeded_day(db_conn: Connection) -> None:
    seed(db_conn)
    bars = read_bars(db_conn, SPOT_ID, "1m", None, None)
    ins = Instrument(instrument_id=SPOT_ID, provider="kite", tradingsymbol="NIFTY 50",
                     instrument_type="INDEX")  # fmt: skip
    got = atm_iv_for(db_conn, ins, bars, CAL)
    assert got, "the seeded day has options and a rate: some minutes have an ATM IV"
    assert DAY in {CAL.session_date(m) for m in got}
    for m, iv in got.items():
        lo, hi = CAL.session_bounds(CAL.session_date(m))
        assert lo <= m < hi and m.second == 0 and 1.0 < iv < 200.0

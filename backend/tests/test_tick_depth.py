"""5-level depth from full-mode ticks is stored in `tick_depth` next to `ticks` (one row per tick
that carries depth; level-1 columns in `ticks` are unchanged)."""

from datetime import UTC, datetime

import pytest
from sqlalchemy import Connection, text

from nifty.collector.packets import Depth, PacketTick
from nifty.db.live import insert_ticks

pytestmark = pytest.mark.db
TE = datetime(2026, 12, 8, 4, 0, 5, tzinfo=UTC)
RECV = datetime(2026, 12, 8, 4, 0, 6, tzinfo=UTC)
DEPTH = Depth(
    bids=((100.0, 65.0, 2), (99.95, 130.0, 3), None, None, None),
    asks=((100.05, 65.0, 1), (100.1, 195.0, 4), (100.15, 65.0, 1), None, None),
)


def test_ticks_with_depth_write_one_depth_row(db_conn: Connection) -> None:
    with_depth = PacketTick(1, 100.0, exchange_ts=TE, bid=100.0, ask=100.05, depth=DEPTH, size=184)
    no_depth = PacketTick(2, 25000.0, exchange_ts=TE, is_index=True, size=32)
    insert_ticks(db_conn, [("kite:NFO:X", with_depth, RECV), ("kite:NSE:NIFTY 50", no_depth, RECV)])
    rows = db_conn.execute(text("SELECT * FROM tick_depth")).mappings().all()
    assert len(rows) == 1
    r = rows[0]
    assert (r["instrument_id"], r["ts_exchange"], r["ts_received"]) == ("kite:NFO:X", TE, RECV)
    assert (r["bid_px"], r["bid_qty"], r["bid_orders"]) == ([100.0, 99.95, None, None, None],
                                                             [65.0, 130.0, None, None, None],
                                                             [2, 3, None, None, None])  # fmt: skip
    assert r["ask_px"] == [100.05, 100.1, 100.15, None, None]
    assert r["ask_qty"][:3] == [65.0, 195.0, 65.0] and r["ask_orders"][:3] == [1, 4, 1]
    assert db_conn.execute(text("SELECT count(*) FROM ticks")).scalar() == 2

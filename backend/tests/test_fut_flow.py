"""Futures buy/sell flow from recorded ticks (C21): DB loader (contract per session, minutes) and
the live classifier giving the same minutes as the loader over the stored ticks."""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import Connection, Engine, create_engine, text

from nifty.collector.packets import PacketTick
from nifty.collector.service import Pipeline
from nifty.db.bars import upsert_bars
from nifty.db.fut_flow import fut_flow_1m
from nifty.db.instruments import upsert_instrument
from nifty.db.live import insert_ticks
from tests.conftest import TABLES
from tests.helpers import CAL
from tests.test_fut_volume import D1, DEC, IDX, NOV, fut_ins, mins

pytestmark = pytest.mark.db
OPEN = CAL.session_bounds(D1)[0]


def ticks(n: int, start_vol: float = 1000.0) -> list[PacketTick]:
    """Alternating buys at the ask and sells at the bid, every 20 s from the open."""
    out, vol = [], start_vol
    for i in range(n):
        px = 25000.0 if i % 2 else 25000.5
        vol += 0 if i == 0 else 10 * (i % 4 + 1)
        out.append(PacketTick(1, px, exchange_ts=OPEN + timedelta(seconds=20 * i), volume=vol,
                              bid=25000.0, ask=25000.5, size=184))  # fmt: skip
    return out


def test_loader_classifies_the_sessions_contract_only(db_conn: Connection) -> None:
    for iid in (NOV, DEC):
        upsert_instrument(db_conn, fut_ins(iid))
    upsert_bars(db_conn, mins(D1, 10, NOV, 500) + mins(D1, 10, DEC, 50))  # NOV is the weight
    recv = datetime(2026, 11, 2, 4, 0, tzinfo=UTC)
    insert_ticks(db_conn, [(NOV, t, recv) for t in ticks(9)])
    insert_ticks(db_conn, [(DEC, t, recv) for t in ticks(9, 5.0)])
    got = fut_flow_1m(db_conn, OPEN, None, CAL)
    # minute 0: baseline, sell 20 (i=1 at bid), buy 30 (i=2 at ask)
    assert got[OPEN] == (30.0, 20.0)
    assert set(got) == {OPEN + timedelta(minutes=m) for m in range(3)}
    assert sum(b + s for b, s in got.values()) == 10 * sum(i % 4 + 1 for i in range(1, 9))


@pytest.fixture
def db(migrated_url: str) -> Iterator[Engine]:
    eng = create_engine(migrated_url)
    with eng.begin() as c:
        c.execute(text(f"TRUNCATE {TABLES} RESTART IDENTITY CASCADE"))
        upsert_instrument(c, IDX)
        upsert_instrument(c, fut_ins(NOV))
        upsert_bars(c, mins(D1, 5, NOV, 500))
    yield eng
    with eng.begin() as c:
        c.execute(text(f"TRUNCATE {TABLES} RESTART IDENTITY CASCADE"))
    eng.dispose()


def test_live_classifier_equals_loader_over_stored_ticks(db: Engine) -> None:
    p = Pipeline(db, None, CAL, lambda: 0.0, provider="csv")
    p.add_feed(IDX, {"pine.flow_candles": {}})
    p.use_fut_volume(fut_ins(NOV))
    p.add_feed(fut_ins(NOV))
    recv = datetime(2026, 11, 2, 4, 0, tzinfo=UTC)
    for t in ticks(12):
        p.handle_tick(NOV, t, recv)
    p.flush_ticks()
    with db.connect() as c:
        stored = fut_flow_1m(c, OPEN, None, CAL)
    assert p.fut_flow == stored and len(stored) == 4
    run = p.feeds[IDX.instrument_id].runs[0]
    # flow candles roll by volume; with no volume contract set it follows the nearest one
    assert run._run.ctx._flow is p.fut_flows["volume"]  # noqa: SLF001  (shared by reference)
    assert p.fut_flows["volume"] == stored


def test_live_pipeline_keeps_one_weight_per_roll_rule(db: Engine) -> None:
    """NVS (nearest) and flow candles (volume) on the same index get their own contract's data;
    the index bar waits for both futures' minute."""
    with db.begin() as c:
        upsert_instrument(c, fut_ins(DEC))
    p = Pipeline(db, None, CAL, lambda: 0.0, provider="csv")
    p.add_feed(IDX, {"pine.nvs_scalper": {}, "pine.flow_candles": {}})
    p.use_fut_volume(fut_ins(NOV))
    p.use_fut_volume(fut_ins(DEC), "volume")
    p.add_feed(fut_ins(NOV))
    p.add_feed(fut_ins(DEC))
    by = {r.engine_id: r._run.ctx for r in p.feeds[IDX.instrument_id].runs}  # noqa: SLF001
    assert by["pine.nvs_scalper"]._proxy is p.fut_vols["nearest"]  # noqa: SLF001
    assert by["pine.flow_candles"]._proxy is p.fut_vols["volume"]  # noqa: SLF001
    assert by["pine.flow_candles"]._flow is p.fut_flows["volume"]  # noqa: SLF001
    i, n, d = (
        mins(D1, 1, x, absent=x == IDX.instrument_id)[0] for x in (IDX.instrument_id, NOV, DEC)
    )
    p.process_bar(p.feeds[IDX.instrument_id], i)
    p.process_bar(p.feeds[NOV], n)
    assert p._held  # noqa: SLF001  (DEC's minute still missing)
    p.process_bar(p.feeds[DEC], d.model_copy(update={"volume": 7.0}))
    assert not p._held  # noqa: SLF001
    t = i.bar_start_utc
    assert p.fut_vols["nearest"][t] == n.volume and p.fut_vols["volume"][t] == 7.0
    recv = datetime(2026, 11, 2, 4, 0, tzinfo=UTC)
    for tk in ticks(4):
        p.handle_tick(DEC, tk, recv)
    assert p.fut_flows["volume"] and not p.fut_flows["nearest"]

"""NIFTY futures volume as the index VWAP weight: the DB loader (roll, contract filter) and the live
collector (index bars wait for the same minute's futures bar, live == batch)."""

from collections.abc import Iterator
from datetime import date, timedelta

import pytest
from sqlalchemy import Connection, Engine, create_engine, text

import nifty.engines.nvs  # noqa: F401
from nifty.collector.service import FUT_HOLD_S, Pipeline
from nifty.contracts import Bar, Instrument
from nifty.db.bars import read_bars, upsert_bars
from nifty.db.fut_volume import fut_contracts, fut_volume_1m, live_contract
from nifty.db.instruments import upsert_instrument
from nifty.engines.runner import run_batch
from tests.conftest import TABLES
from tests.helpers import CAL, bar

pytestmark = pytest.mark.db
IDX = Instrument(
    instrument_id="csv:IDX", provider="csv", tradingsymbol="IDX", tick_size=0.05,
    instrument_type="INDEX",
)  # fmt: skip
NOV, DEC, NXT = "kite:NFO:NIFTY26NOVFUT", "kite:NFO:NIFTY26DECFUT", "kite:NFO:NIFTYNXT5026NOVFUT"
D1, D2, D3 = date(2026, 11, 2), date(2026, 11, 3), date(2026, 11, 4)


def fut_ins(iid: str) -> Instrument:
    return Instrument(
        instrument_id=iid, provider="kite", tradingsymbol=iid.split(":")[-1], tick_size=0.05,
        instrument_type="FUT", underlying="NIFTY",
    )  # fmt: skip


def mins(d: date, n: int, iid: str, vol: float = 0.0, absent: bool = False) -> list[Bar]:
    o = CAL.session_bounds(d)[0]
    out = []
    for i in range(n):
        c = 25000 + 3 * i - (i % 7) * 4
        b = bar(o + timedelta(minutes=i), c - 1, c + 2, c - 2, c, vol or 100.0 + (i * 37) % 500,
                volume_kind="absent" if absent else "exchange")  # fmt: skip
        out.append(
            b.model_copy(update={"instrument_id": iid, "volume": 0.0 if absent else b.volume})
        )
    return out


def test_loader_roll_rules_and_skips_other_futures(db_conn: Connection) -> None:
    for iid in (NOV, DEC, NXT):
        upsert_instrument(db_conn, fut_ins(iid))
    upsert_bars(db_conn, mins(D1, 10, NOV, 500) + mins(D1, 10, DEC, 50))  # D1: NOV is busier
    upsert_bars(db_conn, mins(D2, 10, NOV, 20) + mins(D2, 10, DEC, 900))  # D2: DEC busier
    upsert_bars(db_conn, mins(D3, 10, NOV, 10) + mins(D3, 10, DEC, 800))
    upsert_bars(db_conn, mins(D2, 10, NXT, 99999))  # NIFTYNXT50: never the weight
    d1, d2, d3 = (CAL.session_bounds(d)[0] for d in (D1, D2, D3))
    near = fut_volume_1m(db_conn, d1, None, CAL)  # NVS: nearest month, whatever the volume
    assert len(near) == 30 and (near[d1], near[d2], near[d3]) == (500, 20, 10)
    vol = fut_volume_1m(db_conn, d1, None, CAL, "volume")
    # D2 still NOV (DEC was quieter on D1); D3 rolls to DEC (it was busier on D2)
    assert (vol[d1], vol[d2], vol[d3]) == (500, 20, 800)
    assert fut_contracts(db_conn, d3, None, CAL, "volume") == {D3: DEC}  # looks back before start
    assert fut_contracts(db_conn, d3, None, CAL) == {D3: NOV}
    ins = [fut_ins(NOV), fut_ins(DEC)]
    assert live_contract(db_conn, ins, D3, CAL, "volume").instrument_id == DEC  # type: ignore[union-attr]
    assert live_contract(db_conn, ins, D2, CAL, "volume").instrument_id == NOV  # type: ignore[union-attr]
    assert live_contract(db_conn, ins, D3, CAL, "nearest").instrument_id == NOV  # type: ignore[union-attr]


@pytest.fixture
def db(migrated_url: str) -> Iterator[Engine]:
    eng = create_engine(migrated_url)
    with eng.begin() as c:
        c.execute(text(f"TRUNCATE {TABLES} RESTART IDENTITY CASCADE"))
        upsert_instrument(c, IDX)
        upsert_instrument(c, fut_ins(NOV))
    yield eng
    with eng.begin() as c:
        c.execute(text(f"TRUNCATE {TABLES} RESTART IDENTITY CASCADE"))
    eng.dispose()


class Clock:
    t = 0.0

    def __call__(self) -> float:
        return self.t


def pipe(db: Engine, clk: Clock) -> Pipeline:
    p = Pipeline(db, None, CAL, clk, provider="csv")
    p.add_feed(IDX, {"pine.nvs_scalper": {}})
    p.use_fut_volume(fut_ins(NOV))
    p.add_feed(fut_ins(NOV))
    return p


def plots(db: Engine) -> list[tuple[object, object]]:
    with db.connect() as c:
        rid = c.execute(text("select run_id from engine_runs where timeframe = '5m'")).scalar_one()
        q = "select bar_start_utc, values from plot_points where run_id = :r order by 1"
        return [(r[0], r[1]) for r in c.execute(text(q), {"r": rid})]


def test_live_index_bars_wait_for_futures_and_equal_batch(db: Engine) -> None:
    idx, fut = mins(D1, 60, IDX.instrument_id, absent=True), mins(D1, 60, NOV)
    clk = Clock()
    p = pipe(db, clk)
    for i, f in zip(idx, fut, strict=True):
        p.process_bar(p.feeds[IDX.instrument_id], i)  # the index minute closes first: held
        assert p._held  # noqa: SLF001
        p.process_bar(p.feeds[NOV], f)  # its futures minute releases it
        assert not p._held  # noqa: SLF001
    p.finish()
    with db.connect() as c:
        bars = read_bars(c, IDX.instrument_id, "1m")
        vol = fut_volume_1m(c, bars[0].bar_start_utc, None, CAL)
    kw = dict(instrument=IDX, calendar=CAL, source_id=f"live:{IDX.instrument_id}")
    batch = run_batch("pine.nvs_scalper", {}, bars, "5m", proxy_volume_1m=vol, **kw)  # type: ignore[arg-type]
    twap = run_batch("pine.nvs_scalper", {}, bars, "5m", **kw)  # type: ignore[arg-type]
    got = plots(db)
    assert [v["vwap"] for _, v in got] == [p_["vwap"] for _, p_ in batch.plots]  # type: ignore[index]
    assert [v["vwap"] for _, v in got] != [p_["vwap"] for _, p_ in twap.plots]  # type: ignore[index]


def test_held_index_bar_runs_after_the_wait_without_futures(db: Engine) -> None:
    clk = Clock()
    p = pipe(db, clk)
    b = mins(D1, 1, IDX.instrument_id, absent=True)[0]
    p.process_bar(p.feeds[IDX.instrument_id], b)
    p.release_held()
    with db.connect() as c:
        assert read_bars(c, IDX.instrument_id, "1m") == []  # still waiting
    clk.t = FUT_HOLD_S
    p.release_held()
    with db.connect() as c:
        assert len(read_bars(c, IDX.instrument_id, "1m")) == 1


def test_bars_closing_during_an_engine_rebuild_wait_then_run_in_order(db: Engine) -> None:
    idx, fut = mins(D1, 15, IDX.instrument_id, absent=True), mins(D1, 15, NOV)
    clk = Clock()
    p = pipe(db, clk)
    p._rebuilding = 1  # noqa: SLF001  (a rebuild is running in the worker thread)
    for i, f in zip(idx, fut, strict=True):
        p.process_bar(p.feeds[IDX.instrument_id], i)
        p.process_bar(p.feeds[NOV], f)
    with db.connect() as c:
        assert read_bars(c, IDX.instrument_id, "1m") == []  # nothing ran yet
    p._rebuilding = 0  # noqa: SLF001
    p.finish()
    with db.connect() as c:
        bars = read_bars(c, IDX.instrument_id, "1m")
        vol = fut_volume_1m(c, bars[0].bar_start_utc, None, CAL)
    assert len(bars) == 15
    kw = dict(instrument=IDX, calendar=CAL, source_id=f"live:{IDX.instrument_id}")
    batch = run_batch("pine.nvs_scalper", {}, bars, "5m", proxy_volume_1m=vol, **kw)  # type: ignore[arg-type]
    assert [v["vwap"] for _, v in plots(db)] == [q["vwap"] for _, q in batch.plots]  # type: ignore[index]

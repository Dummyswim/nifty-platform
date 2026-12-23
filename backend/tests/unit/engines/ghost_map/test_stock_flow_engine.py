"""Heavyweight buying / selling on the engine: the panel row always, a score item only when switched
on, silent without stock ticks, restart equals batch."""

from typing import Any

import pytest

from nifty.contracts import Bar
from nifty.engines.ghost_map.engine import GhostMap
from nifty.engines.runner import RunResult, run_batch, run_with_restart
from nifty.marketdata.stock_flow import StockMinute, StockMinutes
from tests.helpers import CAL
from tests.unit.engines.ghost_map.test_engine import EID, INDEX, market


@pytest.fixture(scope="module")
def mkt() -> tuple[list[Bar], StockMinutes]:
    bars, _ = market(20, seed=5)
    one = {s: StockMinute(80, 20, 0.3) for s in ("A", "B", "C", "D")}
    return bars, {b.bar_start_utc: one for b in bars}


def run(bars: list[Bar], sf: StockMinutes | None, **p: Any) -> RunResult:
    return run_batch(EID, p, bars, "3m", instrument=INDEX, calendar=CAL, stock_flow_1m=sf)


def row(r: RunResult) -> str:
    assert r.panel is not None
    return str(next(x["value"] for x in r.panel["rows"]
                    if x["label"].startswith("Heavyweight orders")))  # fmt: skip


def ideas(r: RunResult) -> list[tuple[Any, ...]]:
    return [(e.event_type, e.bar_start_utc, e.payload["setup"], e.payload["side"],
             e.payload["score"]) for e in r.events
            if e.event_type in ("signal", "no_trade")]  # fmt: skip


def test_off_by_default_shows_the_row_and_changes_no_event(
    mkt: tuple[list[Bar], StockMinutes],
) -> None:
    bars, sf = mkt
    assert not GhostMap.needs_stock_flow({}) and GhostMap.needs_stock_flow({"stock_score": True})
    a, b = run(bars, sf), run(bars, None)
    assert row(a).startswith("buying") and row(b) == "n/a (no stock ticks)"
    assert [(e.event_type, e.payload) for e in a.events] == [
        (e.event_type, e.payload) for e in b.events
    ]


def test_switched_on_adds_one_point_the_stocks_way(mkt: tuple[list[Bar], StockMinutes]) -> None:
    bars, sf = mkt
    on, off = (ideas(run(bars, sf, min_conf=0, stock_score=k)) for k in (True, False))
    diff = [(x, y) for x, y in zip(on, off, strict=True) if x != y]
    assert diff
    for x, y in diff:
        assert x[:4] == y[:4] and x[3] in (1, "BUY") and x[4] == y[4] + 1
    assert ideas(run(bars, None, min_conf=0, stock_score=True)) == off  # no ticks: silent


def test_restart_equals_batch(mkt: tuple[list[Bar], StockMinutes]) -> None:
    bars, sf = mkt
    kw: dict[str, Any] = {"instrument": INDEX, "calendar": CAL, "stock_flow_1m": sf}
    a = run_batch(EID, {"stock_score": True}, bars, "3m", **kw)
    b = run_with_restart(EID, {"stock_score": True}, bars, "3m", cut=900, **kw)
    assert a.plots == b.plots and a.panel == b.panel and ideas(a) == ideas(b)

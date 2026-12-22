"""X-10 on the engine: off by default and not loaded; with heavyweight stock data the lean adds "x10"
to shorts only; silent without stock data; restart equals batch; the lean needs all three conditions."""

from datetime import datetime
from typing import Any

import numpy as np
import pytest

from nifty.contracts import Bar
from nifty.engines.context import StockSeries
from nifty.engines.ghost_map.core import x10_lean
from nifty.engines.ghost_map.engine import GhostMap
from nifty.engines.ghost_map.params import GhostParams
from nifty.engines.ghost_map.risk import BLUE
from nifty.engines.runner import RunResult, run_batch, run_with_restart
from tests.helpers import CAL
from tests.unit.engines.ghost_map.test_engine import EID, INDEX, market

KW: dict[str, Any] = {"use_x10": True, "min_conf": 0}
Stocks = dict[str, StockSeries]


@pytest.fixture(scope="module")
def mkt() -> tuple[list[Bar], Stocks]:
    bars, _ = market(60, seed=5)

    def scaled(k: float) -> StockSeries:
        return StockSeries(
            t=np.array([int(b.bar_start_utc.timestamp()) for b in bars], dtype=np.int64),
            o=np.array([b.open * k for b in bars]), h=np.array([b.high * k for b in bars]),
            l=np.array([b.low * k for b in bars]), c=np.array([b.close * k for b in bars]),
        )  # fmt: skip

    return bars, {"TCS": scaled(0.4), "INFY": scaled(0.2)}


def run(bars: list[Bar], stocks: Stocks | None, **p: Any) -> RunResult:
    return run_batch(EID, p, bars, "3m", instrument=INDEX, calendar=CAL, stocks=stocks)


def x10_signals(r: RunResult) -> list[dict[str, Any]]:
    return [e.payload for e in r.events
            if e.event_type == "signal" and "x10" in e.payload["items"]]  # fmt: skip


def row(r: RunResult) -> str:
    assert r.panel is not None
    return str(next(x["value"] for x in r.panel["rows"]
                    if x["label"] == "Heavyweights at weekly resistance"))  # fmt: skip


def test_x10_default_off_and_not_loaded() -> None:
    assert GhostParams.model_validate({}).use_x10 is False
    assert not GhostMap.needs_stocks({})
    assert GhostMap.needs_stocks({"use_x10": True})
    assert GhostMap.version == "5"


def test_x10_adds_one_point_to_shorts_only(mkt: tuple[list[Bar], Stocks]) -> None:
    """With the lean armed, short ideas score exactly +1 (item "x10" on a signal); nothing else
    changes. On this market every armed-day short is blocked for other reasons (no_trade)."""
    bars, st = mkt

    def ideas(r: RunResult) -> list[tuple[str, datetime, Any, Any, int]]:
        return [(e.event_type, e.bar_start_utc, e.payload["setup"], e.payload["side"],
                 e.payload["score"]) for e in r.events
                if e.event_type in ("signal", "no_trade")]  # fmt: skip

    on, off = run(bars, st, **KW), run(bars, st, min_conf=0)
    a, b = ideas(on), ideas(off)
    assert len(a) == len(b)
    diff = [(x, y) for x, y in zip(a, b, strict=True) if x != y]
    assert diff, "the synthetic market should arm X-10 at least once"
    for x, y in diff:
        assert x[:4] == y[:4] and x[3] in (-1, "SELL") and x[4] == y[4] + 1
    assert all(s["side"] == "SELL" for s in x10_signals(on))
    assert not x10_signals(off)


def test_x10_silent_without_stock_data(mkt: tuple[list[Bar], Stocks]) -> None:
    bars, _ = mkt
    r = run(bars, None, **KW)
    assert not x10_signals(r)
    assert row(r) == "n/a (no stock data)"


def test_x10_restarts_like_batch(mkt: tuple[list[Bar], Stocks]) -> None:
    bars, st = mkt
    full = run(bars, st, **KW)

    def evs(r: RunResult) -> list[tuple[str, datetime, dict[str, Any]]]:
        return [(e.event_type, e.bar_start_utc, e.payload) for e in r.events]

    for cut in (len(bars) // 2, len(bars) - 500):
        rs = run_with_restart(EID, KW, bars, "3m", cut=cut, instrument=INDEX, calendar=CAL,
                              stocks=st)  # fmt: skip
        assert rs.trades == full.trades and rs.plots == full.plots and rs.panel == full.panel
        assert evs(rs) == evs(full)


def test_x10_lean_needs_all_three() -> None:
    assert x10_lean(["TCS"], True, BLUE, 101.0, 101.0)
    assert not x10_lean([], True, BLUE, 101.0, 101.0)  # no heavyweight at resistance
    assert not x10_lean(None, True, BLUE, 101.0, 101.0)  # no stock data
    assert not x10_lean(["TCS"], False, BLUE, 101.0, 101.0)  # Nifty not at daily resistance
    assert not x10_lean(["TCS"], True, BLUE + 1, 101.0, 101.0)  # not a blue candle
    assert not x10_lean(["TCS"], True, BLUE, 100.0, 101.0)  # not the session high


def test_daily_sell_needs_sell_only() -> None:
    """Minor fix: a bar overlapping both a daily buy and a daily sell zone is at neither (as at_sell)."""
    from nifty.engines.ghost_map.core import day_sell_only

    dz = {"supply_target": (110.0, 111.0), "supply": (104.0, 105.0), "demand": (95.0, 96.0),
          "demand_target": (89.0, 90.0)}  # fmt: skip
    assert day_sell_only(dz, 103.0, 104.5)
    assert not day_sell_only(dz, 99.0, 101.0)
    assert not day_sell_only(dz, 95.5, 104.5)  # both a buy and a sell zone: neither
    assert not day_sell_only(None, 103.0, 104.5)

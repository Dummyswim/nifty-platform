"""Engine context: optional heavyweight stock minutes (Ghost Map X-10). A chart bar sees each stock's
minutes inside its own [start, end) as OHLC; a stock with none is absent. The runner passes them on."""

from datetime import datetime, timedelta
from typing import Any

import numpy as np

from nifty.contracts import Bar
from nifty.engines.context import EngineContext, StockSeries
from nifty.engines.runner import run_batch, run_with_restart
from tests.helpers import CAL, bar
from tests.unit.engines.ghost_map.test_engine import INDEX, market

T0 = datetime.fromisoformat("2026-12-01T03:45:00+00:00")  # 09:15 IST


def series(rows: list[tuple[datetime, float, float, float, float]]) -> StockSeries:
    return StockSeries(
        t=np.array([int(r[0].timestamp()) for r in rows], dtype=np.int64),
        o=np.array([r[1] for r in rows]), h=np.array([r[2] for r in rows]),
        l=np.array([r[3] for r in rows]), c=np.array([r[4] for r in rows]),
    )  # fmt: skip


def chart(start: datetime) -> Bar:
    b = bar(start, tf="3m")
    return b.model_copy(update={"bar_end_utc": start + timedelta(minutes=3)})


def m(k: int) -> datetime:
    return T0 + timedelta(minutes=k)


def test_stock_ohlc_aggregates_minutes_in_bar() -> None:
    s = series([(m(0), 10, 11, 9, 10.5), (m(1), 10.5, 12, 10, 11), (m(2), 11, 11.5, 8, 9),
                (m(3), 9, 50, 1, 40)])  # fmt: skip
    assert s.ohlc(m(0), m(3)) == (10.0, 12.0, 8.0, 9.0)  # minute 3 belongs to the next bar
    c = EngineContext(INDEX, "3m", CAL, stocks={"TCS": s})
    assert c.stocks_ohlc(chart(T0)) == {"TCS": (10.0, 12.0, 8.0, 9.0)}


def test_stock_ohlc_missing_minutes_is_absent() -> None:
    s = series([(m(5), 10, 11, 9, 10.5)])
    c = EngineContext(INDEX, "3m", CAL, stocks={"TCS": s, "INFY": series([(m(1), 1, 2, 0.5, 1.5)])})
    assert c.stocks_ohlc(chart(T0)) == {"INFY": (1.0, 2.0, 0.5, 1.5)}
    assert EngineContext(INDEX, "3m", CAL).stocks_ohlc(chart(T0)) == {}


def test_runner_passes_stocks_through_restart() -> None:
    bars, _ = market(3, seed=5)
    st = {"TCS": series([(b.bar_start_utc, b.open * 0.4, b.high * 0.4, b.low * 0.4, b.close * 0.4)
                         for b in bars])}  # fmt: skip
    kw: dict[str, Any] = {"instrument": INDEX, "calendar": CAL, "stocks": st}
    full = run_batch("research.ghost_map", {}, bars, "3m", **kw)
    rs = run_with_restart("research.ghost_map", {}, bars, "3m", cut=len(bars) // 2, **kw)
    assert rs.trades == full.trades and rs.plots == full.plots


def test_stock_with_some_minutes_missing_is_absent() -> None:
    """Minor fix: a stock missing any minute the index has inside the bar is n/a for that bar."""
    c = EngineContext(INDEX, "3m", CAL, stocks={
        "TCS": series([(m(0), 10, 11, 9, 10.5), (m(2), 11, 11.5, 8, 9)]),  # minute 1 missing
        "INFY": series([(m(k), 1, 2, 0.5, 1.5) for k in range(3)]),
    })  # fmt: skip
    for k in range(3):
        c.append_1m(bar(m(k)))
    assert set(c.stocks_ohlc(chart(T0))) == {"INFY"}


def test_stock_days_are_the_sessions_with_any_stock_minute() -> None:
    from nifty.db.stocks import stock_days

    d1 = datetime.fromisoformat("2026-12-01T04:00:00+00:00")
    d2 = datetime.fromisoformat("2026-12-03T04:00:00+00:00")
    got = stock_days({"TCS": series([(d1, 1, 1, 1, 1)]), "INFY": series([(d2, 1, 1, 1, 1)])},
                     CAL.session_date)  # fmt: skip
    assert got == {CAL.session_date(d1), CAL.session_date(d2)}
    assert stock_days(None, CAL.session_date) == set()

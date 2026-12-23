"""Shared heavyweight flow: signing, order book average, basket thresholds, no lookahead."""

from datetime import UTC, datetime, timedelta

import pytest

from nifty.marketdata.flow import FlowTick
from nifty.marketdata.stock_flow import (
    StockFlowBook,
    StockMinute,
    StockMinutes,
    basket_read,
    book_imbalance,
)

T0 = datetime(2026, 12, 24, 4, 0, tzinfo=UTC)
M = timedelta(minutes=1)


def day(
    n_stocks: int, buy: float, sell: float, book: float | None = None, n: int = 5
) -> StockMinutes:
    one = {f"S{i}": StockMinute(buy, sell, book) for i in range(n_stocks)}
    return {T0 + k * M: dict(one) for k in range(n)}


def test_book_signs_volume_and_averages_the_order_book() -> None:
    b = StockFlowBook()
    s = timedelta(seconds=1)
    b.add("TCS", FlowTick(T0, 100.0, 1000.0, 99.9, 100.1), 0.5)  # volume baseline only
    b.add("TCS", FlowTick(T0 + s, 100.1, 1040.0, 100.0, 100.2), 0.1)  # at the prior ask: bought
    b.add("TCS", FlowTick(T0 + 2 * s, 100.0, 1050.0, 100.0, 100.2), None)  # at the prior bid
    b.add("TCS", FlowTick(T0 + M, 100.2, 1080.0, 100.0, 100.2), -0.2)
    x = b.minutes[T0]["TCS"]
    assert (x.buy, x.sell) == (40.0, 10.0) and x.book == pytest.approx(0.3)
    assert b.minutes[T0 + M]["TCS"] == StockMinute(30.0, 0.0, -0.2)


def test_book_imbalance() -> None:
    assert book_imbalance([30, None], [10]) == pytest.approx(0.5)
    assert book_imbalance([None], []) is None


def test_basket_sides_and_missing_data() -> None:
    up = basket_read(day(6, 80, 20, 0.3), T0 + 5 * M)
    assert up is not None and up.side == 1 and up.score == pytest.approx(1.0) and up.buyers == 6
    down = basket_read(day(6, 20, 80), T0 + 5 * M)  # no depth: trades alone
    assert down is not None and down.side == -1 and down.book is None and down.sellers == 6
    flat = basket_read(day(6, 50, 50, 0.0), T0 + 5 * M)
    assert flat is not None and flat.side == 0
    assert basket_read(day(3, 80, 20), T0 + 5 * M) is None  # fewer than 4 stocks
    assert basket_read(day(6, 80, 20, n=2), T0 + 5 * M) is None  # 2 of 5 minutes
    assert basket_read({}, T0) is None


def test_basket_reads_nothing_at_or_after_its_end() -> None:
    m = day(6, 80, 20)
    m[T0 + 5 * M] = {f"S{i}": StockMinute(0, 1e9, -1.0) for i in range(6)}
    r = basket_read(m, T0 + 5 * M)
    assert r is not None and r.side == 1

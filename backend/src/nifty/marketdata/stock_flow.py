"""Buying and selling pressure in the heavyweight NIFTY stocks (pure). The one shared calculation:
the collector, engine runs (`ctx.stock_flow`) and option_advisor.py all use it.

Per stock and minute: signed volume (the futures flow's classifier) and the average 5-level order
book imbalance. `basket_read` turns the last minutes into one equal-weight reading, -1 (selling) to
+1 (buying). UNTESTED: every threshold is PROVISIONAL and no edge has been measured.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from nifty.marketdata.flow import FlowClassifier, FlowTick

WIN_MIN = 5  # minutes read together
MIN_STOCKS = 4  # fewer stocks with data: no reading
MIN_COVER = 0.6  # share of the window's minutes a stock must have
FLOW_FULL = 0.25  # (buy - sell) / volume that counts as fully one-sided
BOOK_FULL = 0.25  # (bids - asks) / book that counts as fully one-sided
FLOW_WEIGHT = 0.6  # trades; the order book gets the rest
LEAN = 0.25  # |score| from which the basket (or one stock) leans to a side


@dataclass(frozen=True)
class StockMinute:
    buy: float = 0.0
    sell: float = 0.0
    book: float | None = None  # average (bids - asks) / (bids + asks); None = no depth


StockMinutes = dict[datetime, dict[str, StockMinute]]  # 1m start (UTC) -> symbol -> minute


@dataclass(frozen=True)
class BasketRead:
    score: float  # -1..+1, equal weight
    flow: float  # average (buy - sell) / volume
    book: float | None  # average book imbalance
    n: int  # stocks with data
    buyers: int  # stocks leaning up
    sellers: int

    @property
    def side(self) -> int:
        return 1 if self.score >= LEAN else -1 if self.score <= -LEAN else 0

    @property
    def text(self) -> str:
        word = {1: "buying", -1: "selling", 0: "balanced"}[self.side]
        return f"{word} ({self.score:+.2f}); {self.buyers} up, {self.sellers} down of {self.n}"


def book_imbalance(
    bid_qty: Iterable[float | None], ask_qty: Iterable[float | None]
) -> float | None:
    b, a = sum(q or 0.0 for q in bid_qty), sum(q or 0.0 for q in ask_qty)
    return (b - a) / (b + a) if b + a > 0 else None


@dataclass
class StockFlowBook:
    """Feed each stock's ticks in time order; `minutes` is shared by reference with live runs."""

    minutes: StockMinutes = field(default_factory=dict)
    _fc: dict[str, FlowClassifier] = field(default_factory=dict)
    _bk: dict[str, tuple[datetime, float, int]] = field(default_factory=dict)  # minute, sum, n

    def add(self, symbol: str, tick: FlowTick, book: float | None) -> None:
        fc = self._fc.setdefault(symbol, FlowClassifier())
        fc.add(tick)
        m = tick.ts.replace(second=0, microsecond=0)
        t, total, n = self._bk.get(symbol, (m, 0.0, 0))
        if t != m:
            total, n = 0.0, 0
        if book is not None:
            total, n = total + book, n + 1
        self._bk[symbol] = (m, total, n)
        buy, sell = fc.minutes.get(m, (0.0, 0.0))
        self.minutes.setdefault(m, {})[symbol] = StockMinute(buy, sell, total / n if n else None)


def _clip(x: float) -> float:
    return max(-1.0, min(1.0, x))


def basket_read(
    minutes: Mapping[datetime, Mapping[str, StockMinute]], end: datetime, win: int = WIN_MIN
) -> BasketRead | None:
    """The reading over the `win` minutes that ended by `end`; None with too few stocks."""
    by: dict[str, list[StockMinute]] = {}
    for k in range(1, win + 1):
        for sym, x in minutes.get(end - timedelta(minutes=k), {}).items():
            by.setdefault(sym, []).append(x)
    flows, books, scores = [], [], []
    for xs in by.values():
        buy, sell = sum(x.buy for x in xs), sum(x.sell for x in xs)
        if len(xs) < MIN_COVER * win or buy + sell <= 0:
            continue
        f = (buy - sell) / (buy + sell)
        bs = [x.book for x in xs if x.book is not None]
        s = _clip(f / FLOW_FULL)
        if bs:
            b = sum(bs) / len(bs)
            books.append(b)
            s = FLOW_WEIGHT * s + (1 - FLOW_WEIGHT) * _clip(b / BOOK_FULL)
        flows.append(f)
        scores.append(s)
    n = len(scores)
    if n < MIN_STOCKS:
        return None
    return BasketRead(
        score=sum(scores) / n, flow=sum(flows) / n, book=sum(books) / len(books) if books else None,
        n=n, buyers=sum(s >= LEAN for s in scores), sellers=sum(s <= -LEAN for s in scores),
    )  # fmt: skip

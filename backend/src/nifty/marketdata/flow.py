"""Buyer/seller volume per minute from futures ticks (C21, pure, incremental).

Each tick's traded volume is the rise of the day's cumulative `volume_traded` since the previous
tick. It is classified with the quote rule when the previous tick carried a best bid and ask
(last price >= prior ask: buy, <= prior bid: sell), otherwise (and for prices inside the spread)
with the tick rule (price up: buy, down: sell, unchanged: the last direction). Volume that no rule
can sign (no direction yet) is split half and half. A Kite FULL tick is a snapshot, so several
trades between two snapshots are signed together by the last price: an approximation.
"""

from dataclasses import dataclass, field
from datetime import date, datetime

from nifty.timeutil import to_ist


@dataclass(frozen=True)
class FlowTick:
    ts: datetime  # exchange time (UTC)
    ltp: float
    volume: float | None  # day's cumulative traded volume
    bid: float | None = None
    ask: float | None = None


def sign_trade(
    px: float, prev_px: float | None, bid: float | None, ask: float | None, last_dir: int
) -> int:
    """+1 buy, -1 sell, 0 unknown. `bid`/`ask` are the quote BEFORE this trade."""
    if bid is not None and ask is not None and bid < ask:
        if px >= ask:
            return 1
        if px <= bid:
            return -1
    if prev_px is not None and px > prev_px:
        return 1
    if prev_px is not None and px < prev_px:
        return -1
    return last_dir


@dataclass
class FlowClassifier:
    """Feed ticks in time order; `minutes` = {1m start (UTC): [buy, sell]}."""

    minutes: dict[datetime, list[float]] = field(default_factory=dict)
    _vol: float | None = None
    _px: float | None = None
    _bid: float | None = None
    _ask: float | None = None
    _dir: int = 0
    _day: date | None = None

    def add(self, t: FlowTick) -> None:
        day = to_ist(t.ts).date()
        if t.volume is None:
            return
        if self._day != day or self._vol is None or t.volume < self._vol:
            # first tick of a day: its cumulative volume includes the pre-open, a baseline only
            self._day, self._vol, self._px, self._dir = day, t.volume, t.ltp, 0
            self._bid, self._ask = t.bid, t.ask
            return
        dv = t.volume - self._vol
        if dv > 0:
            s = sign_trade(t.ltp, self._px, self._bid, self._ask, self._dir)
            m = t.ts.replace(second=0, microsecond=0)
            bs = self.minutes.setdefault(m, [0.0, 0.0])
            if s > 0:
                bs[0] += dv
            elif s < 0:
                bs[1] += dv
            else:
                bs[0] += dv / 2
                bs[1] += dv / 2
            if s != 0:
                self._dir = s
            self._px = t.ltp
        self._vol = t.volume
        self._bid, self._ask = t.bid, t.ask


def classify(ticks: list[FlowTick]) -> dict[datetime, tuple[float, float]]:
    fc = FlowClassifier()
    for t in ticks:
        fc.add(t)
    return {m: (b, s) for m, (b, s) in fc.minutes.items()}

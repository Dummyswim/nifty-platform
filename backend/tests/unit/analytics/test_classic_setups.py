"""C19 classic setups: ORB15 + VWAP, previous-day break / reject, VWAP pullback."""

from collections.abc import Sequence
from datetime import date, timedelta

from nifty.analytics.strategy_test import (
    Signal,
    orb_vwap_signals,
    prev_day_signals,
    session_vwap,
    vwap_pullback_signals,
)
from nifty.contracts import Bar
from tests.helpers import CAL, bar

D1, D2 = date(2026, 10, 5), date(2026, 10, 6)


def _day(d: date, path: Sequence[tuple[float, float, float, float]], step: int = 5) -> list[Bar]:
    t0 = CAL.session_bounds(d)[0]
    return [bar(t0 + timedelta(minutes=step * i), *p) for i, p in enumerate(path)]


def _opened(d: date):  # type: ignore[no-untyped-def]
    return CAL.session_bounds(d)[0]


def test_vwap_resets_each_session_and_uses_futures_volume() -> None:
    bars = _day(D1, [(10, 12, 8, 10)]) + _day(D2, [(20, 22, 18, 20)])
    sess = [D1, D2]
    assert session_vwap(bars, sess) == [10.0, 20.0]  # no futures volume: TWAP
    # 1m bars hlc3 10 and 40; futures volume 3 and 1 -> (30 + 40) / 4 = 17.5 (TWAP would be 25)
    t0 = CAL.session_bounds(D1)[0]
    b1 = [bar(t0, 10, 12, 8, 10), bar(t0 + timedelta(minutes=1), 40, 42, 38, 40)]
    fut = {t0: 3.0, t0 + timedelta(minutes=1): 1.0}
    assert session_vwap(b1, [D1, D1], fut) == [10.0, 17.5]
    # a missing futures minute leaves that bar out of the weights
    assert session_vwap(b1, [D1, D1], {t0: 3.0}) == [10.0, 10.0]


def test_orb_long_once_above_range_and_vwap() -> None:
    # 5m bars: 09:15, 09:20, 09:25 form the range 95-105; 09:30 closes 106 (> high, > VWAP)
    path = [(100, 105, 95, 100), (100, 104, 96, 101), (101, 103, 97, 102),
            (102, 107, 101, 106), (106, 110, 105, 109), (109, 109, 90, 92)]  # fmt: skip
    bars = _day(D1, path)
    sigs = orb_vwap_signals(bars, [D1] * len(bars), _opened)
    assert sigs == [Signal(3, "long"), Signal(5, "short")]  # bar 5 closes below 95 and VWAP


def test_prev_day_break_and_reject() -> None:
    day1 = _day(D1, [(100, 110, 95, 105), (105, 108, 96, 100)])  # PDH 110, PDL 95
    brk = _day(D2, [(105, 109, 104, 108), (108, 112, 107, 111), (111, 113, 110, 112)])
    bars, sess = day1 + brk, [D1] * 2 + [D2] * 3
    assert prev_day_signals(bars, sess, "break") == [Signal(3, "long")]  # first close > 110
    rej = _day(D2, [(105, 109, 104, 108), (108, 112, 107, 109), (109, 111, 106, 107)])
    bars, sess = day1 + rej, [D1] * 2 + [D2] * 3
    assert prev_day_signals(bars, sess, "reject") == [Signal(3, "short")]  # pokes 110, closes 109


def test_vwap_pullback_long_in_uptrend() -> None:
    up: list[tuple[float, float, float, float]] = [
        (100 + 2 * i, 102 + 2 * i, 99 + 2 * i, 101 + 2 * i) for i in range(8)
    ]
    vw = session_vwap(_day(D1, up), [D1] * 8)
    # bar 8 dips to VWAP and closes back above it
    dip = (115.0, 116.0, vw[-1] - 3, 116.0)
    bars = _day(D1, [*up, dip])
    sigs = vwap_pullback_signals(bars, [D1] * len(bars))
    assert sigs == [Signal(8, "long")]

"""nifty.engines.gti.patterns: GTI M / W (T-03, T-05, T-06)."""

from collections.abc import Sequence
from typing import Any

import pytest

from nifty.engines.gti.patterns import GtiMW, MWFound

OHLC = tuple[float, float, float, float]


def _path(closes: Sequence[float]) -> list[OHLC]:
    """1-pt-wide bars around each close (open = close)."""
    return [(c, c + 1, c - 1, c) for c in closes]


def _run(
    det: Any, bars: Sequence[OHLC], atr: float = 10.0, start: int = 0
) -> list[tuple[int, Any]]:
    out = []
    for i, (o, h, lo, c) in enumerate(bars, start):
        out += [(i, f) for f in det.step(f"t{i}", o, h, lo, c, atr)]
    return out


# ---- M (T-03): small swing, then a bigger one; equal tops are fake ---------------------------
def test_m_small_then_big_fires_on_neck_close() -> None:
    # low0 99 (bar 1), top1 111 (bar 3), neck 103 (bar 5), top2 126 (bar 7): A1 12, A2 23
    bars = _path([106, 100, 105, 110, 107, 104, 115, 125, 118, 110]) + [(102, 103, 101, 102)]
    found = _run(GtiMW(), bars)
    assert [i for i, _ in found] == [10]
    f = found[0][1]
    assert isinstance(f, MWFound) and f.top and not f.fake and f.neck == 103
    assert [p for _, p in f.pts] == [99, 111, 103, 126, 103]
    assert _run(GtiMW(), bars[:-1]) == []


def test_equal_tops_are_fake_m() -> None:
    bars = _path([106, 100, 105, 110, 107, 104, 108, 111, 107, 104]) + [(102, 103, 101, 102)]
    ((i, f),) = _run(GtiMW(), bars)
    assert i == 10 and f.top and f.fake


def test_m_needs_both_short_window_and_ratio() -> None:
    slow = [106, 100, 103, 105, 108, 110, 107, 105, 104, 107, 110, 115, 125, 118, 110, 102]
    assert _run(GtiMW(), _path(slow)) == []  # 11 bars from low0 to top2 (> 8)
    flat = [106, 100, 105, 110, 107, 104, 110, 116.4, 112, 106, 102]
    assert _run(GtiMW(), _path(flat)) == []  # A2 = 1.2 x A1


# ---- W (T-05): the third attempt at the low holds; two attempts = fake ------------------------
W_HEAD: list[OHLC] = [
    (108, 110, 105, 106),
    (106, 107, 100, 103),  # attempt 1: low 100
    (103, 106, 102, 105),
    (105, 106, 100.8, 102),  # attempt 2
    (102, 108, 101.5, 104),  # the neckline high 108
]


def test_three_attempt_w() -> None:
    bars = [*W_HEAD, (104, 105, 99.5, 101), (101, 104, 100, 103), (103, 110, 102, 109)]
    found = _run(GtiMW(), bars)
    assert [i for i, _ in found] == [7]
    f = found[0][1]
    assert not f.top and not f.fake and f.neck == 108 and f.low == 100
    assert [p for _, p in f.pts] == [100, 107, 100.8, 108, 99.5, 108]


def test_two_attempt_w_is_fake() -> None:
    ((i, f),) = _run(GtiMW(), [*W_HEAD, (104, 110, 103, 109)])
    assert i == 5 and not f.top and f.fake


def test_w_series_dies_on_close_below_l() -> None:
    bars = [*W_HEAD, (104, 105, 98.9, 99.0), (99, 104, 99, 103), (103, 110, 102, 109)]
    assert _run(GtiMW(), bars) == []


def test_w_shark_flag() -> None:
    bars = [
        (103, 104, 101, 102), (102, 103, 101.5, 102.5), (102.5, 103, 102, 102.8),
        (102.8, 103, 99.5, 102),  # sweeps the 101 low and closes back above: attempt 1
        (102, 104, 100.5, 103), (103, 104, 100, 101), (101, 103, 100.5, 102),
        (102, 105, 101, 104.5),
    ]  # fmt: skip
    ((i, f),) = _run(GtiMW(), bars)
    assert i == 7 and f.shark and f.fake


def test_state_roundtrip() -> None:
    bars = [*W_HEAD, (104, 105, 99.5, 101), (101, 104, 100, 103), (103, 110, 102, 109)]
    full = _run(GtiMW(), bars)
    for k in range(1, len(bars)):
        a = GtiMW()
        head = _run(a, bars[:k])
        b = GtiMW()
        b.load(a.state())
        assert head + _run(b, bars[k:], start=k) == full


def test_last_swings_exposed() -> None:
    det = GtiMW()
    _run(det, W_HEAD)
    assert det.last_low == 100.8 and det.last_high != det.last_high  # no confirmed high yet
    _run(det, [(104, 105, 101, 103)])
    assert det.last_high == pytest.approx(108)

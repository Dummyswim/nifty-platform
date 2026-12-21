"""nifty.engines.gti.patterns: GTI M / W (T-03, T-05, T-06), flags, stall, double trap."""

import math
from collections.abc import Sequence
from typing import Any

import pytest

from nifty.engines.gti.patterns import DoubleTrap, Flags, GtiMW, Mark, MWFound, stall_kind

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


# ---- flags (T-01, T-02), stall (T-08), double trap (T-09) -------------------------------------
FLAG3: list[OHLC] = [(100, 108.5, 99.5, 108), (108, 116.5, 107.5, 116), (116, 124.5, 115.5, 124)]
BEAR = (124, 126, 118, 119)  # structure read -1
QUIET = (124, 125, 123, 124)  # read 0


def _flags(bars: Sequence[OHLC], det: Flags | None = None, start: int = 0) -> list[Mark]:
    det = det or Flags()
    return [m for i, b in enumerate(bars, start) for m in det.step(f"t{i}", *b)]


def test_three_flag_returns_toward_origin() -> None:
    (m,) = _flags([*FLAG3, BEAR])
    assert (m.rule, m.kind, m.t, m.d, m.target, m.t0) == ("T-01", "3-flag", "t3", -1, 100, "t0")
    assert _flags([*FLAG3, *[QUIET] * 5, BEAR]) == []  # 6 bars after the flag: too late


def test_four_flag_needs_equal_ranges() -> None:
    even = [(100, 110, 100, 108), (108, 119, 108, 117), (117, 127, 117, 125), (125, 134, 125, 132)]
    marks = [m for m in _flags(even) if m.kind == "4-flag"]
    assert [(m.rule, m.t, m.d, m.target) for m in marks] == [("T-02", "t3", -1, 100)]
    uneven = [
        (100, 104, 100, 103),
        (103, 113, 103, 111),
        (111, 127, 111, 125),
        (125, 135, 125, 133),
    ]
    assert [m for m in _flags(uneven) if m.kind == "4-flag"] == []


def test_stall_kinds() -> None:
    assert stall_kind([(100, 110, 90, 105), (104, 108, 95, 103)]) == "inside"
    assert stall_kind([(100, 110, 95, 105), (105, 108, 98, 99.7)]) == "equal bodies"
    diamond = [(100, 102, 98, 101), (101, 104, 96, 102), (102, 106, 94, 100),
               (100, 105, 95, 101), (101, 103, 97, 102)]  # fmt: skip
    assert stall_kind(diamond) == "diamond"
    assert stall_kind([(100, 105, 99, 104), (104, 110, 103, 109)]) is None


def _trap(bars: Sequence[tuple[float, float, float]], det: DoubleTrap | None = None) -> list[Mark]:
    det = det or DoubleTrap()
    out = [det.step(f"t{i}", h, lo, c, [100.0], [120.0], 0.5) for i, (h, lo, c) in enumerate(bars)]
    return [m for m in out if m is not None]


PLAIN = (110.0, 108.0, 109.0)


def test_double_trap_low_then_high() -> None:
    low_trap, high_trap = (102.0, 98.5, 101.0), (121.0, 115.0, 119.0)
    (m,) = _trap([low_trap, *[PLAIN] * 5, high_trap])
    assert (m.rule, m.t, m.d, m.t0) == ("T-09", "t6", -1, "t0") and math.isnan(m.target)
    assert _trap([low_trap, *[PLAIN] * 24, high_trap]) == []
    assert _trap([low_trap, *[PLAIN] * 3, low_trap]) == []


def test_flags_and_trap_state_roundtrip() -> None:
    bars = [*FLAG3, BEAR]
    full = _flags(bars)
    for k in range(1, len(bars)):
        a = Flags()
        head = _flags(bars[:k], a)
        b = Flags()
        b.load(a.state())
        assert head + _flags(bars[k:], b, start=k) == full
    a2 = DoubleTrap()
    _trap([(102.0, 98.5, 101.0), PLAIN], a2)
    b2 = DoubleTrap()
    b2.load(a2.state())
    (m,) = [x for x in [b2.step("t2", 121.0, 115.0, 119.0, [100.0], [120.0], 0.5)] if x]
    assert m.d == -1 and m.t0 == "t0"


def test_w_survives_bounces_between_attempts() -> None:
    # each attempt is followed by a bounce above the attempt-1 bar's high; the neck is the
    # highest high between the attempts (105), broken only by the last bar
    bars = [
        (104, 105, 102, 103), (101.5, 102, 100, 101), (101, 103.5, 100.5, 103),
        (103, 104, 101, 101.5), (101.5, 102, 100.4, 101), (101, 104.5, 100.6, 104),
        (104, 105, 101, 101.5), (101.5, 102, 100.2, 101), (101, 104, 100.5, 103.5),
        (103.5, 110, 103, 109.5),
    ]  # fmt: skip
    ((i, f),) = _run(GtiMW(), bars)
    assert i == 9 and not f.top and not f.fake and f.neck == 105


def test_four_flag_needs_bodies() -> None:
    # four equal 10-pt ranges, one colour, but 20 % bodies: not a flag
    thin = [(100, 108, 98, 102), (102, 110, 100, 104), (104, 112, 102, 106), (106, 114, 104, 108)]
    assert [m for m in _flags(thin) if m.kind == "4-flag"] == []

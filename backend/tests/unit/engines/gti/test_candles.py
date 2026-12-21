"""nifty.engines.gti.candles: geometry, structure read, GTI candle shapes, OHLC proxy colour."""

import math

import pytest

from nifty.engines.gti.candles import (
    BELAN,
    DOJI,
    HAMMER,
    MASTER_DOJI,
    STAR,
    STRONG_DOJI,
    ShapeParams,
    geom,
    gti_shape,
    proxy_color,
    structure_read,
)
from nifty.engines.zone_reader.rules import BUY, OPERATOR, SELL

SP = ShapeParams()
NAN = math.nan


def _read(o: float, h: float, lo: float, c: float) -> int:
    return structure_read(geom(o, h, lo, c), (c > o) - (c < o))


def test_geom_and_read() -> None:
    g = geom(100, 110, 90, 108)
    assert (g.r, g.body, g.top, g.bot, g.uw, g.lw, g.mid) == (20, 8, 108, 100, 2, 10, 100)
    assert g.bf == pytest.approx(0.4)
    assert _read(100, 110, 90, 108) == 1  # lower wick 8 pts longer than the upper (>= 0.3 R)
    assert _read(110, 110.5, 99.5, 100.5) == -1  # money candle down
    assert _read(100, 107, 97, 104) == 0  # 40 % body, equal wicks


def test_zero_range_bar() -> None:
    assert geom(5, 5, 5, 5).bf == 0
    assert _read(5, 5, 5, 5) == 0
    assert gti_shape(5, 5, 5, 5, 1, 1, 0, [], SP) is None


def test_hammer_needs_size_and_a_not_too_long_wick() -> None:
    assert gti_shape(106, 109, 90, 108, 10, 10, 0, [], SP) == HAMMER
    assert gti_shape(106, 109, 90, 108, 13, 10, 0, [], SP) is None  # 19 < 1.5 x 13
    assert gti_shape(107, 110, 89, 109.5, 10, 10, 0, [], SP) is None  # wick 86 % of range
    assert gti_shape(93, 109, 90, 91, 10, 10, 0, [], SP) == STAR


def test_inverted_hammer_is_never_a_hammer() -> None:
    assert gti_shape(91, 109, 90, 93, 10, 10, 0, [], SP) != HAMMER


def test_doji_kinds() -> None:
    assert gti_shape(100, 105, 95, 100.5, 5, 10, 1.5, [], SP) == STRONG_DOJI
    assert gti_shape(100, 101, 99, 100.1, 5, 10, 1.5, [1, 1, 1], SP) == MASTER_DOJI
    assert gti_shape(100, 101, 99, 100.1, 5, 10, 1.5, [1, -1, 1], SP) == DOJI


def test_belan() -> None:
    assert gti_shape(93.5, 100, 90, 97, 5, 10, 0, [], SP) == BELAN


def test_gti_shape_during_warmup_is_none() -> None:
    assert gti_shape(106, 109, 90, 108, NAN, NAN, NAN, [], SP) is None


def test_proxy_color() -> None:
    assert proxy_color(100, 109, 99, 108, 5) == BUY
    assert proxy_color(108, 109, 99, 100, 5) == SELL
    assert proxy_color(100, 106, 96, 102, 4) == OPERATOR
    assert proxy_color(100, 109, 99, 108, NAN) == 0

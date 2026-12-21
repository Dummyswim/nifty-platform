"""GTI institutional-candle detectors (I-02..I-12) used by `pine.flow_candles`."""

import math
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from nifty.engines.gti.flow import (
    BLACK,
    BLUE,
    YELLOW,
    BubbleCheck,
    Cluster,
    EndOfLeg,
    Fb,
    Fuel,
    Retest,
    Trap,
    TwoBlack,
    YellowLock,
)  # fmt: skip

T0 = datetime(2026, 11, 2, 3, 45, tzinfo=UTC)  # 09:15 IST
N = math.nan


def fb(i: int, o: float, h: float, lo: float, c: float, col: int = 0, zd: float = 0.0,
       zv: float = 0.0, step: int = 1) -> Fb:  # fmt: skip
    return Fb(T0 + timedelta(minutes=i * step), o, h, lo, c, col, zd, zv)


def flat(i: int, p: float = 100.0, col: int = 0, **kw: Any) -> Fb:
    return fb(i, p, p + 1, p - 1, p, col, **kw)


# ---- I-02 yellow lock ---------------------------------------------------------------------------
def test_yellow_locks_90_minutes_then_marks_the_box_and_its_break() -> None:
    d = YellowLock(90)
    hits = d.step(fb(0, 100, 103, 97, 100, YELLOW))
    for i in range(1, 90):
        hits += d.step(flat(i, 100))
    assert hits == []
    box = d.step(flat(90, 100))  # first bar at/after the lock end: box known, no break yet
    assert [(h.kind, h.extra["top"], h.extra["bot"]) for h in box] == [("lock", 103, 97)]
    assert box[0].t0 == T0 and box[0].extra["t1"] == T0 + timedelta(minutes=89)
    up = d.step(fb(91, 102, 104, 101, 103.5))
    assert [(h.kind, h.side) for h in up] == [("lock_break", 1)]
    assert d.step(fb(92, 102, 105, 90, 103)) == []  # one break per lock


def test_no_yellow_no_lock_and_a_bar_through_both_sides_is_a_whipsaw() -> None:
    d = YellowLock(90)
    assert all(d.step(flat(i)) == [] for i in range(200))
    d.step(fb(0, 100, 103, 97, 100, YELLOW, step=5))
    for i in range(1, 18):  # 5m bars: the lock is time, not a bar count
        d.step(flat(i, 100, step=5))
    assert [h.kind for h in d.step(flat(18, 100, step=5))] == ["lock"]
    assert [(h.kind, h.side) for h in d.step(fb(19, 100, 104, 96, 100, step=5))] == [
        ("lock_break", 0)
    ]


def test_a_second_yellow_inside_the_lock_does_not_restart_it() -> None:
    d = YellowLock(90)
    d.step(fb(0, 100, 103, 97, 100, YELLOW))
    d.step(fb(30, 100, 101, 99, 100, YELLOW))
    assert [h.kind for h in d.step(flat(90))] == ["lock"]


# ---- I-03 / I-04 trapped sellers and buyers -------------------------------------------------------
def test_black_at_a_buy_zone_with_no_fall_traps_sellers() -> None:
    d = Trap(3, eps_atr=0.05)
    assert d.step(fb(0, 100, 101, 95, 96, BLACK), "buy", atr=20) == []
    assert d.step(flat(1, 97), "buy", 20) == [] and d.step(flat(2, 97), None, 20) == []
    hit = d.step(fb(3, 97, 98, 94.5, 97), None, 20)  # 94.5 >= 95 - 1: no fall
    assert [(h.kind, h.side, h.extra["from"]) for h in hit] == [("trap", 1, T0)]


def test_a_low_below_the_black_bar_cancels_the_trap_and_blue_at_sell_traps_buyers() -> None:
    d = Trap(3, eps_atr=0.05)
    d.step(fb(0, 100, 101, 95, 96, BLACK), "buy", 20)
    d.step(fb(1, 96, 97, 93.9, 96), "buy", 20)  # below 95 - 1
    assert d.step(flat(2, 97), None, 20) == [] and d.step(flat(3, 97), None, 20) == []
    d.step(fb(10, 96, 105, 95, 104, BLUE), "sell", 20)
    for i in (11, 12):
        assert d.step(flat(i, 103), None, 20) == []
    assert [(h.kind, h.side) for h in d.step(flat(13, 103), None, 20)] == [("trap", -1)]
    assert d.step(fb(20, 100, 101, 95, 96, BLACK), "sell", 20) == []  # black at sell: no trap
    assert all(d.step(flat(i, 97), None, 20) == [] for i in (21, 22, 23))


# ---- I-05 / I-06 fuel and three blacks ----------------------------------------------------------
def test_three_blacks_in_a_buy_zone_visit_then_a_body_close_above_fires() -> None:
    d = Fuel(3)
    counts = []
    for i, top in enumerate((101.0, 102.0, 100.5)):
        counts += d.step(fb(i, top, top + 0.5, 99, top - 1, BLACK), "buy")
    assert [(h.kind, h.extra["n"]) for h in counts] == [("fuel_n", 1), ("fuel_n", 2), ("fuel_n", 3)]
    assert d.step(fb(3, 100, 102.5, 99, 102), None) == []  # 102 is not above 102
    hit = d.step(fb(4, 101, 103, 100, 102.5), None)
    assert [(h.kind, h.side, h.extra["level"]) for h in hit] == [("fuel", 1, 102.0)]
    assert d.step(fb(5, 101, 104, 100, 103.5), None) == []  # once per visit


def test_two_blacks_do_not_fire_and_a_new_visit_resets_the_count() -> None:
    d = Fuel(3)
    d.step(fb(0, 101, 101.5, 99, 100, BLACK), "buy")
    d.step(fb(1, 101, 101.5, 99, 100, BLACK), "buy")
    d.step(flat(2, 105), None)  # left the zone
    hits = d.step(fb(3, 101, 101.5, 99, 100, BLACK), "buy")  # new visit
    assert [h.extra["n"] for h in hits] == [1]
    assert d.step(fb(4, 101, 110, 100, 109), None) == []
    for i, top in enumerate((99.0, 99.5, 98.0), start=10):  # mirror: blues at a sell zone
        d.step(fb(i, top - 1, top, top - 2, top, BLUE), "sell")
    assert [(h.kind, h.side, h.extra["level"]) for h in d.step(fb(13, 98, 98, 96, 96.5), None)] == [
        ("fuel", -1, 97.0)
    ]


# ---- I-09 LVT / ST --------------------------------------------------------------------------------
def test_lvt_on_a_quiet_retest_of_support_after_leaving_it() -> None:
    d = Retest(retest_atr=0.5, touch_atr=0.15, lvt_zv=-0.5, st_zd=1.0)
    d.set_fixed([100.0])
    assert d.step(flat(0, 112), 20, False) == []  # low 111 >= 100 + 10: left it upward
    hit = d.step(fb(1, 104, 105, 100.5, 102, zv=-0.8), 20, False)
    assert [(h.kind, h.side, h.p) for h in hit] == [("lvt", 1, 100.0)]
    assert d.step(fb(2, 104, 105, 100.5, 102, zv=-0.8), 20, False) == []  # needs to leave again


def test_no_lvt_on_heavy_volume_or_without_leaving_and_st_at_a_sell_zone() -> None:
    d = Retest(retest_atr=0.5, touch_atr=0.15, lvt_zv=-0.5, st_zd=1.0)
    d.set_fixed([100.0])
    d.step(flat(0, 112), 20, False)
    assert d.step(fb(1, 104, 105, 100.5, 102, zv=0.5), 20, False) == []
    d.step(flat(2, 105), 20, False)  # low 104: not 10 away
    assert d.step(fb(3, 104, 105, 100.5, 102, zv=-0.8), 20, False) == []
    st = d.step(fb(4, 200, 201, 199, 200, zd=0.4, zv=-0.6), 20, True)
    assert [(h.kind, h.p) for h in st] == [("st", 201)]
    assert d.step(fb(5, 200, 201, 199, 200, zd=0.4, zv=-0.6), 20, True) == []  # once per visit
    assert d.step(fb(6, 200, 201, 199, 200, zd=1.5, zv=-0.6), 20, False) == []


def test_added_levels_from_blue_bars_retest_from_below_as_st() -> None:
    d = Retest(retest_atr=0.5, touch_atr=0.15, lvt_zv=-0.5, st_zd=1.0)
    d.add_level(120.0)
    d.step(flat(0, 105), 20, False)  # high 106 <= 120 - 10: left it downward
    assert [(h.kind, h.p) for h in d.step(fb(1, 117, 119, 116, 118, zv=-1), 20, False)] == [
        ("st", 120.0)
    ]


# ---- I-10 Buying End / Selling End ----------------------------------------------------------------
def _leg_up(d: EndOfLeg) -> list[Any]:
    out = []
    for i, p in enumerate((105, 103, 101, 100, 101, 103, 105, 107, 109)):
        out += d.step(flat(i, p, zd=0.0))
    return out


def test_buying_end_on_a_new_high_with_a_climax_wick() -> None:
    d = EndOfLeg(swing_len=3, look=5, div=1.0, wick=0.4, k=2.0)
    swings = _leg_up(d)
    assert [(h.kind, h.p) for h in swings] == [("swing_lo", 99)]
    hit = d.step(fb(9, 109, 120, 108, 110, zv=2.5))  # upper wick 10 of range 12
    assert [(h.kind, h.side) for h in hit] == [("be", -1)]


def test_no_end_without_climax_or_divergence_and_selling_end_mirrors() -> None:
    d = EndOfLeg(swing_len=3, look=5, div=1.0, wick=0.4, k=2.0)
    _leg_up(d)
    assert d.step(fb(9, 109, 120, 108, 110, zv=1.0)) == []
    assert d.step(fb(10, 119, 121, 118.5, 120.5, zv=2.5)) == []  # no wick
    d2 = EndOfLeg(swing_len=3, look=5, div=1.0, wick=0.4, k=2.0)
    for i, p in enumerate((95, 97, 99, 100, 99, 97, 95, 93, 91)):
        d2.step(flat(i, p))
    assert [(h.kind, h.side) for h in d2.step(fb(9, 91, 92, 80, 90, zv=2.5))] == [("se", 1)]


def test_buying_end_on_delta_divergence_against_the_last_swing_high() -> None:
    d = EndOfLeg(swing_len=3, look=5, div=1.0, wick=0.4, k=2.0)
    path = (100, 102, 104, 110, 104, 102, 100, 102, 104, 106, 108)
    for i, p in enumerate(path):
        d.step(flat(i, p, zd=3.0 if p == 110 else 0.0))
    assert [(h.kind, h.side) for h in d.step(flat(11, 112, zd=1.5))] == [("be", -1)]


# ---- I-07 / I-08 bubble valid and session net -----------------------------------------------------
def test_bubble_valid_from_the_next_bar_and_net_bias() -> None:
    d = BubbleCheck(bias_min=2)
    assert d.step(flat(0, col=0), tier=2, buying=True) == []  # waits for bar i+1
    ok = d.step(flat(1, col=BLUE), tier=0, buying=False)
    assert [(h.kind, h.t0, h.extra["valid"], h.extra["net"]) for h in ok] == [
        ("bubble_ok", T0, True, 2)
    ]
    assert d.bias == 1
    bad = d.step(flat(2, col=BLUE), tier=1, buying=False)  # sell bubble on a blue bar
    assert bad == []
    out = d.step(flat(3, col=0), tier=0, buying=False)
    assert [(h.extra["valid"], h.extra["net"]) for h in out] == [(False, 2)]


def test_bubble_valid_from_the_bar_before_and_reset_drops_pending() -> None:
    d = BubbleCheck(bias_min=2)
    d.step(flat(0, col=BLACK), tier=0, buying=False)
    hit = d.step(flat(1, col=0), tier=1, buying=False)
    assert [(h.extra["valid"], h.extra["net"]) for h in hit] == [(True, -1)]
    assert d.bias == 0
    d.step(flat(2, col=0), tier=3, buying=True)
    d.reset()
    assert d.step(flat(3, col=BLUE), tier=0, buying=False) == [] and d.net == 0


# ---- I-11 clusters -----------------------------------------------------------------------------
def test_two_bull_bars_close_together_make_a_bull_cluster_once() -> None:
    d = Cluster(bars=5, span_atr=0.5)
    assert d.step(flat(0, 100), 1, 0, atr=20) == []
    assert d.step(flat(1, 100), 0, 0, 20) == []
    hit = d.step(flat(2, 102), 2, 0, 20)  # two signals on one bar count as one bar
    assert [(h.kind, h.side) for h in hit] == [("cluster", 1)]
    assert d.step(flat(3, 101), 1, 0, 20) == []  # already a cluster in this span


def test_mixed_cluster_is_sideways_and_a_wide_span_is_none() -> None:
    d = Cluster(bars=5, span_atr=0.5)
    d.step(flat(0, 100), 1, 0, 20)
    assert [(h.kind, h.side) for h in d.step(flat(1, 101), 0, 1, 20)] == [("cluster", 0)]
    w = Cluster(bars=5, span_atr=0.5)
    w.step(flat(0, 100), 1, 0, 20)
    assert w.step(flat(1, 120), 1, 0, 20) == []  # span 22 > 10
    assert w.step(flat(7, 120), 1, 0, 20) == []  # still too wide


# ---- I-12 two blacks ----------------------------------------------------------------------------
def _pair(d: TwoBlack) -> None:
    d.step(fb(0, 110, 111, 104, 105, BLACK), 0, 20)  # mid 107.5
    d.step(fb(1, 105, 106, 100, 101, BLACK), 0, 20)  # lo2 100, hi2 111, l_k2 100


def test_two_blacks_then_a_sweep_and_close_back() -> None:
    d = TwoBlack(bars=20, eps_atr=0.05)
    _pair(d)
    assert d.step(flat(2, 103), 0, 20) == []
    hit = d.step(fb(3, 101, 102, 98.5, 101), 0, 20)
    assert [(h.kind, h.extra["branch"]) for h in hit] == [("two_black", "sweep")]
    assert d.step(fb(4, 101, 112, 100, 111.5), 0, 20) == []  # one branch per pair


def test_two_blacks_sell_on_rise_retrace_and_timeout() -> None:
    d = TwoBlack(bars=20, eps_atr=0.05)
    _pair(d)
    assert d.step(fb(2, 103, 106, 102, 103), 1, 20) == []  # read +1: not a sell on rise
    hit = d.step(fb(3, 104, 106, 102, 102.5), -1, 20)
    assert [h.extra["branch"] for h in hit] == ["sell_on_rise"]
    _pair(d)
    assert [h.extra["branch"] for h in d.step(fb(2, 105, 112, 104, 111.5), 0, 20)] == ["retrace"]
    _pair(d)
    assert all(d.step(flat(i, 109), 0, 20) == [] for i in range(2, 30))
    assert d.step(fb(30, 105, 112, 104, 111.5), 0, 20) == []


# ---- state / load ---------------------------------------------------------------------------------
def test_every_detector_restores_mid_stream() -> None:
    def feed(d: Any, b: Fb) -> list[Any]:
        if isinstance(d, YellowLock):
            return d.step(b)
        if isinstance(d, Trap):
            return d.step(b, "buy" if b.lo < 100 else None, 20)
        if isinstance(d, Fuel):
            return d.step(b, "buy" if b.lo < 100 else "sell" if b.h > 110 else None)
        if isinstance(d, Retest):
            return d.step(b, 20, b.h > 110)
        if isinstance(d, EndOfLeg):
            return d.step(b)
        if isinstance(d, BubbleCheck):
            return d.step(b, b.col % 2 + 1, b.c > b.o)
        if isinstance(d, Cluster):
            return d.step(b, int(b.col == BLUE), int(b.col == BLACK), 20)
        b = b._replace(col=BLACK if b.c < b.o else 0)  # runs of blacks
        hits: list[Any] = d.step(b, 1 if b.c > b.o else -1, 20)
        return hits

    bars = []
    for i in range(160):
        p = 105 + 8 * math.sin(i / 6)
        o, c = p, p + math.cos(i / 3) * 2
        bars.append(fb(i, o, max(o, c) + 1, min(o, c) - 1, c, (i * 7) % 4, math.sin(i) * 3,
                       math.cos(i / 2) * 3))  # fmt: skip
    makers: list[Callable[[], Any]] = [lambda: YellowLock(20), lambda: Trap(3, 0.05), lambda: Fuel(3),
              lambda: Retest(0.5, 0.15, -0.5, 1.0), lambda: EndOfLeg(3, 5, 1.0, 0.4, 2.0),
              lambda: BubbleCheck(2), lambda: Cluster(5, 0.5), lambda: TwoBlack(20, 0.05)]  # fmt: skip
    for make in makers:
        full, a = make(), make()
        if isinstance(full, Retest):
            full.set_fixed([100.0, 110.0])
            a.set_fixed([100.0, 110.0])
        want = [feed(full, b) for b in bars]
        got = [feed(a, b) for b in bars[:70]]
        b2 = make()
        b2.load(a.state())
        got += [feed(b2, b) for b in bars[70:]]
        assert got == want, type(full).__name__
        assert any(want), type(full).__name__

"""Ghost Map step 1b setups: each fires on a hand-built bar sequence with the brief's levels."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

from nifty.engines.ghost_map.gaps import GapHit
from nifty.engines.ghost_map.params import GhostParams
from nifty.engines.ghost_map.setups import Cand, Ctx, Setups, next_down, next_up
from nifty.engines.gti.codes import HAMMER, STRONG_DOJI
from nifty.engines.gti.flow import Hit
from nifty.engines.gti.patterns import Mark, MWFound

T0 = datetime(2026, 8, 3, 3, 45, tzinfo=UTC)
NAN = float("nan")
ZONES = [(80.0, 85.0), (115.0, 120.0), (140.0, 145.0)]
BASE = Ctx(
    n=0, t=T0, first=False, o=100.0, h=101.0, lo=99.0, c=100.0, atr=10.0, eps=0.5, col=0,
    read=0, shape=None, pin=0, at_buy=False, at_sell=False, side=0, comp=None, zones=ZONES,
    buy_zones=[(80.0, 85.0)], cpr=None, marks=[], found=[], gaps=[], leg_hi_prev=NAN,
    prev_c=100.0, sl_price=NAN, sh_price=NAN, supports=[], resists=[],
    dem=[(80.0, 85.0)], sup=[(115.0, 120.0), (140.0, 145.0)], win_end=T0 + timedelta(hours=2),
    stopped=None, tick=[],
)  # fmt: skip


def cx(n: int = 0, **kw: Any) -> Ctx:
    return replace(BASE, n=n, t=T0 + timedelta(minutes=3 * n), **kw)


def run(rows: list[Ctx], **params: Any) -> list[Cand]:
    s = Setups(GhostParams.model_validate(params))
    out: list[Cand] = []
    for x in rows:
        out = s.step(x)
    return out


def one(rows: list[Ctx], setup: str, **params: Any) -> Cand:
    got = [c for c in run(rows, **params) if c.setup == setup]
    assert len(got) == 1, got
    return got[0]


def test_next_zone_up_and_down() -> None:
    assert next_up(100.0, ZONES, 0.5) == 115.0 and next_down(100.0, ZONES, 0.5) == 85.0
    assert next_up(150.0, ZONES, 0.5) != next_up(150.0, ZONES, 0.5)  # NaN: no zone above


def test_x01_and_x02_first_candle_in_compression() -> None:
    comp = {"on": True, "type": "ZONE", "bot": 98.0, "top": 103.0}
    c = one([cx(first=True, comp=comp, side=1, col=1, h=102.0)], "X-01")
    assert (c.d, c.entry, c.trigger, c.stop, c.target, c.kind) == (1, "stop", 102.05, 96.0,
                                                                     115.0, "BREAK")  # fmt: skip
    assert c.until_window
    c = one([cx(first=True, comp=comp, side=-1, col=2, lo=99.0)], "X-02")
    assert (c.d, c.trigger, c.stop, c.target) == (-1, 98.95, 123.95, 85.0)
    assert run([cx(comp=comp, side=1, col=1)]) == []


def test_x03_zone_to_zone_close_stop() -> None:
    c = one([cx(col=1), cx(1, prev_c=114.0, c=121.0, h=122.0, lo=113.0, side=1)], "X-03")
    assert (c.d, c.entry, c.stop, c.close_stop, c.target) == (1, "next", 113.0, 115.0, 140.0)


def test_x05_double_trap() -> None:
    m = Mark("T-09", "double trap", T0.isoformat(), 100.0, 1, NAN, T0.isoformat())
    c = one([cx(marks=[m], h=101.0, lo=97.0)], "X-05")
    assert (c.d, c.trigger, c.stop, c.target, c.kind) == (1, 101.0, 95.0, 115.0, "FADE")


def test_x06_strong_weak_failed_break_near_support() -> None:
    rows = [cx(0, o=110.0, h=110.5, lo=97.5, c=98.0), cx(1, o=98.0, h=99.0, lo=96.0, c=97.0),
            cx(2, o=97.0, h=97.5, lo=95.0, c=96.0, supports=[94.8])]  # fmt: skip
    c = one(rows, "X-06")
    assert (c.d, c.trigger, c.stop, c.target) == (1, 99.0, 93.0, 149.0)
    rows[2] = replace(rows[2], supports=[50.0])
    assert [x for x in run(rows) if x.setup == "X-06"] == []


def test_x09_hammer_on_the_cpr_at_support() -> None:
    c = one([cx(shape=HAMMER, cpr=(99.0, 101.0), at_buy=True, h=102.0, lo=97.0)], "X-09")
    assert (c.d, c.trigger, c.stop, c.target) == (1, 102.0, 95.0, 115.0)


def test_x11_trap_after_a_stop_out() -> None:
    w = MWFound(False, (("a", 1.0),), 103.0, ((0.0, 0.0), (0.0, 0.0)), False, False, 93.0)
    rows = [cx(5, stopped={"d": 1, "h": 104.0, "l": 95.0}),
            cx(6, found=[w], lo=93.0), cx(7, c=105.0, h=105.5)]  # fmt: skip
    c = one(rows, "X-11")
    assert (c.d, c.trigger, c.stop, c.target) == (1, 104.0, 91.0, 115.0)


def test_c05_strong_doji_oco() -> None:
    got = [c for c in run([cx(shape=STRONG_DOJI, h=103.0, lo=97.0)]) if c.setup == "C-05"]
    assert [(c.d, c.trigger, c.stop, c.target) for c in got] == [
        (1, 103.0, 97.0, 115.0),
        (-1, 97.0, 103.0, 85.0),
    ]
    assert got[0].oco is not None and got[0].oco == got[1].oco


def test_c08_money_candle_limit_at_half() -> None:
    s = Setups(GhostParams.model_validate({}))
    c = [x for x in s.step(cx(o=100.0, c=110.0, h=111.0, lo=99.5, atr=6.0)) if x.setup == "C-08"]
    assert [(x.d, x.entry, x.trigger, x.stop, x.target) for x in c] == [(1, "limit", 105.0, 97.5,
                                                                         115.0)]  # fmt: skip
    assert s.c08 is not None and s.c08[0] == 1 and abs(s.c08[1] - 109.85) < 1e-9 and s.c08[2] == 5


def test_c10_red_bullish_pin_and_mirror() -> None:
    c = one([cx(o=101.0, c=100.0, h=101.5, lo=96.0, pin=1, at_buy=True)], "C-10")
    assert (c.d, c.trigger, c.stop, c.target) == (1, 101.5, 94.0, 115.0)
    c = one([cx(o=100.0, c=101.0, h=104.0, lo=99.5, pin=-1, at_sell=True)], "C-10")
    assert (c.d, c.trigger, c.stop, c.target) == (-1, 99.5, 106.0, 85.0)


def test_c11_three_bullish_money_candles_in_one_visit() -> None:
    rows = [cx(i, read=1, at_buy=True, h=100.0 + i, lo=98.0 - i) for i in range(3)]
    c = one(rows, "C-11")
    assert (c.d, c.trigger, c.stop) == (1, 102.0, 94.0)
    assert [x for x in run([*rows, cx(3, read=1, at_buy=True)]) if x.setup == "C-11"] == []


def test_c12_fourth_counter_candle_in_a_leg_up() -> None:
    bear = {"o": 101.0, "c": 100.0, "sl_price": 90.0}
    rows = [cx(i, h=101.0 + 0.5 * i, lo=99.5, **bear) for i in range(4)]
    c = one(rows, "C-12")
    assert (c.d, c.trigger, c.stop, c.target) == (1, 102.5, 97.5, 115.0)
    assert [x for x in run(rows[:3]) if x.setup == "C-12"] == []


def test_t01_and_t02_flags_trade_back_to_the_origin() -> None:
    m = Mark("T-01", "3-flag", T0.isoformat(), 100.0, -1, 90.0, T0.isoformat())
    c = one([cx(marks=[m], h=102.0, lo=98.0)], "T-01")
    assert (c.d, c.trigger, c.stop, c.target) == (-1, 98.0, 102.0, 90.0)
    m = Mark("T-02", "4-flag", T0.isoformat(), 100.0, -1, 90.0, T0.isoformat())
    c = one([cx(marks=[m], h=102.0, lo=98.0)], "T-02")
    assert (c.d, c.trigger, c.stop, c.target) == (-1, 98.0, 104.0, 90.0)
    m = Mark("T-01", "3-flag", T0.isoformat(), 100.0, -1, 99.0, T0.isoformat())
    assert run([cx(marks=[m], h=102.0, lo=98.0)]) == []  # target not beyond the trigger


def test_t03_m_short_and_fake_m_never_trades() -> None:
    m = MWFound(True, (("a", 95.0), ("b", 110.0), ("c", 100.0)), 100.0,
                ((0.0, 0.0), (0.0, 0.0)), False, False, NAN)  # fmt: skip
    c = one([cx(found=[m])], "T-03")
    assert (c.d, c.trigger, c.stop, c.target, c.need_plus) == (-1, 100.0, 105.0, 85.0, 1)
    assert run([cx(found=[replace(m, fake=True)])]) == []


def test_t05_w_long() -> None:
    w = MWFound(False, (("a", 1.0),), 100.0, ((0.0, 0.0), (0.0, 0.0)), False, False, 90.0)
    c = one([cx(found=[w])], "T-05")
    assert (c.d, c.trigger, c.stop, c.target) == (1, 100.0, 95.0, 115.0)


def test_t13_long_after_the_flag_low_is_swept() -> None:
    rows = [cx(0, shape=HAMMER, lo=95.0), cx(1, lo=97.0), cx(2, lo=96.5),
            cx(3, lo=96.0, c=97.0, h=98.0)]  # fmt: skip
    c = one(rows, "T-13")
    assert (c.d, c.trigger, c.stop, c.target) == (1, 98.0, 94.0, 115.0)


def test_g04_touch_four_arms_the_break() -> None:
    g = GapHit("touch", 1, T0, 99.0, {"n": 4, "arm": True, "t1": T0})
    c = one([cx(gaps=[g], h=101.0, lo=99.0)], "G-04")
    assert (c.d, c.trigger, c.stop, c.target, c.kind) == (-1, 99.0, 103.0, 85.0, "BREAK")


def test_g06_w_in_the_box_below_the_top() -> None:
    z = [(600.0, 605.0), (760.0, 765.0)]
    g1 = GapHit("gap", -1, T0, 900.0, {"cnt": 1})
    g2 = GapHit("gap", -1, T0, 800.0, {"cnt": 2})
    w = MWFound(False, (("a", 1.0),), 712.0, ((0.0, 0.0), (0.0, 0.0)), False, False, 700.0)
    rows = [cx(0, gaps=[g1], leg_hi_prev=1000.0, zones=z), cx(1, gaps=[g2], zones=z),
            cx(2, found=[w], zones=z)]  # fmt: skip
    c = one(rows, "G-06")
    assert (c.d, c.trigger, c.stop, c.target) == (1, 712.0, 706.0, 760.0)


def test_g07_fourth_gap_back_toward_the_pre_gap_close() -> None:
    g = GapHit("gap", 1, T0, 130.0, {"cnt": 4})
    rows = [cx(0, gaps=[g], prev_c=100.0), cx(1, read=-1, at_sell=True, h=118.0, lo=116.0)]
    c = one(rows, "G-07")
    assert (c.d, c.trigger, c.stop, c.target) == (-1, 116.0, 120.0, 100.0)


def test_tick_setups_are_off_by_default_and_fire_when_on() -> None:
    lock = Hit("lock", 0, 110.0, T0, {"top": 110.0, "bot": 100.0})
    assert run([cx(tick=[lock])]) == []
    got = [c for c in run([cx(tick=[lock])], use_x07=True) if c.setup == "X-07"]
    assert [(c.d, c.trigger, c.stop, c.target, c.need_plus) for c in got] == [
        (1, 110.0, 100.0, 115.0, 1),
        (-1, 100.0, 110.0, 85.0, 0),
    ]
    fuel = Hit("fuel", 1, 106.0, T0, {"level": 105.0, "n": 3})
    rows = [cx(0, col=2, lo=98.0), cx(1, col=2, lo=97.0), cx(2, tick=[fuel], c=106.0)]
    c = one(rows, "X-08", use_x08=True)
    assert (c.d, c.entry, c.stop, c.target) == (1, "next", 95.0, 115.0)
    trap = Hit("trap", 1, 99.0, T0, {"from": T0})
    rows = [cx(0, col=2, lo=96.0), cx(1, tick=[trap]), cx(2, col=1, h=104.0)]
    c = one(rows, "I-03", use_i03=True)
    assert (c.d, c.trigger, c.stop, c.target) == (1, 104.0, 94.0, 115.0)


def test_state_round_trip() -> None:
    rows = [cx(i, read=1, at_buy=True, h=100.0 + i, lo=98.0 - i) for i in range(3)]
    a = Setups(GhostParams.model_validate({}))
    a.step(rows[0])
    a.step(rows[1])
    b = Setups(GhostParams.model_validate({}))
    b.load(a.state())
    assert b.step(rows[2]) == a.step(rows[2])


def test_new_session_forgets_intraday_sequences() -> None:
    s = Setups(GhostParams.model_validate({}))
    s.step(cx(0, o=110.0, h=110.5, lo=97.5, c=98.0))
    s.step(cx(1, o=98.0, h=99.0, lo=96.0, c=97.0))
    s.new_day()
    got = s.step(cx(2, first=True, o=97.0, h=97.5, lo=95.0, c=96.0, supports=[94.8]))
    assert [c for c in got if c.setup == "X-06"] == []


def test_x03_ignores_the_session_open_gap() -> None:
    rows = [cx(col=1), cx(1, first=True, prev_c=114.0, c=121.0, h=122.0, lo=113.0, side=1)]
    assert [c for c in run(rows) if c.setup == "X-03"] == []


def test_x06_long_needs_support_not_resistance() -> None:
    rows = [cx(0, o=110.0, h=110.5, lo=97.5, c=98.0), cx(1, o=98.0, h=99.0, lo=96.0, c=97.0),
            cx(2, o=97.0, h=97.5, lo=95.0, c=96.0, resists=[94.8])]  # fmt: skip
    assert [x for x in run(rows) if x.setup == "X-06"] == []
    near_sell = [replace(r, sup=[(90.0, 95.5)], zones=[*ZONES, (90.0, 95.5)]) for r in rows]
    assert [x for x in run(near_sell) if x.setup == "X-06"] == []
    near_buy = [replace(r, dem=[(90.0, 95.5)], zones=[*ZONES, (90.0, 95.5)]) for r in rows]
    assert [x.setup for x in run(near_buy)].count("X-06") == 1


def test_state_is_a_copy_not_the_live_objects() -> None:
    from copy import deepcopy

    s = Setups(GhostParams.model_validate({}))
    s.step(cx(0, read=1, at_buy=True))
    st = s.state()
    before = deepcopy(st)
    s.step(cx(1, read=1, at_buy=True, h=130.0))
    assert st == before


# ---- Phase 2 (switches off by default) ----------------------------------------------------------
W_OK = MWFound(False, (("a", 1.0),), 100.0, ((0.0, 0.0), (0.0, 0.0)), False, False, 90.0)
M_OK = MWFound(True, (("a", 95.0), ("b", 110.0), ("c", 100.0)), 100.0,
               ((0.0, 0.0), (0.0, 0.0)), False, False, NAN)  # fmt: skip


def test_phase_2_setups_are_off_by_default() -> None:
    lvt = Hit("lvt", 1, 95.0, T0)
    be = Hit("be", -1, 104.0, T0)
    rows = [cx(0, flow2=[lvt, be]), cx(1, found=[W_OK])]
    assert {c.setup for c in run(rows)} <= {"T-05"}


def test_i09_lvt_then_w_long_and_st_then_m_short() -> None:
    rows = [cx(0, flow2=[Hit("lvt", 1, 95.0, T0)]), cx(1, found=[W_OK])]
    c = one(rows, "I-09", use_i09=True)
    assert (c.d, c.trigger, c.stop, c.target) == (1, 100.0, 95.0, 115.0)
    rows = [cx(0, flow2=[Hit("st", 0, 112.0, T0)]), cx(1, found=[M_OK])]
    c = one(rows, "I-09", use_i09=True, st_dir=-1)
    assert (c.d, c.trigger, c.stop, c.need_plus) == (-1, 100.0, 105.0, 1)
    assert [x for x in run(rows, use_i09=True) if x.setup == "I-09"] == []  # st_dir +1: no short


def test_x04_cluster_and_lvt_then_w() -> None:
    rows = [cx(0, flow2=[Hit("lvt", 1, 95.0, T0)]), cx(1, flow2=[Hit("cluster", 1, 96.0, T0)]),
            cx(2, found=[W_OK])]  # fmt: skip
    c = one(rows, "X-04", use_x04=True)
    assert (c.d, c.trigger, c.stop, c.target) == (1, 100.0, 95.0, 115.0)
    assert [x for x in run(rows[1:], use_x04=True) if x.setup == "X-04"] == []  # no LVT


def test_i10_buying_end_short_on_its_break() -> None:
    c = one([cx(0, h=104.0, lo=101.0, flow2=[Hit("be", -1, 104.0, T0)])], "I-10", use_i10=True)
    assert (c.d, c.trigger, c.stop, c.target, c.ttl) == (-1, 101.0, 106.0, 85.0, 5)
    c = one([cx(0, h=99.0, lo=96.0, flow2=[Hit("se", 1, 96.0, T0)])], "I-10", use_i10=True)
    assert (c.d, c.trigger, c.stop) == (1, 99.0, 94.0)


def test_s09_b_then_p_box_break() -> None:
    b = {"shape": "b", "low": 98.0, "high": 104.0, "poc": 99.0}
    pp = {"shape": "P", "low": 99.0, "high": 106.0, "poc": 105.0}
    got = [c for c in run([cx(0, seg=b), cx(1, seg=pp)], use_s09=True) if c.setup == "S-09"]
    assert [(c.d, c.trigger, c.stop, c.target, c.need_plus) for c in got] == [
        (1, 106.0, 98.0, 115.0, 0),
        (-1, 98.0, 106.0, 85.0, 1),
    ]
    assert got[0].oco == got[1].oco is not None
    d = {"shape": "D", "low": 99.0, "high": 106.0, "poc": 102.0}
    assert run([cx(0, seg=b), cx(1, seg=d)], use_s09=True) == []


def test_ir02_value_area_band_and_rsi() -> None:
    vp = {"poc": 102.0, "val": 99.2, "vah": 108.0}
    x = cx(0, lo=99.0, h=101.0, vp_prev=vp, bb=(99.5, 103.0, 106.5), rsi=35.0, rsi_prev=32.0)
    c = one([x], "IR-02", use_ir02=True)
    assert (c.d, c.trigger, c.stop, c.target) == (1, 101.0, 97.0, 115.0)
    assert run([replace(x, rsi_prev=38.0)], use_ir02=True) == []  # RSI falling

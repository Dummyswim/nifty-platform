"""Ghost Map step 1b risk: A7 score, no-trade reasons, and the order book filled on 1m bars."""

from datetime import UTC, datetime, timedelta
from typing import Any

from nifty.engines.ghost_map.risk import Book, Facts, Sub, reasons, score

T0 = datetime(2026, 8, 3, 3, 45, tzinfo=UTC)  # 09:15 IST
EOD = T0 + timedelta(hours=6)  # 15:15 IST


def subs(start: int, rows: list[tuple[float, float, float, float]]) -> list[Sub]:
    """1m bars from minute `start` after 09:15, (o, h, l, c)."""
    return [Sub(T0 + timedelta(minutes=start + i + 1), *r) for i, r in enumerate(rows)]


def book(**kw: Any) -> Book:
    a: dict[str, Any] = {"delta": 0.5, "cost_fixed": 3.1, "cost_per_min": 0.1, "tp1_opt": None,
                         "big_win_opt": 25.0, "big_win_r": 2.0, "max_risk": 25.0}  # fmt: skip
    return Book(**(a | kw))


def order(**kw: Any) -> dict[str, Any]:
    o = {"setup": "X-03", "d": 1, "entry": "stop", "trigger": 100.0, "stop": 95.0,
         "target": 110.0, "ttl": 3, "until": None, "close_stop": None, "sig": "s1",
         "oco": None, "score": 3, "proxy": True}  # fmt: skip
    return o | kw


# ---- A7 score ----------------------------------------------------------------------------------
def test_score_counts_items_pointing_the_trade_way() -> None:
    s, items = score(1, at_buy=True, at_sell=False, side=1, read=1, structure=0, cols3=[0, 1, 0],
                     trapped=0, pattern=True, golden_in=False)  # fmt: skip
    assert (s, items) == (4, ["zone", "structure", "inst", "pattern"])
    s, items = score(-1, at_buy=True, at_sell=False, side=-1, read=1, structure=-1, cols3=[2],
                     trapped=0, pattern=False, golden_in=True)  # fmt: skip
    assert (s, items) == (3, ["golden", "structure", "inst"])


def test_score_counts_a_trapped_actor_as_institutional() -> None:
    s, items = score(1, at_buy=False, at_sell=False, side=0, read=0, structure=0, cols3=[],
                     trapped=1, pattern=False, golden_in=False)  # fmt: skip
    assert (s, items) == (1, ["inst"])


# ---- no-trade reasons --------------------------------------------------------------------------
def facts(**kw: Any) -> Facts:
    f: dict[str, Any] = {"phase": "none", "locked_yellow": False, "mixed": False, "sweep": False,
                         "structure": 0, "comp_area": False, "pattern": True, "day_side": 0,
                         "in_window": True, "side": 0, "magnet": 0.0, "trades": 0,
                         "locked": False, "busy": False, "comp": False, "c06": False,
                         "stall": False, "c08_veto": 0, "touch3": 0, "master": 0}  # fmt: skip
    return Facts(**(f | kw))


P: dict[str, Any] = {"golden_mode": "veto", "magnet_on": True, "k_mag": 1.5, "one_side": True,
                     "max_trades": 2, "require_pattern": False,
                     "sl_max_idx": 25.0, "sl_max_opt": 20.0, "delta": 0.5}  # fmt: skip


def test_reasons_none_for_a_clean_long() -> None:
    assert reasons(1, "FADE", 3, 3, 10.0, facts(), **P) == []


def test_reasons_lists_every_true_condition() -> None:
    f = facts(phase="accumulation", mixed=True, structure=-1, comp_area=True, day_side=-1,
              in_window=False, side=-1, trades=2)  # fmt: skip
    r = reasons(1, "FADE", 2, 3, 30.0, f, **P)
    assert [x[:4] for x in r] == ["N-01", "N-03", "N-04", "N-06", "N-07", "N-09", "N-10",
                                  "N-11", "N-13", "B-06"]  # fmt: skip


def test_reasons_stop_caps_in_index_and_option_points() -> None:
    assert reasons(1, "FADE", 3, 3, 25.0, facts(), **P) == []
    assert reasons(1, "FADE", 3, 3, 25.0, facts(), **(P | {"delta": 0.9}))[0].startswith("N-11")


def test_reasons_magnet_vetoes_the_stretched_direction_only() -> None:
    assert reasons(1, "FADE", 3, 3, 10.0, facts(magnet=1.6), **P)[0].startswith("B-02")
    assert reasons(-1, "FADE", 3, 3, 10.0, facts(magnet=1.6), **P) == []


def test_reasons_break_filters_apply_to_breaks_only() -> None:
    f = facts(c06=True, stall=True)
    assert [x[:4] for x in reasons(1, "BREAK", 3, 3, 10.0, f, **P)] == ["C-06", "T-08"]
    assert reasons(1, "FADE", 3, 3, 10.0, f, **P) == []


def test_reasons_require_pattern_and_busy_and_lock() -> None:
    f = facts(pattern=False, busy=True, locked=True)
    r = [x[:4] for x in reasons(1, "FADE", 3, 3, 10.0, f, **(P | {"require_pattern": True}))]
    assert r == ["N-08", "B-06", "R-05"]


# ---- the book ----------------------------------------------------------------------------------
def test_stop_order_fills_at_trigger_or_a_gap_open() -> None:
    b = book()
    b.place([order()])
    assert b.step(subs(0, [(98, 99, 97, 98), (99, 101, 98, 100)]), EOD) == []
    assert b.pos is not None and b.pos["entry"] == 100.0
    b2 = book()
    b2.place([order()])
    b2.step(subs(0, [(102, 103, 101, 102)]), EOD)
    assert b2.pos is not None and b2.pos["entry"] == 102.0


def test_stop_and_target_in_the_fill_bar_take_the_stop_only() -> None:
    b = book()
    b.place([order()])
    out = b.step(subs(0, [(99, 111, 94, 100)]), EOD)
    assert len(out) == 1 and out[0]["reason"] == "SL" and out[0]["exit"] == 95.0


def test_target_touch_and_open_through_stop() -> None:
    b = book()
    b.place([order()])
    out = b.step(subs(0, [(99, 101, 99, 100), (100, 112, 100, 111)]), EOD)
    assert out[0]["reason"] == "TARGET" and out[0]["exit"] == 110.0
    b = book()
    b.place([order()])
    out = b.step(subs(0, [(99, 101, 99, 100), (93, 94, 92, 93)]), EOD)
    assert out[0]["reason"] == "SL" and out[0]["exit"] == 93.0


def test_trade_record_fields_and_cost() -> None:
    b = book()
    b.place([order()])
    out = b.step(subs(0, [(99, 101, 99, 100), (100, 103, 100, 102), (102, 112, 101, 111)]), EOD)
    t = out[0]
    assert t["gross"] == 10.0 and t["minutes"] == 3  # 09:15 fill minute to the end of 09:17
    assert abs(t["cost"] - 3.4) < 1e-9 and abs(t["net"] - 6.6) < 1e-9
    assert t["mfe"] == 12.0 and t["mae"] == 1.0 and t["risk"] == 5.0
    assert b.trades == 1 and b.side == 1 and abs(b.opt - 3.3) < 1e-9


def test_oco_fill_cancels_the_other_leg() -> None:
    b = book()
    b.place([order(oco="a"), order(d=-1, trigger=90.0, stop=95.0, target=80.0, oco="a")])
    b.step(subs(0, [(92, 93, 89, 90)]), EOD)
    assert b.pos is not None and b.pos["d"] == -1 and b.pending == []


def test_limit_order_fills_on_a_dip() -> None:
    b = book()
    b.place([order(entry="limit", trigger=98.0, stop=94.0)])
    b.step(subs(0, [(100, 101, 97, 99)]), EOD)
    assert b.pos is not None and b.pos["entry"] == 98.0


def test_next_open_entry_and_ttl_lapse() -> None:
    b = book()
    b.place([order(entry="next", trigger=float("nan"))])
    b.step(subs(0, [(99, 99.5, 98, 99)]), EOD)
    assert b.pos is not None and b.pos["entry"] == 99.0
    b = book()
    b.place([order(ttl=2)])
    b.step(subs(0, [(98, 99, 97, 98)]), EOD)
    assert b.pending
    b.step(subs(1, [(98, 99, 97, 98)]), EOD)
    assert not b.pending and b.pos is None


def test_close_stop_and_exit_next_leave_at_the_next_open() -> None:
    b = book()
    b.place([order(close_stop=99.0)])
    b.step(subs(0, [(99, 101, 99, 100)]), EOD)
    b.after_close(98.5)
    out = b.step(subs(1, [(98.0, 99, 97, 98)]), EOD)
    assert out[0]["reason"] == "CLOSE_STOP" and out[0]["exit"] == 98.0
    b = book()
    b.place([order()])
    b.step(subs(0, [(99, 101, 99, 100)]), EOD)
    b.exit_next("STALL")
    assert b.step(subs(1, [(101, 102, 100, 101)]), EOD)[0]["reason"] == "STALL"


def test_eod_closes_and_new_day_clears_pending() -> None:
    b = book()
    b.place([order()])
    b.step(subs(0, [(99, 101, 99, 100)]), EOD)
    out = b.step([Sub(EOD, 100, 101, 99, 100.5)], EOD)
    assert out[0]["reason"] == "EOD" and out[0]["exit"] == 100.5
    b.place([order()])
    b.new_day()
    assert b.pending == [] and b.trades == 0 and b.side == 0


def test_lock_after_a_big_win() -> None:
    b = book(big_win_opt=3.0)  # net 6.7 index points = 3.35 option points
    b.place([order(target=110.0)])
    b.step(subs(0, [(99, 101, 99, 100), (100, 112, 100, 111)]), EOD)
    assert b.locked


def test_tp1_caps_a_far_target() -> None:
    b = book(tp1_opt=2.5)  # 5 index points at delta 0.5
    b.place([order(target=150.0)])
    out = b.step(subs(0, [(99, 101, 99, 100), (100, 106, 100, 105)]), EOD)
    assert out[0]["reason"] == "TARGET" and out[0]["exit"] == 105.0


def test_state_round_trip_mid_trade() -> None:
    b = book()
    b.place([order()])
    b.step(subs(0, [(99, 101, 99, 100)]), EOD)
    c = book()
    c.load(b.state())
    rows = subs(1, [(100, 112, 100, 111)])
    assert c.step(rows, EOD) == b.step(rows, EOD)


def test_close_now_uses_the_last_bar_seen_not_the_next_session() -> None:
    b = book()
    b.place([order()])
    b.step(subs(0, [(99, 101, 99, 100), (100, 103, 100, 102)]), EOD)
    t = b.close_now("EOD")
    assert (t["exit"], t["minutes"], t["exit_t"]) == (102.0, 2, T0 + timedelta(minutes=2))
    assert b.pos is None


def test_a_chart_bar_without_1m_bars_keeps_its_own_start_time() -> None:
    b = book()
    b.place([order()])
    bar = Sub(T0 + timedelta(minutes=3), 99, 101, 99, 100, start=T0)
    b.step([bar], EOD)
    assert b.pos is not None and b.pos["t"] == T0


def test_fill_rechecks_stop_width_and_target_at_the_fill_price() -> None:
    b = book()
    b.place([order(entry="next", trigger=float("nan"), stop=95.0, target=140.0)])
    b.step(subs(0, [(121, 122, 120, 121)]), EOD)  # 26 points of risk at this open
    assert b.pos is None and b.trades == 0
    b = book()
    b.place([order(entry="next", trigger=float("nan"), target=110.0)])
    b.step(subs(0, [(111, 112, 110, 111)]), EOD)  # opened past its target
    assert b.pos is None


def test_both_oco_legs_in_one_bar_is_a_loss_not_a_skip() -> None:
    b = book()
    b.place([order(trigger=103.0, stop=97.0, target=115.0, oco="a"),
             order(d=-1, trigger=97.0, stop=103.0, target=85.0, oco="a")])  # fmt: skip
    out = b.step(subs(0, [(100, 104, 96, 100)]), EOD)
    assert len(out) == 1 and out[0]["reason"] == "SL" and out[0]["gross"] == -6.0


def test_col_strict_needs_h_min_hidden_conditions() -> None:
    from nifty.engines.ghost_map.risk import col_strict

    kw: dict[str, Any] = {"in_zone": True, "bf": 0.6, "lw": 0.5, "uw": 0.0, "r": 1.0, "zv": 2.0,
                          "h_bf": 0.5, "h_wick": 0.4, "h_zv": 1.0}  # fmt: skip
    assert col_strict(1, h_min=0, **(kw | {"in_zone": False, "bf": 0.0, "zv": 0.0})) == 1
    assert col_strict(1, h_min=4, **kw) == 1  # zone, body, lower wick, volume
    assert col_strict(2, h_min=4, **kw) == 0  # black needs the upper wick
    assert col_strict(3, h_min=4, **kw) == 3  # yellow is not institutional buying / selling


def test_indicator_opinion_follows_the_ranking() -> None:
    from nifty.engines.ghost_map.risk import indicator_dir

    vp = {"poc": 100.0, "val": 95.0, "vah": 105.0}
    assert indicator_dir(106.0, vp, (90.0, 110.0, 130.0)) == 1  # VP first: above the value area
    assert indicator_dir(100.0, vp, (90.0, 98.0, 106.0)) == 1  # inside: Bollinger mid decides
    assert indicator_dir(100.0, None, None) == 0


def test_col_strict_without_volume_judges_the_three_it_can_see() -> None:
    """Minor fix: on proxy bars zv is n/a, so h4 cannot be judged; h_min caps at the other three."""
    from nifty.engines.ghost_map.risk import col_strict

    kw: dict[str, Any] = {"in_zone": True, "bf": 0.6, "lw": 0.5, "uw": 0.0, "r": 1.0,
                          "zv": float("nan"), "h_bf": 0.5, "h_wick": 0.4, "h_zv": 1.0}  # fmt: skip
    assert col_strict(1, h_min=4, **kw) == 1
    assert col_strict(1, h_min=4, **(kw | {"in_zone": False})) == 0

"""pine.zone_reader: colour by who was active, shapes at the daily zones, readings, M / W,
the 1m-bar delta source, no lookahead, restart."""

import json
import math
import os
from collections.abc import Sequence
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

import nifty.engines.zone_reader  # noqa: F401
from nifty.contracts import Bar, Instrument
from nifty.engines.context import EngineContext
from nifty.engines.ladder.zones import ZoneAtr, zone_ladder
from nifty.engines.runner import RunResult, run_batch, run_incremental, run_with_restart
from nifty.engines.zone_reader.engine import ReaderParams, ZoneReader
from nifty.engines.zone_reader.patterns import Found, Patterns
from nifty.engines.zone_reader.rules import (
    BUY,
    DOJI,
    EXHAUST,
    HAMMER,
    OPERATOR,
    SELL,
    STAR,
    base_color,
    candle_shape,
    read,
)
from tests.helpers import CAL, bar

INDEX = Instrument(
    instrument_id="csv:T", provider="csv", tradingsymbol="T", tick_size=0.05,
    instrument_type="INDEX",
)  # fmt: skip
DAILY: dict[str, list[float]] = json.loads(
    (Path(__file__).parents[1] / "ladder" / "kite_daily_2026.json").read_text()
)["days"]
WARM, DAY = sorted(DAILY)[:20], sorted(DAILY)[20]  # the daily ATR(20) needs 20 sessions
M1 = timedelta(minutes=1)
A = 25000.0  # the study day's open = the anchor of its zones
Row = tuple[float, float, float, float, float, float]  # o, h, l, c, buy, sell


# ---- pure rules --------------------------------------------------------------------------
def test_colour_follows_who_was_active_not_the_candle() -> None:
    # no open or close goes in: a falling candle with strong net buying is blue
    assert base_color(2.5, 1.0, 2.0) == BUY
    assert base_color(-2.5, 1.0, 2.0) == SELL
    assert base_color(2.5, 2.5, 2.0) == BUY  # a strong side beats "unusual volume"
    assert base_color(2.5, -0.1, 2.0) == 0  # strong delta on below-average volume
    assert base_color(1.9, 2.0, 2.0) == OPERATOR  # heavy volume, neither side strongly ahead
    assert base_color(1.9, 1.9, 2.0) == 0
    assert base_color(math.nan, math.nan, 2.0) == 0


def test_shapes() -> None:
    def s(o: float, h: float, lo: float, c: float) -> str | None:
        return candle_shape(o, h, lo, c, 0.1, 0.5, 0.6)

    assert s(104, 106, 96, 105) == HAMMER
    assert s(96, 104, 94, 95) == STAR
    assert s(100, 104, 96, 100.5) == DOJI
    assert s(100, 104, 99, 103) is None
    assert s(100, 100, 100, 100) is None


def test_zone_rows_win_over_the_base_colour() -> None:
    k = 2.0
    # at Demand a hammer or doji is read by what happened inside it
    assert read(BUY, 9, 1.0, k, HAMMER, "demand", True) == (BUY, "hammer: Demand defended")
    assert read(SELL, -9, 1.0, k, DOJI, "demand", True) == (OPERATOR, "doji: selling absorbed")
    assert read(OPERATOR, -1, 2.5, k, HAMMER, "demand", False)[0] == OPERATOR
    assert read(0, -1, 1.0, k, HAMMER, "demand", True) == (0, "")  # normal volume: left alone
    # at Supply a shooting star or doji
    assert read(SELL, -9, 1.0, k, STAR, "supply", True) == (SELL, "shooting star: Supply defended")
    assert read(BUY, 9, 1.0, k, STAR, "supply", True) == (
        EXHAUST,
        "shooting star: buying exhausted",
    )
    assert read(OPERATOR, 1, 2.5, k, DOJI, "supply", False) == (EXHAUST, "doji: buying exhausted")
    # every other candle: the vendor's rule for its colour
    assert read(BUY, 9, 1.0, k, HAMMER, "supply", True) == (BUY, "skip: first touch of Supply")
    assert read(BUY, 9, 1.0, k, HAMMER, "supply", False) == (BUY, "break of high")
    assert read(SELL, -9, 1.0, k, None, "demand", True) == (SELL, "skip: first touch of Demand")
    assert read(SELL, -9, 1.0, k, None, None, False) == (SELL, "break of low")
    assert read(OPERATOR, 1, 2.5, k, None, None, False) == (OPERATOR, "wait for the next colour")


# ---- M / W (pure) ------------------------------------------------------------------------
def _feed(closes: list[float]) -> list[tuple[int, Found]]:
    """Bars of height 2 around each close; ATR 10, so tops within 5 and a pullback of 10."""
    p = Patterns(2, 0.5, 1.0, 20)
    return [(i, f) for i, c in enumerate(closes) for f in p.step(f"t{i}", c + 1, c - 1, c, 10.0)]


M_UP = [100.0, 105, 110, 119, 112, 106, 101, 107, 113, 117]  # top 120, neckline 100, top 118


def test_m_counts_on_the_close_through_the_neckline_and_not_before() -> None:
    ((i, f),) = _feed([*M_UP, 112, 108, 103, 98])
    assert i == 13 and f.top and f.neck == 100
    assert f.pts == (("t3", 120), ("t6", 100), ("t9", 118), ("t13", 100))
    assert f.ends == ((118, 120), (116, 118))
    # the neckline went while the second top was still waiting for its 2 bars: found on that bar
    ((i, f),) = _feed([*M_UP, 104, 97])
    assert i == 11 and f.pts[-1] == ("t11", 100)


def test_m_needs_near_equal_tops_and_dies_on_a_close_above_them() -> None:
    far = [100.0, 105, 110, 119, 112, 106, 101, 105, 109, 111, 108, 104, 101, 98]  # second top 112
    assert _feed(far) == []
    assert _feed([*M_UP, 112, 108, 113, 130, 110, 98]) == []


def test_a_triple_top_is_one_m() -> None:
    # after the break at 98 a third top at 117 and a close under the new low (97) add nothing
    assert len(_feed([*M_UP, 112, 108, 103, 98, 104, 110, 116, 110, 104, 96, 90])) == 1


def test_w_is_the_mirror() -> None:
    ((i, f),) = _feed([220 - c for c in [*M_UP, 112, 108, 103, 98]])
    assert i == 13 and not f.top and f.neck == 120
    assert f.pts == (("t3", 100), ("t6", 120), ("t9", 102), ("t13", 120))


# ---- engine fixtures -----------------------------------------------------------------------
def _warm() -> list[Bar]:
    """Three 1m bars per session whose session OHLC is the recorded day's."""
    out: list[Bar] = []
    for d in WARM:
        o, h, lo, c = DAILY[d]
        t = CAL.session_bounds(date.fromisoformat(d))[0]
        out += [bar(t, o, h, min(o, h), h), bar(t + M1, h, h, lo, lo),
                bar(t + 2 * M1, lo, max(lo, c), lo, c)]  # fmt: skip
    return out


def _zones() -> dict[str, tuple[float, float]]:
    a = ZoneAtr(20, "rma")
    for d in WARM:
        _, h, lo, c = DAILY[d]
        a.update(h, lo, c)
    return zone_ladder(A, a.value, 0.69)


Z = _zones()
(D_BOT, D_TOP), (S_BOT, S_TOP) = Z["demand"], Z["supply"]


def _day(rows: list[Row]) -> tuple[list[Bar], dict[datetime, tuple[float, float]]]:
    t0 = CAL.session_bounds(date.fromisoformat(DAY))[0]
    bars = [bar(t0 + i * M1, o, h, lo, c) for i, (o, h, lo, c, _, _) in enumerate(rows)]
    return bars, {b.bar_start_utc: (r[4], r[5]) for b, r in zip(bars, rows, strict=True)}


def _quiet(px: float, i: int) -> Row:
    return px, px + 1, px - 1, px + 0.5, 100.0 + (i * 7) % 5, 100.0 + (i * 3) % 5


def _story() -> list[Row]:
    """A day between the zones with six candles of heavy futures activity."""
    big_buy, big_sell = (2500.0, 300.0), (300.0, 2500.0)
    special: dict[int, Row] = {
        8: (A, A + 1, A - 1, A + 0.5, 1000.0, 1000.0),  # heavy volume, neither side ahead
        # a falling hammer into Demand on strong net buying (the vendor picture's blue candle)
        14: (D_TOP + 3, D_TOP + 4, D_TOP - 5, D_TOP + 2.5, *big_buy),
        20: (D_TOP - 1, D_TOP + 3, D_TOP - 5, D_TOP - 0.7, *big_sell),  # doji, second visit
        26: (S_BOT - 3, S_BOT + 4, S_BOT - 4, S_BOT + 3.5, *big_buy),  # first visit of Supply
        32: (S_BOT + 1, S_BOT + 9, S_BOT, S_BOT + 0.5, *big_buy),  # shooting star, second visit
        38: (A, A + 6, A - 1, A + 5.5, *big_buy),  # between the zones
    }
    level = [A] * 9 + [A - 30] * 12 + [A + 30] * 12 + [A] * 9
    return [special.get(i) or _quiet(px, i) for i, px in enumerate(level)]


PARAMS = {"z_len": 12, "z_min": 6}
# the settings that switch every GTI rule off (version 1 behaviour)
LEGACY: dict[str, Any] = {"mw_mode": "equal", "gti_candles": False, "gti_patterns": False}


def _run(bars: list[Bar], ff: dict[datetime, tuple[float, float]] | None, **p: Any) -> RunResult:
    r = run_batch("pine.zone_reader", {**PARAMS, **LEGACY, **p}, bars, "1m", instrument=INDEX,
                  calendar=CAL, fut_flow_1m=ff)  # fmt: skip
    assert _rows(r)[0]["label"] == "Daily zones"  # not the engine-error row
    return r


def _rows(r: RunResult) -> list[dict[str, Any]]:
    assert r.panel is not None
    return list(r.panel["rows"])


def _minute(r: RunResult, t: datetime) -> int:
    return int((t - CAL.session_bounds(date.fromisoformat(DAY))[0]) / M1)


# ---- engine ----------------------------------------------------------------------------------
def test_daily_zones_are_the_ladders() -> None:
    bars = _warm() + _day([_quiet(A, 0)])[0]
    reader = ZoneReader(ReaderParams.model_validate({}), EngineContext(INDEX, "1m", CAL))
    for b in bars:
        reader.on_bar(b)
    lad = run_batch("pine.ladder_zones", {}, bars, "1m", instrument=INDEX, calendar=CAL)
    (ev,) = [e for e in lad.events if e.event_type == "ladder"]
    assert reader.error is None and reader.zones == Z
    assert {k: tuple(v) for k, v in ev.payload["zones"].items()} == Z


def test_colours_and_readings_at_the_zones() -> None:
    day, ff = _day(_story())
    r = _run(_warm() + day, ff)
    codes = {_minute(r, t): p["flow_color"] for t, p in r.plots[60:] if p["flow_color"]}
    assert codes == {8: OPERATOR, 14: BUY, 20: OPERATOR, 26: BUY, 32: EXHAUST, 38: BUY}
    assert day[14].close < day[14].open  # blue on a falling candle
    labels = {_minute(r, o.t0): (o.text, o.p0) for o in r.overlays if o.id.startswith("zr:read:")}
    assert labels == {
        8: ("wait for the next colour", day[8].high),
        14: ("hammer: Demand defended", day[14].high),
        20: ("doji: selling absorbed", day[20].high),
        26: ("skip: first touch of Supply", day[26].high),
        32: ("shooting star: buying exhausted", day[32].high),
        38: ("break of high", day[38].high),
    }
    styles = {_minute(r, o.t0): o.style["role"] for o in r.overlays}
    assert styles[14] == "strong_buy" and styles[20] == "operator" and styles[32] == "exhaustion"
    assert [x["value"] for x in _rows(r) if x["label"].startswith("Today")] == ["3 / 0 / 2 / 1"]


def test_bars_without_flow_stay_normal_and_have_no_reading() -> None:
    day, ff = _day(_story())
    del ff[day[14].bar_start_utc]
    r = _run(_warm() + day, ff)
    assert r.plots[60 + 14][1] == dict.fromkeys(("flow_color", "delta", "delta_z", "vol_z"))
    assert 14 not in {_minute(r, o.t0) for o in r.overlays}
    none = _run(_warm() + day, None)
    assert none.overlays == [] and all(p["flow_color"] is None for _, p in none.plots)
    rows = _story()
    rows[38] = (A, A, A, A, 2500.0, 300.0)  # the index did not move: heavy buying, nothing to read
    flat, ff = _day(rows)
    r = _run(_warm() + flat, ff)
    assert r.plots[60 + 38][1]["flow_color"] is None and r.plots[60 + 38][1]["delta"] == 2200
    assert 38 not in {_minute(r, o.t0) for o in r.overlays}


def test_delta_from_1m_bars_is_futures_volume_on_the_side_the_index_minute_closed() -> None:
    day, _ = _day([
        (A, A + 2, A - 1, A + 1, 0, 0), (A + 1, A + 2, A - 2, A - 1, 0, 0),
        (A - 1, A + 1, A - 2, A - 1, 0, 0), *[_quiet(A, i) for i in range(3, 9)],
    ])  # fmt: skip
    vol = {b.bar_start_utc: 100.0 * (i + 1) for i, b in enumerate(day)}
    del vol[day[4].bar_start_utc]
    r = run_batch("pine.zone_reader", {"delta_src": "bars"}, day, "3m", instrument=INDEX,
                  calendar=CAL, proxy_volume_1m=vol)  # fmt: skip
    # minute 1 up (+100), minute 2 down (-200), minute 3 flat (300 split): 250 bought, 350 sold
    assert r.plots[0][1]["delta"] == -100
    assert r.plots[1][1]["delta"] is None  # a minute without futures volume
    assert r.plots[2][1]["delta"] == 700 + 800 + 900
    one = run_batch("pine.zone_reader", {"delta_src": "bars"}, day, "1m", instrument=INDEX,
                    calendar=CAL, proxy_volume_1m=vol)  # fmt: skip
    assert [p["delta"] for _, p in one.plots[:4]] == [100, -200, 0, 400]


def _m_day() -> list[Row]:
    """A dip, then two tops 1 pt apart inside the Supply zone with an 18-pt pullback between."""
    top = (S_BOT + S_TOP) / 2
    path = [0.0] * 6 + [-6, 0] + [top - A - d for d in (36, 28, 20, 12, 4, 0, 6, 12, 17)]
    path += [top - A - d for d in (11, 5, 1, 7, 13, 19)]
    return [(A + c, A + c + 1, A + c - 1, A + c, 0, 0) for c in path]


def test_m_at_supply_is_drawn_when_the_neckline_goes() -> None:
    day, _ = _day(_m_day())
    r = _run(_warm() + day, None, swing_len=2, pat_atr_len=2)
    top = (S_BOT + S_TOP) / 2
    assert sorted(o.id.rsplit(":", 1)[1] for o in r.overlays) == [
        "leg0", "leg1", "leg2", "leg3", "neck", "tag",
    ]  # fmt: skip
    assert {o.avail_at_utc for o in r.overlays} == {day[-1].bar_end_utc}  # known at the break only
    by = {o.id.rsplit(":", 1)[1]: o for o in r.overlays}
    tag, neck = by["tag"], by["neck"]
    assert (tag.text, tag.t0) == ("M at Supply Zone", day[19].bar_start_utc)
    assert tag.p0 == pytest.approx(top)
    assert neck.kind == "hline" and neck.style["dashed"] and neck.p0 == pytest.approx(top - 18)
    assert (neck.t0, neck.t1) == (day[13].bar_start_utc, day[-1].bar_start_utc)
    legs = [(by[f"leg{i}"].p0, by[f"leg{i}"].p1) for i in range(4)]
    assert legs == [pytest.approx(x) for x in (
        (A - 7, top + 1), (top + 1, top - 18), (top - 18, top), (top, top - 18),
    )]  # fmt: skip
    assert "M at Supply Zone" in _rows(r)[-2]["value"]
    assert _run(_warm() + day[:-1], None, swing_len=2, pat_atr_len=2).overlays == []


def _view(r: RunResult) -> dict[str, Any]:
    return {"plots": r.plots, "events": r.events, "overlays": r.overlays, "panel": r.panel}


GOLDEN = Path(__file__).parent / "legacy_v1.json"


def _golden_view(r: RunResult) -> dict[str, Any]:
    out: dict[str, Any] = json.loads(json.dumps({
        "plots": [[t.isoformat(), p] for t, p in r.plots],
        "overlays": [o.model_dump(mode="json") for o in r.overlays],
        "panel": r.panel,
    }, default=str))  # fmt: skip
    return out


def test_legacy_settings_reproduce_v1() -> None:
    story, ff = _day(_story())
    m_day = _day(_m_day())[0]
    cases = {
        "story": (story, ff, PARAMS),
        "m_day": (m_day, None, {"swing_len": 2, "pat_atr_len": 2}),
        "story_no_flow": (story, None, PARAMS),
    }
    got = {
        name: _golden_view(run_batch("pine.zone_reader", {**p, **LEGACY}, _warm() + day, "1m",
                                     instrument=INDEX, calendar=CAL, fut_flow_1m=flow))
        for name, (day, flow, p) in cases.items()
    }  # fmt: skip
    if os.environ.get("ZR_WRITE_GOLDEN") == "1":
        GOLDEN.write_text(json.dumps(got, indent=1, sort_keys=True))
        pytest.skip("golden written")
    assert got == json.loads(GOLDEN.read_text())


def test_no_lookahead_and_restart_matches_batch() -> None:
    story, ff = _day(_story())
    m_day, m_params = _day(_m_day())[0], {"swing_len": 2, "pat_atr_len": 2, **LEGACY}
    for day, flow, p in ((story, ff, {**PARAMS, **LEGACY}), (m_day, None, m_params)):
        bars = _warm() + day
        kw: dict[str, Any] = dict(instrument=INDEX, calendar=CAL, fut_flow_1m=flow)
        full = run_batch("pine.zone_reader", p, bars, "1m", **kw)
        assert full.overlays
        part = run_batch("pine.zone_reader", p, bars[:80], "1m", **kw)
        assert part.plots == full.plots[:80]
        end = bars[79].bar_end_utc
        assert part.overlays == [
            o for o in full.overlays if o.avail_at_utc and o.avail_at_utc <= end
        ]
        inc = run_incremental("pine.zone_reader", p, bars, "1m", source_id="batch", **kw)
        assert _view(inc) == _view(full)
        for cut in (30, 70, 80):  # 80 = between the M's second top and the bar that confirms it
            rs = run_with_restart("pine.zone_reader", p, bars, "1m", cut=cut, **kw)
            assert _view(rs) == _view(full)


# ---- GTI rules (version 2) -----------------------------------------------------------------
GTI = {"pat_atr_len": 2, "equal_atr": 0.5}


def _path_day(closes: Sequence[float]) -> list[Row]:
    return [(A + c, A + c + 1, A + c - 1, A + c, 0, 0) for c in closes]


GTI_M: list[float] = [
    6,
    0,
    5,
    10,
    7,
    4,
    15,
    25,
    18,
    10,
    2,
]  # small swing, then a big one; neck A + 3
FAKE_M: list[float] = [6, 0, 5, 10, 7, 4, 8, 11, 7, 4, 2]  # tops 1 pt apart


def _tags(r: RunResult) -> list[Any]:
    return [o for o in r.overlays if o.id.startswith("zr:pat:") and o.id.endswith(":tag")]


def test_gti_m_and_fake_m_drawn_on_the_neck_close() -> None:
    for closes, text, role, fake in (
        (GTI_M, "M", "bear", False),
        (FAKE_M, "M FAKE", "neutral", True),
    ):
        day, _ = _day(_path_day(closes))
        r = run_batch("pine.zone_reader", GTI, _warm() + day, "1m", instrument=INDEX, calendar=CAL)
        (tag,) = _tags(r)
        assert tag.text == text and tag.style["role"] == role
        assert tag.meta["rule"] == "T-03" and tag.meta["fake"] is fake
        assert tag.avail_at_utc == day[-1].bar_end_utc


def test_gti_doji_and_belan_readings() -> None:
    rows = _story()
    rows[14] = (D_TOP - 1, D_TOP + 3, D_TOP - 3.5, D_TOP + 1, 2500.0, 300.0)  # belan at Demand
    day, ff = _day(rows)
    r = run_batch("pine.zone_reader", PARAMS, _warm() + day, "1m", instrument=INDEX,
                  calendar=CAL, fut_flow_1m=ff)  # fmt: skip
    labels = {_minute(r, o.t0): o for o in r.overlays if o.id.startswith("zr:read:")}
    assert labels[20].text in {
        f"{d}: selling absorbed" for d in ("doji", "strong doji", "master doji")
    }
    assert (labels[14].text, labels[14].meta["shape"]) == ("break of high", "belan")


def test_proxy_colours_only_when_switched_on() -> None:
    day, _ = _day(_story())
    off = run_batch("pine.zone_reader", PARAMS, _warm() + day, "1m", instrument=INDEX, calendar=CAL)
    assert not [o for o in off.overlays if o.id.startswith("zr:read:")]
    on = run_batch("pine.zone_reader", {**PARAMS, "proxy_colors": True}, _warm() + day, "1m",
                   instrument=INDEX, calendar=CAL)  # fmt: skip
    labels = {_minute(on, o.t0): o for o in on.overlays if o.id.startswith("zr:read:")}
    assert labels[38].meta["proxy"] is True and labels[38].text == "break of high"
    assert on.plots[60 + 38][1]["flow_color"] == BUY and on.plots[60 + 38][1]["delta"] is None


def test_gti_patterns_reset_each_session() -> None:
    flag: list[Row] = [(A, A + 8.5, A - 0.5, A + 8, 0, 0), (A + 8, A + 16.5, A + 7.5, A + 16, 0, 0),
            (A + 16, A + 24.5, A + 15.5, A + 24, 0, 0)]  # fmt: skip
    bear: Row = (A + 24, A + 26, A + 18, A + 19, 0, 0)
    day1, _ = _day([_quiet(A, i) for i in range(5)] + flag)
    t2 = CAL.session_bounds(date.fromisoformat(sorted(DAILY)[21]))[0]
    day2 = [bar(t2, *bear[:4])]

    def marks(r: RunResult) -> list[Any]:
        return [o for o in r.overlays if o.id.startswith("zr:pat:gti:3-flag")]

    same_day = _day([_quiet(A, i) for i in range(5)] + [*flag, bear])[0]
    assert marks(run_batch("pine.zone_reader", {}, _warm() + same_day, "1m", instrument=INDEX,
                           calendar=CAL))  # fmt: skip
    assert not marks(run_batch("pine.zone_reader", {}, _warm() + day1 + day2, "1m",
                               instrument=INDEX, calendar=CAL))  # fmt: skip


def test_gti_no_lookahead_and_restart_matches_batch() -> None:
    story, ff = _day(_story())
    m_day = _day(_path_day(GTI_M))[0]
    every = {"stall_marks": True, "proxy_colors": True}
    for day, flow, p, cuts in (
        (story, ff, {**PARAMS, **every}, (30, 70, 80)),
        (m_day, None, {**GTI, **every}, (30, 66, 69, 70)),  # 69: after top2, before the break
    ):
        bars = _warm() + day
        kw: dict[str, Any] = dict(instrument=INDEX, calendar=CAL, fut_flow_1m=flow)
        full = run_batch("pine.zone_reader", p, bars, "1m", **kw)
        assert any(o.id.startswith("zr:pat:") for o in full.overlays)
        n = len(bars) - 3
        part = run_batch("pine.zone_reader", p, bars[:n], "1m", **kw)
        assert part.plots == full.plots[:n]
        end = bars[n - 1].bar_end_utc
        assert part.overlays == [
            o for o in full.overlays if o.avail_at_utc and o.avail_at_utc <= end
        ]
        for cut in cuts:
            rs = run_with_restart("pine.zone_reader", p, bars, "1m", cut=cut, **kw)
            assert _view(rs) == _view(full)


def test_trap_levels_are_outer_zone_edges_and_the_previous_day() -> None:
    from nifty.engines.zone_reader.engine import trap_levels

    zones = {
        "supply_target": (120.0, 122.0), "supply": (110.0, 112.0),
        "demand": (90.0, 92.0), "demand_target": (80.0, 82.0),
    }  # fmt: skip
    lows, highs = trap_levels(zones, (105.0, 95.0), (103.0, 97.0), pivots=False)
    assert (lows, highs) == ([90.0, 80.0, 95.0], [112.0, 122.0, 105.0])
    lows, highs = trap_levels(None, (105.0, 95.0), (103.0, 97.0), pivots=True)
    assert (lows, highs) == ([95.0, 97.0], [105.0, 103.0])

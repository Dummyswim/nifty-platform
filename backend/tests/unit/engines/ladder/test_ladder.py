"""C16 ladder engine (`pine.ladder_zones`): geometry, ATR variant parity with dated screenshot
measurements, no lookahead, restart, 4H re-draw, and the vendor zone rules in the strategy test."""

import json
import math
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from nifty.analytics.strategy_test import (
    Ladder,
    filter_lift,
    ladder_trades,
    ladder_twin,
    scorecard,
    sessions_index,
    zone_ok,
)
from nifty.analytics.strategy_test import Signal as Sig
from nifty.contracts import Bar, Instrument
from nifty.engines.base import get_engine
from nifty.engines.ladder.parity import GATED, MEASURED, edge_error, zone_accuracy
from nifty.engines.ladder.zones import ZoneAtr, pivot, zone_ladder
from nifty.engines.runner import RunResult, run_batch, run_incremental, run_with_restart
from tests.helpers import CAL, bar

INST = Instrument(
    instrument_id="csv:NIFTY 50", provider="csv", tradingsymbol="NIFTY 50", tick_size=0.05
)
DAILY: dict[str, list[float]] = json.loads(
    (Path(__file__).parent / "kite_daily_2026.json").read_text()
)["days"]
DAYS = sorted(DAILY)

TOL = 6.5  # engine-level check; the user's +-4 gate is `test_zone_accuracy_gate` (3 Nov fails it)


def _atr_before(day: str, method: str) -> float:
    a = ZoneAtr(20, method)  # type: ignore[arg-type]
    for d in DAYS[: DAYS.index(day)]:
        _, h, lo, c = DAILY[d]
        a.update(h, lo, c)
    return a.value


_err = edge_error


def _session_bars(d: date, o: float, h: float, lo: float, c: float) -> list[Bar]:
    """Three 1m bars at 09:15 whose session OHLC is (o, h, lo, c)."""
    t = CAL.session_bounds(d)[0]
    m = timedelta(minutes=1)
    return [
        bar(t, o, h, min(o, h), h),
        bar(t + m, h, h, lo, lo),
        bar(t + 2 * m, lo, max(lo, c), lo, c),
    ]


@pytest.fixture(scope="module")
def daily_bars() -> list[Bar]:
    out: list[Bar] = []
    for d in DAYS:
        out += _session_bars(date.fromisoformat(d), *DAILY[d])
    return [b.model_copy(update={"instrument_id": INST.instrument_id}) for b in out]


def _ladders(r: RunResult, tf: str = "1d") -> dict[str, dict[str, tuple[float, float]]]:
    return {
        CAL.session_date(e.bar_start_utc).isoformat(): {
            k: (v[0], v[1]) for k, v in e.payload["zones"].items()
        }
        for e in r.events
        if e.event_type == "ladder" and e.payload["tf"] == tf
    }


# ---- 1. pure geometry ------------------------------------------------------------------------
def test_zone_ladder_29_sep_and_ratios() -> None:
    z = zone_ladder(22732.45, 207.0, 0.69)
    assert _err(z, MEASURED["2026-09-29"]) <= 4.0
    a = 22732.45
    outer = z["supply"][1] - a
    assert (z["supply"][0] - a) / outer == pytest.approx(0.64, abs=0.03)
    assert (z["supply_target"][0] - a) / outer == pytest.approx(2.0, abs=0.05)
    assert (z["supply_target"][1] - a) / outer == pytest.approx(2.6, abs=0.05)
    # symmetric around the anchor
    assert z["demand"][0] - a == pytest.approx(-(z["supply"][1] - a))
    assert pivot(22809.3, 22595.2, 22620.5) == pytest.approx(22675.0, abs=0.05)


# ---- 2. ATR variant: RMA fits every dated day, SMA does not -----------------------------------
def test_atr_method_rma_fits_measurements() -> None:
    worst = {}
    for m in ("rma", "sma"):
        worst[m] = max(
            _err(zone_ladder(DAILY[d][0], _atr_before(d, m), 0.69), meas)
            for d, meas in MEASURED.items()
        )
    assert worst["rma"] <= TOL, worst
    assert worst["sma"] > 2 * TOL, worst  # the SMA variant is clearly worse (about 30 pts)


def test_engine_reproduces_measurements(daily_bars: list[Bar]) -> None:
    r = run_batch("pine.ladder_zones", {}, daily_bars, "1m", instrument=INST, calendar=CAL)
    lad = _ladders(r)
    assert DAYS[20] in lad and DAYS[19] not in lad  # first ladder after 20 completed sessions
    for d, meas in MEASURED.items():
        assert _err(lad[d], meas) <= TOL, d
    # daily pivot on 1 Oct = 30 Sep (H+L+C)/3, the teal line read at 22674.6
    piv = {CAL.session_date(t).isoformat(): p["daily_pivot"] for t, p in r.plots}
    assert piv["2026-10-01"] == pytest.approx(22674.6, abs=1.0)


# ---- 3. no lookahead ---------------------------------------------------------------------------
def test_ladder_fixed_at_the_open(daily_bars: list[Bar]) -> None:
    day = date(2026, 10, 23)
    opened = CAL.session_bounds(day)[0]
    cut = [b for b in daily_bars if b.bar_start_utc <= opened]
    full = run_batch("pine.ladder_zones", {}, daily_bars, "1m", instrument=INST, calendar=CAL)
    pre = run_batch("pine.ladder_zones", {}, cut, "1m", instrument=INST, calendar=CAL)
    assert _ladders(pre)[day.isoformat()] == _ladders(full)[day.isoformat()]


# ---- 4. engine -----------------------------------------------------------------------------------
def test_registered_ready() -> None:
    import nifty.engines.ladder  # noqa: F401

    assert get_engine("pine.ladder_zones").ready


def _view(r: RunResult) -> dict[str, Any]:
    return {"bars": r.bars, "plots": r.plots, "events": r.events, "overlays": r.overlays,
            "panel": r.panel}  # fmt: skip


def test_restart_and_incremental(daily_bars: list[Bar]) -> None:
    p = {"ladder_4h": True, "ladder_weekly": True}
    kw: dict[str, Any] = dict(instrument=INST, calendar=CAL, source_id="t")
    batch = run_batch("pine.ladder_zones", p, daily_bars, "1m", **kw)
    assert _view(run_incremental("pine.ladder_zones", p, daily_bars, "1m", **kw)) == _view(batch)
    for cut in (30, 70, 200):
        assert _view(
            run_with_restart("pine.ladder_zones", p, daily_bars, "1m", cut=cut, **kw)
        ) == _view(batch)
    # one daily ladder (4 zones) per session once warm
    d_lad = [e for e in batch.events if e.event_type == "ladder" and e.payload["tf"] == "1d"]
    assert len(d_lad) == len(DAYS) - 20
    assert len([o for o in batch.overlays if o.meta.get("tf") == "1d"]) == 4 * len(d_lad)
    assert batch.panel is not None and batch.panel["rows"][0]["label"] == "D anchor (open)"


def test_4h_ladder_redraws_at_1315() -> None:
    bars: list[Bar] = []
    for d in DAYS[:25]:
        day = date.fromisoformat(d)
        t0 = CAL.session_bounds(day)[0]
        o, h, lo, c = DAILY[d]
        for i in range(375):  # a full session drifting from open to close
            p = o + (c - o) * i / 374
            bars.append(bar(t0 + timedelta(minutes=i), p, max(p + 1, h if i == 100 else p + 1),
                            min(p - 1, lo if i == 300 else p - 1), p))  # fmt: skip
    r = run_batch("pine.ladder_zones", {"ladder_4h": True, "h4_daily_atr": False}, bars, "15m",
                  instrument=INST, calendar=CAL)  # fmt: skip
    starts = {
        e.bar_start_utc for e in r.events if e.event_type == "ladder" and e.payload["tf"] == "4h"
    }
    last = date.fromisoformat(DAYS[24])
    t0 = CAL.session_bounds(last)[0]
    assert {t0, t0 + timedelta(hours=4)} <= starts  # 09:15 and 13:15 IST
    # default: the 4H ladder takes sigma from the daily ATR (fits the 15 Oct measurement)
    r2 = run_batch("pine.ladder_zones", {"ladder_4h": True}, bars, "15m", instrument=INST,
                   calendar=CAL)  # fmt: skip
    ev = [e for e in r2.events if e.event_type == "ladder" and e.bar_start_utc == t0]
    d1 = next(e for e in ev if e.payload["tf"] == "1d")
    h4 = next(e for e in ev if e.payload["tf"] == "4h")
    assert h4.payload["sigma_pts"] == d1.payload["sigma_pts"]


# ---- 5. strategy rules -------------------------------------------------------------------------
def _synthetic() -> tuple[list[Bar], list[date], Ladder]:
    """3m session: open 1000, demand zone 970-980. Bar 2 dips to 975 and closes 985 (signal);
    then a rally; later a second dip into the zone."""
    day = date(2026, 10, 5)
    t0 = CAL.session_bounds(day)[0]
    path = [  # (o, h, l, c)
        (1000, 1002, 990, 992), (992, 993, 984, 986), (986, 987, 975, 985),  # touch + hold
        (986, 990, 985, 989), (989, 1005, 988, 1004), (1004, 1015, 1003, 1010),
        (1010, 1011, 990, 992), (992, 993, 976, 982), (982, 990, 981, 988),  # second touch
    ]  # fmt: skip
    bars = [
        bar(t0 + timedelta(minutes=3 * i), o, h, lo, c, tf="1m").model_copy(
            update={"timeframe": "3m", "bar_end_utc": t0 + timedelta(minutes=3 * i + 3)}
        )
        for i, (o, h, lo, c) in enumerate(path)
    ]
    zones = {"demand": (970.0, 980.0), "supply": (1020.0, 1030.0),
             "demand_target": (930.0, 945.0), "supply_target": (1055.0, 1070.0)}  # fmt: skip
    return bars, sessions_index(bars, CAL.session_date), Ladder(t0, "1d", 1000.0, zones)


def test_first_touch_then_target() -> None:
    bars, sess, lad = _synthetic()
    tr = ladder_trades(bars, sess, [lad], 3.0, "pine.ladder_zones", "csv:T")
    assert len(tr) == 1  # the second touch of the same zone gives nothing
    t = tr[0]
    assert (t.side, t.entry_px, t.exit_reason) == ("long", 986, "TARGET")
    risk = 986 - 970
    assert t.exit_px == pytest.approx(986 + 1.7 * risk)
    assert t.net_pts == pytest.approx(1.7 * risk - 3.0)
    assert t.r_multiple == pytest.approx((1.7 * risk - 3.0) / risk)
    # next-level variant: demand -> the anchor (1000)
    nx = ladder_trades(bars, sess, [lad], 3.0, "e", "csv:T", target="next")
    assert len(nx) == 1 and nx[0].exit_px == 1000 and nx[0].exit_reason == "TARGET"


def test_close_beyond_far_edge_stops_at_next_open() -> None:
    bars, sess, lad = _synthetic()
    # after the signal, a bar closes below the zone bottom (970): exit at the next bar's open
    bars[4] = bars[4].model_copy(update={"open": 985, "high": 986, "low": 960, "close": 965})
    bars[5] = bars[5].model_copy(update={"open": 963, "high": 970, "low": 955, "close": 968})
    tr = ladder_trades(bars, sess, [lad], 3.0, "e", "csv:T")
    assert tr[0].exit_reason == "STOP" and tr[0].exit_px == 963
    assert tr[0].exit_time == bars[5].bar_start_utc
    # a first touch that CLOSES below the zone uses it up without a trade
    bars2, sess2, _ = _synthetic()
    bars2[2] = bars2[2].model_copy(update={"low": 960, "close": 965})
    assert ladder_trades(bars2, sess2, [lad], 3.0, "e", "csv:T") == []


def test_random_twin_keeps_risk_and_target() -> None:
    bars, sess, lad = _synthetic()
    real = ladder_trades(bars, sess, [lad], 3.0, "e", "csv:T")[0]
    tw = ladder_twin(bars, sess, Sig(0, "long"), real, 3.0, "csv:T")
    assert tw is not None
    assert tw.flags == real.flags  # same risk / target distances
    assert not math.isnan(tw.net_pts)


def test_entries_from_0920_skip_early_touch() -> None:
    bars, sess, lad = _synthetic()

    def opened(d: date) -> datetime:
        return CAL.session_bounds(d)[0]

    # the touch is on the 3rd bar (09:21), so a 09:20 start keeps it; a 10-minute start drops it
    assert len(ladder_trades(bars, sess, [lad], 3.0, "e", "c", first_entry_min=5,
                             session_open=opened)) == 1  # fmt: skip
    assert ladder_trades(bars, sess, [lad], 3.0, "e", "c", first_entry_min=10,
                         session_open=opened) == []  # fmt: skip


# ---- user's judging rules ----------------------------------------------------------------------
def test_zone_accuracy_gate() -> None:
    g = zone_accuracy(DAYS, DAILY)
    assert g["n_gated"] == len(GATED) == 8
    bad = [r["day"] for r in g["rows"] if r["gated"] and not r["ok"]]
    assert bad == ["2026-11-03"] and not g["passed"]  # whole ladder ~4 pts off that day


def _trades(nets: list[float], risk: float = 10.0) -> list[Any]:
    bars, sess, lad = _synthetic()
    t = ladder_trades(bars, sess, [lad], 3.0, "e", "c")[0]
    day0 = CAL.session_bounds(date(2026, 1, 1))[0]
    out = []
    for i, n in enumerate(nets):
        d = day0 + timedelta(days=i)
        out.append(t.model_copy(update={"entry_time": d, "net_pts": n, "r_multiple": n / risk}))
    return out


def test_scorecard_pass_fail_and_stats() -> None:
    days = [CAL.session_date(t.entry_time) for t in _trades([0.0] * 120)]
    good = _trades([17.0, 17.0, -10.0] * 40)  # avg R = +0.8: not >= 1.5
    c = scorecard(good, days, CAL.session_date, 0.01)
    assert c["label"] == "EDGE NOT ESTABLISHED" and "average R" in c["reason"]
    assert c["profit_factor"] == pytest.approx(3.4)
    assert c["longest_losing_streak"] == 1 and c["max_drawdown_pts"] == 10.0
    assert c["breakeven_win_pct"] == pytest.approx(100 * 10 / 27)
    great = _trades([17.0] * 119 + [-10.0], risk=10.0 / 1.6)  # +2.7R winners
    assert scorecard(great, days, CAL.session_date, 0.0)["label"] == "PASS"
    assert scorecard(great, days, CAL.session_date, 0.0, zone_gate=False)["counts"] is False
    assert scorecard(_trades([-5.0, 2.0] * 60), days, CAL.session_date, 0.0)["label"] == "FAIL"
    assert scorecard(good, days, CAL.session_date, 0.6)["reason"] == "no better than random entries"


# ---- zones as a filter ---------------------------------------------------------------------------
def test_zone_filter_rules() -> None:
    bars, sess, lad = _synthetic()  # bar 2 dips into Demand 970-980
    assert zone_ok(bars, sess, 2, "long", lad, "at_zone")
    assert zone_ok(bars, sess, 4, "long", lad, "at_zone")  # touch 2 bars back still counts
    assert not zone_ok(bars, sess, 5, "long", lad, "at_zone")
    assert not zone_ok(bars, sess, 2, "short", lad, "at_zone")
    # not into zone: Supply 1020-1030, width 10 -> longs closing in [1010, 1030] are dropped
    assert not zone_ok(bars, sess, 5, "long", lad, "not_into_zone")  # close 1010
    assert zone_ok(bars, sess, 4, "long", lad, "not_into_zone")  # close 1004
    assert zone_ok(bars, sess, 5, "short", lad, "not_into_zone")


def test_filter_lift_share() -> None:
    base = [float(x) for x in range(-50, 50)]
    assert filter_lift(base, [40.0, 45.0, 49.0], seed=1) < 0.01  # picks the best trades
    assert filter_lift(base, [-40.0, -45.0, -49.0], seed=1) > 0.99
    assert math.isnan(filter_lift(base, [], seed=1))

"""`pine.flow_candles` (C21): colour rules, z-scores, bubbles, missing flow, restart."""

import math
from datetime import date, datetime, timedelta
from typing import Any

import pytest

import nifty.engines.flow  # noqa: F401
from nifty.contracts import Bar, Instrument
from nifty.engines.flow.engine import (
    BUY,
    EXHAUST,
    OPERATOR,
    SELL,
    FlowParams,
    bubble_tier,
    candle_color,
)  # fmt: skip
from nifty.engines.pinekit import TodZScore, ZScore
from nifty.engines.runner import RunResult, run_batch, run_with_restart
from tests.helpers import CAL, bar

INDEX = Instrument(
    instrument_id="csv:T", provider="csv", tradingsymbol="T", tick_size=0.05,
    instrument_type="INDEX",
)  # fmt: skip
P = FlowParams.model_validate({})


def test_strong_buy_and_sell_need_delta_z_and_the_candle_to_agree() -> None:
    assert candle_color(2.5, 0.0, 9, 100, 106, 99, 105, P) == BUY
    assert candle_color(-2.5, 0.0, -9, 105, 106, 99, 100, P) == SELL
    assert candle_color(2.5, 0.0, 9, 105, 106, 99, 100, P) == 0  # buying, down bar, normal volume
    assert candle_color(1.9, 0.0, 9, 100, 106, 99, 105, P) == 0
    assert candle_color(math.nan, math.nan, 9, 100, 106, 99, 105, P) == 0


def test_operator_absorption_small_body_and_exhaustion() -> None:
    # big volume, delta against the candle
    assert candle_color(0.5, 2.2, -5, 100, 106, 99, 105, P) == OPERATOR
    assert candle_color(0.5, -2.2, 5, 105, 106, 99, 100, P) == OPERATOR  # |volume z| as briefed
    # big volume, small body
    assert candle_color(0.0, 2.0, 5, 100, 104, 96, 101, P) == OPERATOR
    assert candle_color(0.0, 1.9, 5, 100, 104, 96, 101, P) == 0
    g = FlowParams.model_validate({"exhaustion_green": True})
    assert candle_color(0.5, 2.2, -5, 100, 106, 99, 105, g) == EXHAUST  # up bar
    assert candle_color(0.5, 2.2, 5, 105, 106, 99, 100, g) == OPERATOR  # down bar stays yellow
    d = FlowParams.model_validate({"yellow_src": "delta"})
    assert candle_color(-2.1, 0.0, -5, 100, 106, 99, 105, d) == OPERATOR
    assert candle_color(-2.1, 0.0, -5, 100, 106, 99, 105, P) == 0


def test_bubble_tiers() -> None:
    bands = [3.0, 6.0, 9.0, 12.0]
    assert [bubble_tier(z, bands) for z in (2.9, 3.0, 6.5, 9.0, 15.0, math.nan)] == [
        0, 1, 2, 3, 4, 0,
    ]  # fmt: skip


def test_zscores() -> None:
    z = ZScore(4, 3)
    assert math.isnan(z.update(1.0)) and math.isnan(z.update(3.0))
    assert z.update(5.0) == pytest.approx((5 - 3) / math.sqrt(8 / 3))
    t = TodZScore(3, 2)
    assert math.isnan(t.update("555", 10.0)) and math.isnan(t.update("555", 20.0))
    assert math.isnan(t.update("560", 1.0))  # another slot has its own history
    assert t.update("555", 30.0) == pytest.approx((30 - 15) / 5)  # vs earlier sessions only


# ---- engine runs ---------------------------------------------------------------------------
def index_1m(d: date, n: int) -> list[Bar]:
    o = CAL.session_bounds(d)[0]
    out = []
    for i in range(n):
        up = i % 3 != 0
        c = 25000 + (i % 7)
        out.append(bar(o + timedelta(minutes=i), c - 2 if up else c + 2, c + 3, c - 3, c,
                       0.0, volume_kind="absent"))  # fmt: skip
    return out


def flow(bars: list[Bar], spike: int) -> dict[datetime, tuple[float, float]]:
    out = {}
    for i, b in enumerate(bars):
        base = 100.0 + (i * 13) % 40
        out[b.bar_start_utc] = (base + 2000.0, base) if i == spike else (base, base + (i % 5))
    return out


def run(bars: list[Bar], ff: dict[datetime, tuple[float, float]] | None, **p: Any) -> RunResult:
    return run_batch("pine.flow_candles", p, bars, "1m", instrument=INDEX, calendar=CAL,
                     fut_flow_1m=ff)  # fmt: skip


def test_spike_of_buying_on_an_up_bar_is_strong_buy_with_a_bubble() -> None:
    bars = index_1m(date(2026, 11, 2), 60)
    r = run(bars, flow(bars, spike=40))
    p = r.plots[40][1]
    assert p["flow_color"] == BUY and p["delta_z"] is not None and p["delta_z"] >= 2
    assert all(q["flow_color"] is None for _, q in r.plots[:20])  # z warm-up
    bub = [o for o in r.overlays if o.kind == "marker"]
    assert [o.t0 for o in bub] == [bars[40].bar_start_utc]
    assert bub[0].style["role"] == "buy" and bub[0].style["bubble"] >= 1
    assert bub[0].p0 == bars[40].low  # buying below the candle
    sold = {m: (s, b) for m, (b, s) in flow(bars, spike=40).items()}
    sell = [o for o in run(bars, sold).overlays if o.kind == "marker"]
    assert sell[0].style["role"] == "sell" and sell[0].p0 == bars[40].high  # selling above it


def test_bars_without_flow_stay_normal() -> None:
    bars = index_1m(date(2026, 11, 2), 60)
    ff = flow(bars, spike=40)
    del ff[bars[40].bar_start_utc]
    r = run(bars, ff)
    assert r.plots[40][1]["flow_color"] is None and r.plots[40][1]["delta"] is None
    none = run(bars, None)
    assert all(q["flow_color"] is None for _, q in none.plots)
    assert none.panel is not None and "no futures ticks" in none.panel["rows"][0]["value"]


def test_5m_bars_sum_their_minutes() -> None:
    bars = index_1m(date(2026, 11, 2), 30)
    ff = flow(bars, spike=99)
    r = run_batch("pine.flow_candles", {}, bars, "5m", instrument=INDEX, calendar=CAL,
                  fut_flow_1m=ff)  # fmt: skip
    first = bars[:5]
    want = sum(ff[b.bar_start_utc][0] - ff[b.bar_start_utc][1] for b in first)
    assert r.plots[0][1]["delta"] == pytest.approx(want)


def test_no_lookahead_and_restart_matches_batch() -> None:
    bars = index_1m(date(2026, 11, 2), 80) + index_1m(date(2026, 11, 3), 80)
    ff = flow(bars, spike=60)
    for params in ({}, {"tod_baseline": True, "tod_min": 2}):
        full = run(bars, ff, **params)
        part = run(bars[:100], ff, **params)
        assert part.plots == full.plots[:100]
        rs = run_with_restart("pine.flow_candles", params, bars, "1m", cut=70, instrument=INDEX,
                              calendar=CAL, fut_flow_1m=ff)  # fmt: skip
        assert rs.plots == full.plots and rs.overlays == full.overlays


def test_colour_settings_default_strong_selling_magenta() -> None:
    ui = FlowParams.model_validate({}).ui
    assert ui.color_strong_sell == "#e040fb"  # not black: invisible on a dark chart
    assert (
        len({ui.color_strong_buy, ui.color_strong_sell, ui.color_operator, ui.color_exhaustion})
        == 4
    )

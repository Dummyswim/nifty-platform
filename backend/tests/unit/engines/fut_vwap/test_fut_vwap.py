"""`pine.fut_vwap` (C20): per-minute futures-volume VWAP, TWAP fallback, MVWAP, restart."""

from datetime import date, datetime, timedelta
from typing import Any

import pytest

import nifty.engines.fut_vwap  # noqa: F401
import nifty.engines.nvs  # noqa: F401
from nifty.contracts import Bar, Instrument
from nifty.engines.pinekit import SessionVwap
from nifty.engines.runner import RunResult, run_batch, run_with_restart
from tests.helpers import CAL, bar

INDEX = Instrument(
    instrument_id="csv:T", provider="csv", tradingsymbol="T", tick_size=0.05,
    instrument_type="INDEX",
)  # fmt: skip
D1, D2 = date(2026, 11, 2), date(2026, 11, 3)


def index_1m(d: date, n: int = 30) -> list[Bar]:
    o = CAL.session_bounds(d)[0]
    out = []
    for i in range(n):
        c = 25000 + 3 * i - (i % 4) * 5
        out.append(bar(o + timedelta(minutes=i), c - 1, c + 2, c - 2, c, 0.0, volume_kind="absent"))
    return out


def vol(bars: list[Bar], f: Any = lambda i: 100.0 + (i * 37) % 500) -> dict[datetime, float]:
    return {b.bar_start_utc: f(i) for i, b in enumerate(bars)}


def run(
    bars: list[Bar], proxy: dict[datetime, float] | None, tf: str = "5m", **p: Any
) -> RunResult:
    return run_batch(
        "pine.fut_vwap", p, bars, tf, instrument=INDEX, calendar=CAL, proxy_volume_1m=proxy
    )


def tp(b: Bar) -> float:
    return (b.high + b.low + b.close) / 3


def test_session_vwap_helper() -> None:
    v = SessionVwap()
    v.add(10.0, None)
    assert not v.weighted and v.value == 10.0  # TWAP until a weight arrives
    v.add(20.0, 3.0)
    v.add(30.0, 1.0)
    assert v.weighted and v.value == pytest.approx((60 + 30) / 4) and v.miss == 1
    w = SessionVwap()
    w.load(v.state())
    assert w.value == v.value
    v.reset()
    assert v.value != v.value


def test_weights_each_minute_by_the_same_minutes_futures_volume() -> None:
    bars = index_1m(D1)
    fv = vol(bars)
    r = run(bars, fv)
    want = sum(tp(b) * fv[b.bar_start_utc] for b in bars) / sum(fv.values())
    assert r.plots[-1][1]["vwap"] == pytest.approx(want)
    assert all(p["twap"] is None for _, p in r.plots)


def test_missing_minute_is_left_out_and_no_volume_falls_back_to_labelled_twap() -> None:
    bars = index_1m(D1)
    fv = vol(bars)
    del fv[bars[7].bar_start_utc]
    r = run(bars, fv)
    keep = [b for b in bars if b.bar_start_utc in fv]
    want = sum(tp(b) * fv[b.bar_start_utc] for b in keep) / sum(fv.values())
    assert r.plots[-1][1]["vwap"] == pytest.approx(want)
    assert r.panel is not None and r.panel["rows"][3]["value"] == "1 / 30"
    t = run(bars, None)
    assert all(p["vwap"] is None for _, p in t.plots)
    assert t.plots[-1][1]["twap"] == pytest.approx(sum(map(tp, bars)) / len(bars))
    assert t.panel is not None and t.panel["rows"][0]["value"].startswith("TWAP")


def test_session_reset_and_mvwap_is_sma_of_vwap() -> None:
    bars = index_1m(D1) + index_1m(D2)
    fv = vol(bars)
    r = run(bars, fv, mvwap_len=3, mvwap_reset="continuous")  # old behaviour, unchanged
    vw = [float(p["vwap"] or 0.0) for _, p in r.plots]
    d2 = [b for b in bars if CAL.session_date(b.bar_start_utc) == D2][:5]
    first_d2 = sum(tp(b) * fv[b.bar_start_utc] for b in d2) / sum(fv[b.bar_start_utc] for b in d2)
    assert vw[6] == pytest.approx(first_d2)  # day 2 starts fresh
    assert r.plots[1][1]["mvwap"] is None and r.plots[2][1]["mvwap"] == pytest.approx(
        sum(vw[:3]) / 3
    )


def test_session_mvwap_restarts_each_session_with_an_expanding_window() -> None:
    bars = index_1m(D1) + index_1m(D2)
    fv = vol(bars)
    r = run(bars, fv, mvwap_len=3)  # default: session
    vw = [float(p["vwap"] or 0.0) for _, p in r.plots]
    mv = [p["mvwap"] for _, p in r.plots]
    assert mv[0] == pytest.approx(vw[0]) and mv[1] == pytest.approx((vw[0] + vw[1]) / 2)
    assert mv[4] == pytest.approx(sum(vw[2:5]) / 3)  # rolling once 3 bars exist
    assert mv[6] == pytest.approx(vw[6])  # day 2 bar 1: nothing carried over from day 1
    assert mv[7] == pytest.approx((vw[6] + vw[7]) / 2)
    cont = run(bars, fv, mvwap_len=3, mvwap_reset="continuous")
    assert cont.plots[6][1]["mvwap"] == pytest.approx(sum(vw[4:7]) / 3)  # spans the open


def test_on_1m_it_equals_nvs_vwap() -> None:
    """Same weights minute by minute: NVS's VWAP is untouched and agrees on a 1m chart."""
    bars = index_1m(D1)
    fv = vol(bars)
    a = run(bars, fv, tf="1m")
    b = run_batch("pine.nvs_scalper", {}, bars, "1m", instrument=INDEX, calendar=CAL,
                  proxy_volume_1m=fv)  # fmt: skip
    for (_, x), (_, y) in zip(a.plots, b.plots, strict=True):
        assert x["vwap"] == pytest.approx(y["vwap"])


def test_no_lookahead_and_restart_matches_batch() -> None:
    bars = index_1m(D1) + index_1m(D2)
    fv = vol(bars)
    full = run(bars, fv)
    part = run(bars[:40], fv)
    assert part.plots == full.plots[: len(part.plots)]
    rs = run_with_restart("pine.fut_vwap", {}, bars, "5m", cut=8, instrument=INDEX, calendar=CAL,
                          proxy_volume_1m=fv)  # fmt: skip
    assert rs.plots == full.plots

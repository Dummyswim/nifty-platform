"""`research.ghost_map` step 1a: registry, runs, colours, state, overlays, restart, error switch-off."""

import random
from datetime import date, datetime, timedelta
from typing import Any

import pytest

import nifty.engines.ghost_map  # noqa: F401
from nifty.contracts import Bar, Instrument
from nifty.engines.base import BUILTIN_ENGINE_MODULES, get_engine
from nifty.engines.ghost_map.state import in_overlap
from nifty.engines.runner import RunResult, run_batch, run_with_restart
from tests.helpers import CAL, bar

INDEX = Instrument(
    instrument_id="csv:T", provider="csv", tradingsymbol="T", tick_size=0.05,
    instrument_type="INDEX",
)  # fmt: skip
Flow = dict[datetime, tuple[float, float]]
EID = "research.ghost_map"
ALL_ON: dict[str, Any] = {"show_states": True, "show_patterns": True, "show_candles": True, "show_gaps": True,
          "show_colors": True}  # fmt: skip


def session_days(n: int, start: date = date(2026, 8, 3)) -> list[date]:
    out: list[date] = []
    d = start
    while len(out) < n:
        if CAL.is_session_day(d):
            out.append(d)
        d += timedelta(days=1)
    return out


def market(n_days: int, seed: int = 11, flow_days: int = 0) -> tuple[list[Bar], Flow]:
    """A random walk of 1m sessions; futures flow on the last `flow_days` sessions."""
    rnd = random.Random(seed)
    bars: list[Bar] = []
    ff: Flow = {}
    px = 25000.0
    days = session_days(n_days)
    for di, d in enumerate(days):
        t0 = CAL.session_bounds(d)[0]
        px += rnd.gauss(0, 80)
        drift = rnd.gauss(0, 0.4)
        for i in range(375):
            o = px
            c = o + drift + rnd.gauss(0, 5)
            h = max(o, c) + abs(rnd.gauss(0, 3))
            lo = min(o, c) - abs(rnd.gauss(0, 3))
            px = c
            t = t0 + timedelta(minutes=i)
            bars.append(bar(t, o, h, lo, c, 0.0, volume_kind="absent"))
            if di >= n_days - flow_days:
                base = 500 + rnd.random() * 300
                lean = (c - o) * 30 + (rnd.random() < 0.03) * 5000 * rnd.choice((1, -1))
                ff[t] = (max(0.0, base + lean), max(0.0, base - lean))
    return bars, ff


def run(bars: list[Bar], ff: Flow | None = None, tf: str = "3m", **p: Any) -> RunResult:
    return run_batch(EID, p, bars, tf, instrument=INDEX, calendar=CAL, fut_flow_1m=ff)


def ids(r: RunResult, part: str) -> list[str]:
    return [o.id for o in r.overlays if part in o.id]


@pytest.fixture(scope="module")
def mkt() -> tuple[list[Bar], Flow]:
    return market(40, flow_days=3)


def test_registered_with_its_class_facts() -> None:
    assert "nifty.engines.ghost_map" in BUILTIN_ENGINE_MODULES
    cls = get_engine(EID).cls
    assert (cls.default_timeframe, cls.warmup_sessions, cls.uses_fut_flow) == ("3m", 60, True)


def test_runs_at_defaults_with_colours_off(mkt: tuple[list[Bar], Flow]) -> None:
    bars, ff = mkt
    r = run(bars, ff)
    assert r.panel is not None and not any(
        "error" in row["label"].lower() for row in r.panel["rows"]
    )
    assert set(r.plots[0][1]) == {"gm_color", "phase", "score", "bias", "golden"}
    assert all(p["gm_color"] is None for _, p in r.plots)
    assert all(o.id.startswith("gm:") and "rule" in o.meta for o in r.overlays)


def test_proxy_colour_without_ticks_and_real_colour_with_them(mkt: tuple[list[Bar], Flow]) -> None:
    bars, ff = mkt
    r = run(bars, ff, show_colors=True)
    days = sorted({CAL.session_date(t) for t in ff})
    cut = CAL.session_bounds(days[0])[0]
    early = [p["gm_color"] for t, p in r.plots if t < cut and p["gm_color"] is not None]
    assert early  # the price proxy colours candles where there are no ticks
    assert r.panel is not None
    src = next(row["value"] for row in r.panel["rows"] if row["label"] == "Colour source")
    assert "ticks" in src  # the last bar has ticks
    states = [e for e in r.events if e.event_type == "state"]
    assert states and all("proxy" in e.payload for e in states)


def test_map_draws_states_patterns_and_gaps(mkt: tuple[list[Bar], Flow]) -> None:
    bars, ff = mkt
    r = run(bars, ff, **ALL_ON)
    assert ids(r, "gm:bf:") and ids(r, "gm:golden:")
    assert ids(r, "gm:pat:")
    assert ids(r, "gm:gap:")
    assert ids(r, "gm:candle:")
    phases = {p["phase"] for _, p in r.plots}
    assert len(phases) >= 3  # more than one phase over 40 sessions
    assert any(p["golden"] is not None for _, p in r.plots)


def test_no_lookahead_and_restart_matches_batch(mkt: tuple[list[Bar], Flow]) -> None:
    bars, ff = mkt
    full = run(bars, ff, **ALL_ON)
    cut = len(bars) - 200  # mid-session of the last (tick) day
    part = run(bars[:cut], ff, **ALL_ON)
    n = len(part.plots)
    assert part.plots == full.plots[:n]
    assert part.overlays == full.overlays[: len(part.overlays)]
    assert part.events == full.events[: len(part.events)]
    rs = run_with_restart(EID, ALL_ON, bars, "3m", cut=cut, instrument=INDEX, calendar=CAL,
                          fut_flow_1m=ff)  # fmt: skip
    assert rs.plots == full.plots and rs.overlays == full.overlays and rs.panel == full.panel


@pytest.mark.parametrize("tf", ["1m", "5m"])
def test_other_timeframes_run(tf: str) -> None:
    bars, ff = market(8)
    r = run(bars, None, tf, **ALL_ON)
    assert r.panel is not None and len(r.plots) == len(bars) // {"1m": 1, "5m": 5}[tf]


def test_warm_up_shows_na_not_a_wrong_state() -> None:
    bars, _ = market(3)
    r = run(bars, None, **ALL_ON)
    assert all(p["golden"] is None for _, p in r.plots)  # the first week is partial
    assert not ids(r, "gm:bf:")  # no daily zones before the daily ATR warms
    assert r.panel is not None
    assert any("warming up" in str(row["value"]) for row in r.panel["rows"])


def test_an_error_switches_the_engine_off(monkeypatch: pytest.MonkeyPatch) -> None:
    from nifty.engines.ghost_map import core

    def boom(self: Any, b: Any) -> Any:
        raise RuntimeError("boom")

    monkeypatch.setattr(core.GhostCore, "step", boom)
    bars, _ = market(1)
    r = run(bars[:30], None)
    assert all(p["gm_color"] is None for _, p in r.plots)
    assert r.panel is not None and "boom" in str(r.panel["rows"][0]["value"])


def test_compression_needs_the_first_bar_near_the_overlap() -> None:
    assert in_overlap(100.0, 110.0, 104.0, atr=10, k=0.5)
    assert in_overlap(100.0, 110.0, 114.9, atr=10, k=0.5)  # within 0.5 ATR above
    assert not in_overlap(100.0, 110.0, 116.0, atr=10, k=0.5)
    assert not in_overlap(100.0, 110.0, 104.0, atr=float("nan"), k=0.5)


def test_leg_high_keeps_the_bars_between_a_pivot_and_its_confirmation() -> None:
    from nifty.engines.ghost_map.core import BarIn, GhostCore
    from nifty.engines.ghost_map.params import GhostParams

    core = GhostCore(GhostParams.model_validate({}))
    t0 = CAL.session_bounds(date(2026, 11, 2))[0]
    # (high, low): a swing low at bar 3, a rally to 100 on bar 4, confirmed at bar 6
    hl = [(92, 90), (91, 89), (90, 88), (85, 80), (100, 86), (93, 87), (93.5, 88), (95, 94)]
    for i, (h, lo) in enumerate(hl):
        t = t0 + timedelta(minutes=3 * i)
        core.step(BarIn(t, t + timedelta(minutes=3), "2026-11-02", t0 + timedelta(hours=6),
                        t0.isoformat(), (h + lo) / 2, h, lo, (h + lo) / 2, None, None))  # fmt: skip
    # bar 4 gapped up beyond the leg; bar 7 (high 95) is not beyond the rally to 100
    assert core.gaps.cnt == 1


def test_window_end_is_none_when_the_bar_closes_at_it() -> None:
    from nifty.engines.ghost_map.core import GhostCore
    from nifty.engines.ghost_map.params import GhostParams

    core = GhostCore(GhostParams.model_validate({}))
    mid = CAL.session_bounds(date(2026, 11, 2))[0] - timedelta(minutes=555)  # 00:00 IST
    t = mid + timedelta(minutes=672)  # 11:12 IST
    assert core._win_end(t, t + timedelta(minutes=3), mid) is None
    t = mid + timedelta(minutes=669)
    assert core._win_end(t, t + timedelta(minutes=3), mid) == mid + timedelta(minutes=675)


def test_window_may_not_run_past_the_day_exit() -> None:
    from pydantic import ValidationError

    from nifty.engines.ghost_map.params import GhostParams

    with pytest.raises(ValidationError):
        GhostParams.model_validate({"win_to": 920})
    with pytest.raises(ValidationError):
        GhostParams.model_validate({"pm_window": True, "eod_exit": 890})


def test_core_snapshot_is_a_copy() -> None:
    from copy import deepcopy

    bars, _ = market(2)
    from nifty.engines.ghost_map.core import BarIn, GhostCore
    from nifty.engines.ghost_map.params import GhostParams

    core = GhostCore(GhostParams.model_validate({}))
    t0 = CAL.session_bounds(date(2026, 11, 2))[0]
    for i in range(10):
        t = t0 + timedelta(minutes=3 * i)
        b = bars[i]
        core.step(BarIn(t, t + timedelta(minutes=3), "2026-11-02", t0 + timedelta(hours=6),
                        t0.isoformat(), b.open, b.high, b.low, b.close, None, None))  # fmt: skip
    st = core.state()
    before = deepcopy(st)
    for i in range(10, 20):
        t = t0 + timedelta(minutes=3 * i)
        b = bars[i]
        core.step(BarIn(t, t + timedelta(minutes=3), "2026-11-02", t0 + timedelta(hours=6),
                        t0.isoformat(), b.open, b.high, b.low, b.close, None, None))  # fmt: skip
    assert st == before

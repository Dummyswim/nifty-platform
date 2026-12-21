"""`pine.flow_candles` GTI marks (step 4): defaults unchanged, detectors, engine wiring."""

import hashlib
import json
import os
import random
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

import nifty.engines.flow  # noqa: F401
from nifty.contracts import Bar, Instrument
from nifty.engines.runner import RunResult, run_batch
from tests.helpers import CAL, bar

INDEX = Instrument(
    instrument_id="csv:T", provider="csv", tradingsymbol="T", tick_size=0.05,
    instrument_type="INDEX",
)  # fmt: skip
Flow = dict[datetime, tuple[float, float]]


def session_days(n: int, start: date = date(2026, 9, 1)) -> list[date]:
    out: list[date] = []
    d = start
    while len(out) < n:
        if CAL.is_session_day(d):
            out.append(d)
        d += timedelta(days=1)
    return out


def market(n_days: int, seed: int = 7, gap_every: int = 0) -> tuple[list[Bar], Flow]:
    """A random walk of full 1m sessions with futures flow that follows the bar plus spikes.
    gap_every > 0 drops the flow of every n-th bar (missing ticks)."""
    rnd = random.Random(seed)
    bars: list[Bar] = []
    ff: Flow = {}
    px = 25000.0
    for d in session_days(n_days):
        t0 = CAL.session_bounds(d)[0]
        px += rnd.gauss(0, 60)  # overnight gap
        for i in range(375):
            o = px
            c = o + rnd.gauss(0, 6)
            h = max(o, c) + abs(rnd.gauss(0, 3))
            lo = min(o, c) - abs(rnd.gauss(0, 3))
            px = c
            t = t0 + timedelta(minutes=i)
            bars.append(bar(t, o, h, lo, c, 0.0, volume_kind="absent"))
            if gap_every and len(bars) % gap_every == 0:
                continue
            base = 500 + rnd.random() * 300
            lean = (c - o) * 20
            r = rnd.random()
            if r < 0.02:
                base *= 6  # operator volume
            elif r < 0.04:
                lean += 4000 * (1 if rnd.random() < 0.5 else -1)  # institutional delta
            ff[t] = (max(0.0, base + lean), max(0.0, base - lean))
    return bars, ff


def run(bars: list[Bar], ff: Flow | None, tf: str = "1m", **p: Any) -> RunResult:
    return run_batch("pine.flow_candles", p, bars, tf, instrument=INDEX, calendar=CAL,
                     fut_flow_1m=ff)  # fmt: skip


# ---- defaults unchanged: version 1 output pinned before any GTI change -------------------------
GOLDEN = Path(__file__).parent / "flow_golden_v1.json"
ID_FIELDS = {"engine_version", "config_hash", "event_id"}  # identity: changes with the version


def _canon(r: RunResult) -> str:
    def strip(d: dict[str, Any]) -> dict[str, Any]:
        return {k: v for k, v in d.items() if k not in ID_FIELDS}

    return json.dumps(
        {
            "plots": [[t.isoformat(), p] for t, p in r.plots],
            "events": [strip(e.model_dump(mode="json")) for e in r.events],
            "overlays": [strip(o.model_dump(mode="json")) for o in r.overlays],
            "panel": r.panel,
        },
        sort_keys=True,
        default=str,
    )


def _fingerprint(extra: dict[str, Any]) -> dict[str, Any]:
    bars, ff = market(25)
    cases = {
        "1m": ("1m", {}),
        "5m": ("5m", {}),
        "1m tod": ("1m", {"tod_baseline": True}),
    }
    out = {}
    for name, (tf, p) in cases.items():
        r = run(bars, ff, tf, **p, **extra)
        out[name] = {"sha256": hashlib.sha256(_canon(r).encode()).hexdigest(),
                     "overlays": len(r.overlays), "plots": len(r.plots)}  # fmt: skip
    return out


def test_defaults_reproduce_v1() -> None:
    got = _fingerprint({})
    if os.environ.get("FLOW_WRITE_GOLDEN") == "1":
        GOLDEN.write_text(json.dumps(got, indent=1, sort_keys=True) + "\n")
        pytest.skip("golden written")
    assert got == json.loads(GOLDEN.read_text())


# ---- GTI marks in the engine ---------------------------------------------------------------------
SWITCHES = ("show_lock", "show_trap", "show_fuel", "show_retest", "show_end", "show_bubble_check",
            "show_cluster", "show_two_black")  # fmt: skip
ALL_ON: dict[str, Any] = dict.fromkeys(SWITCHES, True)


def kinds(r: RunResult) -> set[str]:
    return {o.id.rsplit(":", 1)[1] for o in r.overlays if o.id.startswith("flow:gti:")}


def test_all_marks_fire_and_restart_matches_batch() -> None:
    from nifty.engines.runner import run_with_restart

    bars, ff = market(25)
    full = run(bars, ff, **ALL_ON)
    assert {"lock", "lock_break", "trap", "fuel_n", "lvt", "st", "be", "se", "bubble_ok",
            "cluster", "two_black"} <= kinds(full)  # fmt: skip
    assert full.plots == run(bars, ff).plots  # colours unchanged
    cut = 24 * 375 + 120  # mid-session of the last day
    part = run(bars[:cut], ff, **ALL_ON)
    assert part.plots == full.plots[:cut]
    assert part.overlays == full.overlays[: len(part.overlays)]
    rs = run_with_restart("pine.flow_candles", ALL_ON, bars, "1m", cut=cut, instrument=INDEX,
                          calendar=CAL, fut_flow_1m=ff)  # fmt: skip
    assert rs.overlays == full.overlays and rs.panel == full.panel


def test_missing_ticks_and_5m_bars_run_and_restart() -> None:
    from nifty.engines.runner import run_with_restart

    bars, ff = market(23, seed=3, gap_every=7)
    for tf, cut in (("1m", 22 * 375 + 50), ("5m", 22 * 375 + 200)):
        full = run(bars, ff, tf, **ALL_ON)
        assert kinds(full)
        rs = run_with_restart("pine.flow_candles", ALL_ON, bars, tf, cut=cut, instrument=INDEX,
                              calendar=CAL, fut_flow_1m=ff)  # fmt: skip
        assert rs.overlays == full.overlays


def test_each_switch_shows_only_its_marks() -> None:
    bars, ff = market(25)
    own = {"show_lock": {"lock", "lock_break"}, "show_trap": {"trap"},
           "show_fuel": {"fuel_n", "fuel"}, "show_retest": {"lvt", "st"}, "show_end": {"be", "se"},
           "show_bubble_check": {"bubble_ok"}, "show_cluster": {"cluster"},
           "show_two_black": {"two_black"}}  # fmt: skip
    for sw, ks in own.items():
        one: dict[str, Any] = {sw: True}
        got = kinds(run(bars, ff, **one))
        assert got and got <= ks, sw


def test_zone_marks_need_warm_daily_zones() -> None:
    bars, ff = market(15)  # fewer sessions than d_atr_len 20
    r = run(bars, ff, **ALL_ON)
    assert not kinds(r) & {"trap", "fuel_n", "fuel"}
    assert r.panel is not None
    assert any("warming up" in str(row["value"]) for row in r.panel["rows"])


def test_a_lock_open_at_the_close_does_not_carry_into_the_next_day() -> None:
    days = session_days(2)

    def locks(spike: int) -> list[datetime]:
        bars: list[Bar] = []
        ff: Flow = {}
        for d in days:
            t0 = CAL.session_bounds(d)[0]
            for i in range(375):
                t = t0 + timedelta(minutes=i)
                bars.append(bar(t, 100, 101, 99, 100, 0.0, volume_kind="absent"))
                big = d == days[0] and i == spike
                q = 500.0 + (i * 37) % 11  # evenly spread: volume z stays below 2
                ff[t] = (5000.0, 5000.0) if big else (q, q)
        r = run(bars, ff, show_lock=True)
        return [o.t0 for o in r.overlays if o.id.endswith(":lock")]

    day1 = CAL.session_bounds(days[0])[0]
    assert day1 + timedelta(minutes=200) in locks(200)  # a lock inside the day is drawn
    assert all(t > day1 + timedelta(minutes=374) for t in locks(360))  # open at the close: dropped


def test_defaults_add_nothing_to_snapshot_or_panel() -> None:
    from nifty.engines.flow.engine import FlowCandles, FlowParams

    bars, ff = market(2)
    r = run(bars, ff)
    assert all(not o.id.startswith("flow:gti:") for o in r.overlays)
    assert r.panel is not None and not any("GTI" in row["label"] for row in r.panel["rows"])
    on = run(bars, ff, show_bubble_check=True)
    assert on.panel is not None and any("Bubble net" in row["label"] for row in on.panel["rows"])
    from nifty.engines.context import EngineContext

    ctx = EngineContext.__new__(EngineContext)
    eng = FlowCandles(FlowParams.model_validate({}), ctx)
    assert "gti" not in eng.snapshot()


def _quiet_day(spike: int, edit: dict[int, tuple[float, float]] | None = None,
               no_flow: set[int] | None = None) -> tuple[list[Bar], Flow]:  # fmt: skip
    """Two flat sessions with a balanced volume spike (yellow) at minute `spike` of day 1.
    edit: minute -> (high, low) of day 1; no_flow: day-1 minutes without ticks."""
    bars: list[Bar] = []
    ff: Flow = {}
    for d in session_days(2):
        t0 = CAL.session_bounds(d)[0]
        day1 = d == session_days(1)[0]
        for i in range(375):
            t = t0 + timedelta(minutes=i)
            h, lo = (edit or {}).get(i, (101.0, 99.0)) if day1 else (101.0, 99.0)
            bars.append(bar(t, 100, h, lo, 100, 0.0, volume_kind="absent"))
            if day1 and i in (no_flow or set()):
                continue
            q = 500.0 + (i * 37) % 11
            ff[t] = (5000.0, 5000.0) if day1 and i == spike else (q, q)
    return bars, ff


def test_bars_without_ticks_still_count_for_price_windows() -> None:
    bars, ff = _quiet_day(200, edit={230: (150.0, 99.0)}, no_flow={230})
    r = run(bars, ff, show_lock=True)
    box = [o for o in r.overlays if o.id.endswith(":lock")]
    assert box and box[0].p0 == 150.0  # the tick-less bar's high is inside the lock box


def test_lock_box_is_drawn_as_projected_to_the_last_bar_end() -> None:
    bars, ff = _quiet_day(200)
    r = run(bars, ff, show_lock=True)
    box = next(o for o in r.overlays if o.id.endswith(":lock"))
    assert box.meta["status"] == "projected"
    assert box.t1 == box.t0 + timedelta(minutes=90)  # end of the lock's last bar

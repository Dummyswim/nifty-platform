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
    out, d = [], start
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

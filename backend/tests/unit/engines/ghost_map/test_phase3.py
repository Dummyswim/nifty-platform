"""Ghost Map Phase 3 step 1 on the engine: every switch off by default; everything on with OI and IV
restarts like batch; OI rules are silent without OI; the "oi" item; the calendar only breaks ties."""

import math
from datetime import datetime
from typing import Any

import pytest

from nifty.contracts import Bar
from nifty.engines.ghost_map.core import cal_order
from nifty.engines.ghost_map.params import GhostParams
from nifty.engines.runner import RunResult, run_batch, run_with_restart
from tests.helpers import CAL
from tests.unit.engines.ghost_map.test_engine import EID, INDEX, Flow, market

SWITCHES = ("oi_score", "use_t10", "use_t11", "use_s07", "cal_on")
P3_ALL: dict[str, Any] = dict.fromkeys(SWITCHES, True) | {"iv_min": 3, "min_conf": 1}
OI_IV = tuple[dict[datetime, float], dict[datetime, float]]


@pytest.fixture(scope="module")
def mkt() -> tuple[list[Bar], Flow, OI_IV]:
    bars, ff = market(30, seed=5, flow_days=10)
    oi = {b.bar_start_utc: 1e6 + 2e4 * math.sin(i / 40) for i, b in enumerate(bars)}
    iv = {b.bar_start_utc: 12.0 + 3 * math.sin(i / 700) for i, b in enumerate(bars)}
    return bars, ff, (oi, iv)


def run(bars: list[Bar], ff: Flow | None, oiv: OI_IV | None, **p: Any) -> RunResult:
    oi, iv = oiv if oiv is not None else (None, None)
    return run_batch(EID, p, bars, "3m", instrument=INDEX, calendar=CAL, fut_flow_1m=ff,
                     fut_oi_1m=oi, atm_iv_1m=iv)  # fmt: skip


def items(r: RunResult) -> list[str]:
    return [i for e in r.events if e.event_type == "signal" for i in e.payload["items"]]


def test_phase_3_defaults_off() -> None:
    p = GhostParams.model_validate({})
    assert not any(getattr(p, k) for k in SWITCHES)


def test_everything_on_restarts_like_batch(mkt: tuple[list[Bar], Flow, OI_IV]) -> None:
    bars, ff, oiv = mkt
    full = run(bars, ff, oiv, **P3_ALL)
    assert full.panel is not None
    labels = {r["label"] for r in full.panel["rows"]}
    assert {"Futures OI (5 bars)", "ATM IV (open, percentile)", "Moon (computed)"} <= labels
    for cut in (len(bars) // 2, len(bars) - 300):
        rs = run_with_restart(EID, P3_ALL, bars, "3m", cut=cut, instrument=INDEX, calendar=CAL,
                              fut_flow_1m=ff, fut_oi_1m=oiv[0], atm_iv_1m=oiv[1])  # fmt: skip
        assert rs.trades == full.trades and rs.plots == full.plots and rs.panel == full.panel


def test_oi_rules_silent_without_oi(mkt: tuple[list[Bar], Flow, OI_IV]) -> None:
    bars, ff, _ = mkt
    r = run(bars, ff, None, **(P3_ALL | {"min_conf": 0}))
    setups = {e.payload["setup"] for e in r.events if e.event_type in ("signal", "no_trade")}
    assert not setups & {"T-10", "T-11"}
    assert "oi" not in items(r)


def test_oi_item_appears(mkt: tuple[list[Bar], Flow, OI_IV]) -> None:
    bars, ff, oiv = mkt
    assert "oi" in items(run(bars, ff, oiv, min_conf=0, oi_score=True))
    assert "oi" not in items(run(bars, ff, oiv, min_conf=0))


def test_calendar_breaks_ties_only() -> None:
    assert cal_order([(1, 3), (-1, 3)], -1) == [1, 0]  # equal scores: the bias side first
    assert cal_order([(1, 4), (-1, 3)], -1) == [0, 1]  # unequal: unchanged
    assert cal_order([(1, 3), (-1, 3)], 0) == [0, 1]  # no bias: unchanged
    assert cal_order([(1, 2), (1, 3), (-1, 2)], -1) == [0, 1, 2]  # never past a different score
    assert cal_order([(1, 5), (-1, 3), (1, 5)], -1) == [0, 1, 2]
    assert cal_order([(1, 4), (1, 3), (-1, 3)], -1) == [0, 2, 1]  # adjacent equal scores only


def test_s07_samples_iv_even_on_compressed_bars(mkt: tuple[list[Bar], Flow, OI_IV]) -> None:
    """Review fix: a day-long compression (here a tight value area) must not skip the IV sampling
    and ranking, so the IV row reads the same with and without it."""
    bars, ff, oiv = mkt
    kw: dict[str, Any] = {"use_s07": True, "iv_min": 500, "vp_min": 3}

    def row(r: RunResult) -> str:
        assert r.panel is not None
        return str(next(x["value"] for x in r.panel["rows"]
                        if x["label"] == "ATM IV (open, percentile)"))  # fmt: skip

    assert row(run(bars, ff, oiv, **(kw | {"vp_comp": True}))) == row(run(bars, ff, oiv, **kw))


def test_oi_iv_needed_only_when_a_switch_uses_them() -> None:
    """Review fix: default Ghost Map runs do not load OI / IV."""
    from nifty.engines.ghost_map.engine import GhostMap

    assert not GhostMap.needs_fut_oi({})
    for k in ("oi_score", "use_t10", "use_t11", "use_s07"):
        assert GhostMap.needs_fut_oi({k: True})
    assert not GhostMap.needs_fut_oi({"cal_on": True})  # the calendar needs no market data


def test_restart_inside_armed_t10_t11(mkt: tuple[list[Bar], Flow, OI_IV]) -> None:
    """Review minor: restart one bar before a T-10 / T-11 idea, so the armed state crosses it."""
    bars, ff, oiv = mkt
    kw = P3_ALL | {"min_conf": 0}
    full = run(bars, ff, oiv, **kw)
    at = {b.bar_start_utc: i for i, b in enumerate(bars)}
    hit = {e.payload["setup"]: e.bar_start_utc for e in reversed(full.events)
           if e.payload.get("setup") in ("T-10", "T-11")}  # fmt: skip
    assert set(hit) == {"T-10", "T-11"}

    def evs(r: RunResult) -> list[tuple[str, datetime, dict[str, Any]]]:
        return [(e.event_type, e.bar_start_utc, e.payload) for e in r.events]  # not source_id

    for t in hit.values():
        rs = run_with_restart(EID, kw, bars, "3m", cut=at[t] - 3, instrument=INDEX, calendar=CAL,
                              fut_flow_1m=ff, fut_oi_1m=oiv[0], atm_iv_1m=oiv[1])  # fmt: skip
        assert evs(rs) == evs(full) and rs.trades == full.trades and rs.panel == full.panel


def test_s07_na_above_15m(mkt: tuple[list[Bar], Flow, OI_IV]) -> None:
    """Review minor: above 15 minutes a bar straddles 09:30, so the opening IV is n/a."""
    bars, ff, oiv = mkt
    r = run_batch(EID, {"use_s07": True, "iv_min": 2}, bars, "30m", instrument=INDEX,
                  calendar=CAL, fut_flow_1m=ff, fut_oi_1m=oiv[0], atm_iv_1m=oiv[1])  # fmt: skip
    assert r.panel is not None
    row = next(x["value"] for x in r.panel["rows"] if x["label"] == "ATM IV (open, percentile)")
    assert row == "n/a (chart above 15m)"


def test_t11_stop_above_highest_high_since_break() -> None:
    """Review minor: T-11's stop sits above the highest high since the break, not the break bar."""
    from types import SimpleNamespace

    from nifty.engines.ghost_map.core import P30, GhostCore
    from nifty.engines.ghost_map.oi import FlagBreak

    p = GhostParams.model_validate({"use_t11": True})
    fbs: list[FlagBreak | None] = [FlagBreak(1, "t", 102.0, 101.5, 100.0, 2.0, -50.0), None, None]
    core: Any = SimpleNamespace(p=p, p3=dict(P30), pf=SimpleNamespace(step=lambda *a: fbs.pop(0)))
    x: Any = SimpleNamespace(atr=1.0, read=0, flow2=[], zones=[], eps=0.1)

    def bar(h: float, c: float) -> Any:
        return SimpleNamespace(day="d", t=datetime(2026, 1, 1), o=c, h=h, lo=c - 0.5, c=c, oi=1.0)

    assert GhostCore._p3_cands(core, bar(102.2, 102.0), x, 0) == []  # break bar
    assert GhostCore._p3_cands(core, bar(103.0, 102.5), x, 0) == []  # higher, still outside
    (cd,) = GhostCore._p3_cands(core, bar(102.0, 101.0), x, 0)  # back inside the flag
    assert cd.setup == "T-11" and cd.stop == 103.0 + p.sl_buf

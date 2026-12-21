"""Ghost Map Phase 2 on the engine: everything on runs and restarts; flow rules stay silent
without ticks; the Bollinger, profile and colour switches change only what they own."""

from typing import Any

import pytest

from nifty.contracts import Bar
from nifty.engines.ghost_map.params import GhostParams
from nifty.engines.runner import run_with_restart
from tests.helpers import CAL
from tests.unit.engines.ghost_map.test_engine import EID, INDEX, Flow, market, run

P2_SETUPS = ("use_x04", "use_i09", "use_i10", "use_s09", "use_ir02")
P2_ALL: dict[str, Any] = {k: True for k in (*P2_SETUPS, "fuel_inst", "bubble_score", "be_veto",
                                            "use_i11", "mixed_full", "bb_score", "vp_comp",
                                            "bb_phase", "show_profile")} | {
    "h_min": 1, "min_conf": 1, "vp_min": 3, "bb15_min": 10}  # fmt: skip
P2_IDS = {"X-04", "I-09", "I-10", "S-09", "IR-02"}


@pytest.fixture(scope="module")
def mkt() -> tuple[list[Bar], Flow]:
    return market(30, seed=5, flow_days=10)


def test_phase_2_defaults_are_all_off() -> None:
    p = GhostParams.model_validate({})
    assert not any(getattr(p, k) for k in P2_ALL if k not in ("h_min", "min_conf", "vp_min",
                                                               "bb15_min"))  # fmt: skip
    assert p.h_min == 0


def test_everything_on_runs_and_restarts_like_batch(mkt: tuple[list[Bar], Flow]) -> None:
    bars, ff = mkt
    full = run(bars, ff, **P2_ALL)
    assert full.panel is not None
    assert not any("error" in r["label"].lower() for r in full.panel["rows"])
    labels = {r["label"] for r in full.panel["rows"]}
    assert {"Bollinger (15m)", "Value area (yesterday)", "Bubbles (session net)"} <= labels
    rs = run_with_restart(EID, P2_ALL, bars, "3m", cut=len(bars) - 300, instrument=INDEX,
                          calendar=CAL, fut_flow_1m=ff)  # fmt: skip
    assert rs.trades == full.trades and rs.plots == full.plots and rs.panel == full.panel
    assert [o.id for o in full.overlays if o.id.startswith("gm:vp:")]


def test_flow_rules_are_silent_without_ticks(mkt: tuple[list[Bar], Flow]) -> None:
    bars, _ = mkt
    r = run(bars, None, **P2_ALL)
    sig = {e.payload["setup"] for e in r.events if e.event_type in ("signal", "no_trade")}
    assert not sig & (P2_IDS - {"IR-02", "S-09"})  # IR-02 / S-09 need volume: none here either
    assert not sig & {"IR-02", "S-09"}


def test_bollinger_score_adds_its_item(mkt: tuple[list[Bar], Flow]) -> None:
    bars, ff = mkt
    r = run(bars, ff, min_conf=0, bb_score=True)
    items = [i for e in r.events if e.event_type == "signal" for i in e.payload["items"]]
    assert "bb" in items
    r0 = run(bars, ff, min_conf=0)
    assert "bb" not in [i for e in r0.events if e.event_type == "signal"
                        for i in e.payload["items"]]  # fmt: skip


def test_h_min_strips_colours(mkt: tuple[list[Bar], Flow]) -> None:
    bars, ff = mkt
    n0 = sum(p["gm_color"] is not None for _, p in run(bars, ff, show_colors=True).plots)
    n4 = sum(p["gm_color"] is not None
             for _, p in run(bars, ff, show_colors=True, h_min=4).plots)  # fmt: skip
    assert n4 < n0


def test_mixed_full_is_silent_without_ticks(mkt: tuple[list[Bar], Flow]) -> None:
    """Review fix: the P-02 conflict is part of the [flow] B-07 set, so no ticks = no change."""
    bars, _ = mkt
    a, b = run(bars, None, min_conf=1), run(bars, None, min_conf=1, mixed_full=True)
    key = [(e.event_type, e.bar_start_utc, e.payload) for e in a.events]
    assert key == [(e.event_type, e.bar_start_utc, e.payload) for e in b.events]


def test_fuel_inst_never_counts_proxy_bars() -> None:
    """Review fix: proxy SELL candles (code 2) in a buy zone are not tick fuel."""
    from datetime import UTC, datetime, timedelta

    from nifty.engines.ghost_map.core import BarIn, GhostCore

    core = GhostCore(GhostParams.model_validate({"fuel_inst": True}))
    t = datetime(2026, 12, 1, 4, 0, tzinfo=UTC)
    for i in range(5):
        b = BarIn(t + timedelta(minutes=3 * i), t + timedelta(minutes=3 * i + 3), "2026-12-01",
                  t + timedelta(hours=6), "x", 100.0, 101.0, 98.0, 98.5, None, None)  # fmt: skip
        core._tick(b, 2, float("nan"), float("nan"), -1, 5.0, True, False)
    assert core.g["fuel"] == [0, 0]

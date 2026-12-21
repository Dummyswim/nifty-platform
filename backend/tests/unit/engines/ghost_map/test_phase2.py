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


def _core(**kw: Any) -> Any:
    from nifty.engines.ghost_map.core import GhostCore

    return GhostCore(GhostParams.model_validate(kw))


def _bar(i: int, c: float = 100.0) -> Any:
    from datetime import UTC, datetime, timedelta

    from nifty.engines.ghost_map.core import BarIn

    t = datetime(2026, 12, 1, 4, 0, tzinfo=UTC) + timedelta(minutes=3 * i)
    return BarIn(t, t + timedelta(minutes=3), "2026-12-01", t + timedelta(hours=6), "x", c,
                 c + 1, c - 1, c, (100.0, 10.0), None)  # fmt: skip


def test_cluster_counts_valid_bubbles_only() -> None:
    """Minor fix (I-07): buying bubbles that never get a blue bar are not cluster signals."""
    core = _core(use_i11=True)
    hits = [h for i in range(4) for h in core._flow2(_bar(i), 0, 0.0, 10.0, 5.0, False)]
    assert not [h for h in hits if h.kind == "cluster"]


def test_late_valid_bubble_marks_its_own_bar() -> None:
    """Minor fix: a bubble confirmed by the next bar's blue marks the bubble's bar in B-07."""
    core = _core(mixed_full=True)
    core._flow2(_bar(0), 0, 0.0, 10.0, 5.0, False)  # buying bubble, not yet valid
    core.g["mix"] = [[101.0, 99.0, False, False, 0]]  # bar 0 as _gate_state left it
    core._flow2(_bar(1), 1, 0.0, 0.0, 5.0, False)  # blue: bar 0's bubble is valid
    assert core.g["mix"][-1][2] is True and core.g["mx"][0] is False


def test_bucket_and_half_keys() -> None:
    """Minor fix: 15m buckets start at 09:15 and carry the session; a bar belongs to the half
    holding its midpoint; charts above 15m have no 15m buckets (n/a)."""
    from datetime import UTC, datetime, timedelta

    from nifty.engines.ghost_map.core import bucket15, half_of

    m = datetime(2026, 11, 30, 18, 30, tzinfo=UTC)  # 00:00 IST, 1 Dec

    def at(mins: float) -> datetime:
        return m + timedelta(minutes=mins)

    k = [bucket15("d1", at(x), 3, m) for x in (555, 567, 570)]
    assert k[0] == k[1] != k[2]
    assert bucket15("d1", at(555), 3, m) != bucket15("d2", at(555), 3, m)
    assert bucket15("d1", at(555), 30, m) is None
    assert half_of(at(741), at(744), m) == 1 and half_of(at(738), at(741), m) == 0
    assert half_of(at(720), at(780), m) == 1  # midpoint 12:30


def test_everything_on_without_ticks_restarts_like_batch(mkt: tuple[list[Bar], Flow]) -> None:
    bars, _ = mkt
    full = run(bars, None, **P2_ALL)
    for cut in (len(bars) // 2, len(bars) - 300):
        rs = run_with_restart(EID, P2_ALL, bars, "3m", cut=cut, instrument=INDEX, calendar=CAL,
                              fut_flow_1m=None)  # fmt: skip
        assert rs.trades == full.trades and rs.plots == full.plots and rs.panel == full.panel


def test_bollinger_15m_is_na_above_15m(mkt: tuple[list[Bar], Flow]) -> None:
    bars, ff = mkt
    r = run(bars, ff, tf="30m", bb_phase=True)
    assert r.panel is not None
    row = next(x for x in r.panel["rows"] if x["label"] == "Bollinger (15m)")
    assert row["value"] == "n/a (chart above 15m)"


def test_candle_wins_over_indicators_in_mixed_full() -> None:
    """User 2026-12-21 (P-02): the candle outranks the indicators, so a candle read against the
    Bollinger mid is not a mixed signal."""
    core = _core(mixed_full=True)
    core.vp_prev = {"poc": 120.0, "val": 115.0, "vah": 125.0}  # close 100 under the value area
    core._flow2(_bar(0), 0, 0.0, 0.0, 5.0, False)
    assert core.g["mx"] == [False, False]

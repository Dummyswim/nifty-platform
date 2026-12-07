"""Balu v3 phase 1: level lifecycle, the sweep -> reclaim -> confirm -> 1.5R rule with NO TRADE
reasons (stubbed Balu zones), and batch == incremental == restart on oracle bars."""

from datetime import date, timedelta
from types import SimpleNamespace
from typing import Any

import pytest

import nifty.engines.balu_v3  # noqa: F401
from nifty.contracts import EngineOutput
from nifty.engines.balu_v3.engine import BaluV3Engine
from nifty.engines.balu_v3.levels import FRESH, RECLAIMED, SWEPT, Level, step
from nifty.engines.balu_v3.params import BaluV3Params
from nifty.engines.context import PriorDay
from nifty.engines.runner import run_batch, run_incremental, run_with_restart
from tests.helpers import CAL, NOW, bar
from tests.unit.engines.balu.test_properties import KW, view
from tests.unit.engines.balu.test_properties import bars as bars  # noqa: F401  (fixture)

D = date(2026, 11, 3)


def lv(px: float = 100.0, above: bool = True) -> Level:
    return Level("PDL", px, D.isoformat(), NOW, above)


# ---- lifecycle ---------------------------------------------------------------------------------
def test_sweep_and_reclaim_on_one_bar_only_from_fresh() -> None:
    x = lv()
    assert step(x, 103, 101, 102) == (False, False) and x.state == FRESH  # not touched
    assert (
        step(x, 102, 98, 101) == (True, True) and x.state == RECLAIMED
    )  # took the low, closed back
    assert step(x, 102, 97, 101) == (False, False)  # second dip: stops already gone


def test_break_then_reclaim_is_no_sweep() -> None:
    x = lv()
    assert step(x, 101, 97, 98) == (True, False) and x.state == SWEPT and not x.above
    assert step(x, 99, 97, 98) == (False, False) and x.state == SWEPT
    assert step(x, 102, 98, 101) == (True, False) and x.state == RECLAIMED


def test_high_level_mirrors() -> None:
    x = lv(110.0, above=False)
    assert step(x, 112, 107, 108) == (True, True) and x.state == RECLAIMED


# ---- trigger engine with stubbed Balu zones ----------------------------------------------------
class FakeInner:
    def __init__(self) -> None:
        z = SimpleNamespace(top=24990.0, bot=24970.0, is_demand=True, mitigated=False,
                            is_projected=False)  # fmt: skip
        self.slots: dict[str, Any] = {
            "zones": SimpleNamespace(zones=[z]),
            "core": SimpleNamespace(s=SimpleNamespace(day_len=0, or_high=0.0, or_low=0.0)),
        }

    def on_bar(self, b: Any) -> EngineOutput:
        s = self.slots["core"].s
        s.day_len += 1
        if s.day_len == 1:
            s.or_high, s.or_low = b.high, b.low
        elif s.day_len <= 3:
            s.or_high, s.or_low = max(s.or_high, b.high), min(s.or_low, b.low)
        return EngineOutput()


def make(**p: Any) -> BaluV3Engine:
    ctx = SimpleNamespace(
        timeframe="5m", calendar=CAL, mintick=0.05,
        prior_day=lambda b: PriorDay(D - timedelta(days=1), 25200.0, 24980.0, 25100.0),
    )  # fmt: skip
    eng = BaluV3Engine(BaluV3Params(**p), ctx)  # type: ignore[arg-type]
    eng.inner = FakeInner()  # type: ignore[assignment]
    return eng


def feed(eng: BaluV3Engine, ohlc: list[tuple[float, float, float, float]]) -> list[EngineOutput]:
    open_, _ = CAL.session_bounds(D)
    return [
        eng.on_bar(bar(open_ + timedelta(minutes=5 * i), o, h, lo, c, tf="5m"))
        for i, (o, h, lo, c) in enumerate(ohlc)
    ]


# opening range 25000..25040 (ORH 25040 fresh); then a dip through PDL 24980 inside the demand zone
OPEN = [(25020, 25040, 25010, 25030), (25030, 25035, 25005, 25010), (25010, 25020, 25000, 25015)]
SWEEP = (25010, 25012, 24972, 25001)  # low 24972 < PDL, close back above, overlaps zone


def kinds(outs: list[EngineOutput]) -> list[tuple[str, dict[str, Any]]]:
    return [(e.event_type, e.payload) for o in outs for e in o.events]


def test_confirmed_sweep_emits_buy_ce_with_stop_target_and_marker() -> None:
    outs = feed(make(min_rr=0.5), [*OPEN, SWEEP, (25002, 25012, 25000, 25010)])
    (typ, p), = kinds(outs)  # fmt: skip
    assert typ == "signal" and p["side"] == "BUY" and p["option"] == "CE" and p["level"] == "PDL"
    assert p["stop"] == 24970 and p["target"] == 25040 and p["target_level"] == "ORH"
    assert p["rr_after_cost"] == pytest.approx((30 - 3) / 40)
    assert any(o.id.startswith("v3s:") and o.text == "⚡ Buy CE" for o in outs[-1].overlay_ops)


def test_rejections_say_no_trade_in_plain_words() -> None:
    # min_rr 1.5: 30 points to ORH for 40 points of risk is too close
    outs = feed(make(min_rr=1.5), [*OPEN, SWEEP, (25002, 25012, 25000, 25010)])
    (typ, p), = kinds(outs)  # fmt: skip
    assert typ == "alert" and p["kind"] == "no_trade" and p["reason"].startswith("Target too close")
    # next candle red -> not confirmed
    (_, p), = kinds(feed(make(min_rr=0.5), [*OPEN, SWEEP, (25001, 25003, 24990, 24992)]))  # fmt: skip
    assert p["reason"] == "The next candle did not confirm the turn."
    # no zone near the swept level
    eng = make(min_rr=0.5)
    book: Any = eng.inner.slots["zones"]
    book.zones[0].is_demand = False
    (_, p), = kinds(feed(eng, [*OPEN, SWEEP]))  # fmt: skip
    assert p["reason"] == "PDL was swept away from any Balu demand (buy) zone."


def test_levels_drawn_dotted_and_expired_next_session() -> None:
    eng = make(min_rr=0.5)
    outs = feed(eng, [*OPEN, SWEEP])
    lines = [o for out in outs for o in out.overlay_ops if o.kind == "hline"]
    assert {o.meta["level"] for o in lines} == {"PDH", "PDL", "ORH", "ORL"}
    assert all(o.style["dotted"] for o in lines)
    assert [o.meta["state"] for o in lines if o.meta["level"] == "PDL"] == [FRESH, RECLAIMED]
    nxt = D + timedelta(days=1)
    open2, _ = CAL.session_bounds(nxt)
    out = eng.on_bar(bar(open2, 25000, 25001, 24999, 25000, tf="5m"))
    exp = [o for o in out.overlay_ops if o.meta.get("state") == "expired"]
    assert len(exp) == 4 and all(o.t1 is not None for o in exp)
    assert [e.payload["reason"] for e in out.events] == [
        "The day ended before the next candle could confirm."
    ]


# ---- runner properties on real bars --------------------------------------------------------------
def test_batch_equals_incremental_and_restart(bars) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    eid = "research.balu_v3"
    batch = run_batch(eid, {}, bars, "5m", **KW)
    assert any(o.kind == "hline" for o in batch.overlays) and any(
        o.kind == "zone" for o in batch.overlays
    )
    assert view(run_incremental(eid, {}, bars, "5m", **KW)) == view(batch)
    for cut in (7, 90, 205, 330):
        assert view(run_with_restart(eid, {}, bars, "5m", cut=cut, **KW)) == view(batch)

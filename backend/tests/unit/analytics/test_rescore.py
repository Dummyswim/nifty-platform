"""C18: pass rule v2, minimum stop, cost share of R, no-stop exits, v1 kept unchanged."""

import math
from datetime import UTC, date, datetime, timedelta

from nifty.analytics.strategy_test import (
    Signal,
    _rescore_table,
    rescore_row,
    scorecard,
    simulate,
    verdict_v2,
)
from nifty.contracts import TradeRecord
from tests.helpers import CAL, bar

T0 = datetime(2026, 1, 5, 4, 0, tzinfo=UTC)


def _trades(nets: list[float], risk: float | None = 10.0) -> tuple[list[TradeRecord], list[date]]:
    """One trade per session (weekdays from 5 Jan 2026), net points `nets`, stop `risk`."""
    out, days = [], []
    d = date(2026, 1, 5)
    for i, n in enumerate(nets):
        while not CAL.is_session_day(d):
            d += timedelta(days=1)
        t = CAL.session_bounds(d)[0] + timedelta(minutes=30)
        out.append(
            TradeRecord(
                trade_id=f"t{i}",
                engine_id="e",
                instrument_id="c",
                side="long",
                entry_time=t,
                entry_px=100.0,
                exit_time=t + timedelta(minutes=5),
                exit_px=100.0 + n + 3,
                exit_reason="X",
                gross_pts=n + 3,
                cost_pts=3.0,
                net_pts=n,
                r_multiple=None if risk is None else n / risk,
                flags=[] if risk is None else [f"risk_pts={risk:.2f}"],
            )  # fmt: skip
        )
        days.append(d)
        d += timedelta(days=1)
    return out, days


def test_verdict_v2_pass_and_pf_fail() -> None:
    # +17.5 / -12.5 alternating, risk 10: avg +0.25R, PF 1.4, every split positive, 120 trades
    tr, days = _trades([17.5, -12.5] * 60)
    v = verdict_v2(tr, days, CAL.session_date, 0.01)
    assert v["avg_r"] == 0.25 and round(v["profit_factor"], 2) == 1.4
    assert v["passed"] and v["heldout_trades"] == 30
    tr2, _ = _trades([15.0, -12.5] * 60)  # PF 1.2
    v2 = verdict_v2(tr2, days, CAL.session_date, 0.01)
    assert not v2["passed"] and "profit factor > 1.3" in v2["reason"]
    assert not verdict_v2(tr, days, CAL.session_date, 0.2)["passed"]  # no better than random


def test_min_stop_skips_swing_and_widens_fixed() -> None:
    d = date(2026, 10, 6)
    t0 = CAL.session_bounds(d)[0]
    path = [(110, 112, 100, 111), (111, 113, 104, 112), (112, 114, 105, 113),
            (113, 115, 106, 114), (114, 116, 107, 115), (108, 120, 107, 119),
            (119, 125, 118, 124), (124, 126, 120, 125)]  # fmt: skip
    bars = [bar(t0 + timedelta(minutes=i), *p) for i, p in enumerate(path)]
    sess = [d] * len(bars)
    atr = [10.0] * len(bars)
    sig = Signal(4, "long")  # entry 108; 5-bar low 100 -> swing risk 8 + 0.1 ATR = 9
    sk: dict[str, int] = {}
    assert simulate(bars, sess, sig, "swing", atr, 3.0, "e", "c", min_stop=10, skips=sk) is None
    assert sk == {"min_stop": 1}
    t = simulate(bars, sess, sig, "swing", atr, 3.0, "e", "c", min_stop=5)
    assert t is not None and "risk_pts=9.00" in t.flags
    f = simulate(bars, sess, sig, "fixed", atr, 3.0, "e", "c", min_stop=15)
    assert f is not None and "risk_pts=15.00" in f.flags and "widened_stop" in f.flags
    f12 = simulate(bars, sess, sig, "fixed", atr, 3.0, "e", "c", min_stop=10)
    assert f12 is not None and "risk_pts=12.00" in f12.flags and "widened_stop" not in f12.flags


def test_cost_share_of_r() -> None:
    tr, days = _trades([5.0, -18.0] * 3, risk=15.0)
    row = rescore_row("x", tr, {}, days, CAL.session_date, 0.5, 3.0)
    assert row["avg_stop_pts"] == 15.0 and row["cost_pct_r"] == 20.0


def test_no_stop_exit_has_no_r() -> None:
    tr, days = _trades([5.0, -3.0] * 60, risk=None)
    row = rescore_row("hold", tr, {}, days, CAL.session_date, 0.01, 3.0)
    assert not row["v2"]["passed"] and row["v2"]["reason"] == "no R (exit has no stop)"
    assert math.isnan(row["v2"]["avg_r"])
    line = _rescore_table([row], "Strategy")[2]
    assert line.count("n/a") >= 5  # avg R, avg stop, cost %, loser R, winner R


def test_v1_unchanged() -> None:
    tr, days = _trades([17.0, 17.0, -10.0] * 40)
    row = rescore_row("x", tr, {}, days, CAL.session_date, 0.01, 3.0)
    assert row["v1"] == scorecard(tr, days, CAL.session_date, 0.01)
    assert row["v1"]["label"] == "EDGE NOT ESTABLISHED"  # avg +0.8R < +1.5R
    assert row["v2"]["passed"] and row["changed"]  # v2 (+0.2R) passes it: flagged as changed

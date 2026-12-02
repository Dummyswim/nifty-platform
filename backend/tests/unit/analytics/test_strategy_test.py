"""Strategy test: zone signals, exit rules, the stricter verdict, random twins, the report."""

import math
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta

from nifty.analytics.strategy_test import (
    MIN_EVAL_TRADES,
    Signal,
    random_expectancies,
    render_markdown,
    simulate,
    strategy_verdict,
    zone_signals,
)  # fmt: skip
from nifty.contracts import Bar

T0 = datetime(2026, 12, 1, 4, 0, tzinfo=UTC)  # 09:30 IST
STEP = timedelta(minutes=5)
DAY = date(2026, 12, 1)


def bars(
    closes: Sequence[float], spread: float = 5.0, opens: Sequence[float] | None = None
) -> list[Bar]:
    out = []
    for i, c in enumerate(closes):
        o = opens[i] if opens else c
        out.append(Bar(
            instrument_id="x", provider="kite", timeframe="5m", bar_start_utc=T0 + i * STEP,
            bar_end_utc=T0 + (i + 1) * STEP, open=o, high=max(o, c) + spread, low=min(o, c) - spread,
            close=c, volume=0, received_at_utc=T0,
        ))  # fmt: skip
    return out


def plots(b: list[Bar], loc: list[float]) -> dict[datetime, dict[str, float | None]]:
    return {
        x.bar_start_utc: {"loc_idx": lc, "tap_demand_bot": 100.0 if lc == 0 else math.nan,
                          "tap_supply_top": 200.0 if lc == 2 else math.nan}
        for x, lc in zip(b, loc, strict=True)
    }  # fmt: skip


def test_zone_held_matches_the_browser_rule() -> None:
    b = bars([120, 110, 104, 126])
    assert zone_signals(b, plots(b, [1, 1, 0, 1])) == [Signal(3, "long")]  # 126 > 3-bar high 125
    b = bars([110, 104, 98, 130])
    assert zone_signals(b, plots(b, [1, 0, 0, 1])) == []  # broke below 100 first


def test_fixed_stop_and_time_exit() -> None:
    b = bars([100, 100, 90, 95], opens=[100, 100, 100, 95])
    sess = [DAY] * 4
    atr = [10.0] * 4
    t = simulate(b, sess, Signal(0, "long"), "fixed", atr, 3.0, "e", "x")
    assert t is not None and t.exit_reason == "STOP" and t.exit_px == 88.0 and t.net_pts == -15.0
    t = simulate(
        bars([100] * 20), [DAY] * 20, Signal(0, "short"), "fixed", [10.0] * 20, 0.0, "e", "x"
    )
    assert t is not None and t.exit_reason == "TIME" and t.bars_held == 10


def test_swing_stop_too_wide_is_skipped_not_tightened() -> None:
    b = bars([100, 60, 100, 100])  # a 45-point swing low against ATR 10: wider than 1.5 ATR
    assert simulate(b, [DAY] * 4, Signal(2, "long"), "swing", [10.0] * 4, 0.0, "e", "x") is None


def test_trail_locks_in_after_one_r() -> None:
    closes = [100, 100, 108, 118, 130, 116, 116]
    b = bars(closes, spread=1.0)
    rule_t = simulate(b, [DAY] * 7, Signal(1, "long"), "trail", [10.0] * 7, 0.0, "e", "x")
    swing_t = simulate(b, [DAY] * 7, Signal(1, "long"), "swing", [10.0] * 7, 0.0, "e", "x")
    assert rule_t is not None and swing_t is not None
    # trail = 130 - 1.2 ATR = 118; the next bar opens at 116, through the stop: filled at the open
    assert rule_t.exit_reason == "STOP" and rule_t.exit_px == 116.0
    assert swing_t.exit_reason == "EOD"


def test_flat_at_the_session_end() -> None:
    b = bars([100, 100, 100])
    sess = [DAY, DAY, DAY + timedelta(days=1)]
    t = simulate(b, sess, Signal(0, "long"), "fixed", [10.0] * 3, 0.0, "e", "x")
    assert t is not None and t.exit_reason == "EOD" and t.exit_time == b[1].bar_end_utc
    assert simulate(b, sess, Signal(1, "long"), "fixed", [10.0] * 3, 0.0, "e", "x") is None


def test_stricter_verdict() -> None:
    cand = {"verdict": "candidate", "reason": "ok", "conditions": []}
    assert strategy_verdict(cand, MIN_EVAL_TRADES - 1, 0.01)["verdict"] == "inconclusive"
    assert strategy_verdict(cand, MIN_EVAL_TRADES, 0.20)["verdict"] == "edge_not_established"
    assert strategy_verdict(cand, MIN_EVAL_TRADES, 0.01)["verdict"] == "candidate"


def test_random_twins_are_reproducible() -> None:
    b = bars([100 + (i % 7) * 3 for i in range(60)])
    sess = [DAY] * 60
    real = [
        simulate(b, sess, Signal(i, "long"), "fixed", [10.0] * 60, 1.0, "e", "x") for i in (5, 20)
    ]
    trades = [t for t in real if t is not None]

    def twin(s: Signal, _r: object) -> object:
        return simulate(b, sess, s, "fixed", [10.0] * 60, 1.0, "r", "x")

    a = random_expectancies(trades, b, sess, lambda d: DAY, twin, seed=3, sets=20)  # type: ignore[arg-type]
    assert a == random_expectancies(trades, b, sess, lambda d: DAY, twin, seed=3, sets=20)  # type: ignore[arg-type]
    assert len(a) == 20


def test_report_states_the_multiple_testing_caveat() -> None:
    s = {
        "name": "nvs (own exits)", "n_trades": 3, "sessions_with_trades": 2, "win_pct": 50.0,
        "avg_gross_pts": 1.0, "avg_net_pts": -2.0, "random_avg_pts": -3.0,
        "random_share_at_least_as_good": 0.3,
        "evaluation": {"splits": {"eval": {"expectancy_pts": None, "ci_lo": None, "ci_hi": None, "n": 0}}},
        "verdict": {"verdict": "edge_not_established", "reason": "at least one condition failed"},
    }  # fmt: skip
    run = {"symbol": "NIFTY 50", "timeframe": "5m", "cost_pts": 3.0, "sessions": 2,
           "first": "2026-12-01", "last": "2026-12-02", "strategies": [s, s]}  # fmt: skip
    md = render_markdown([run])
    assert "2 strategy/timeframe combinations were tested" in md and "**FAIL**" in md

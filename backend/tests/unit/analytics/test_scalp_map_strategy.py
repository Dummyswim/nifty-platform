"""strategy-test --scalp-map: switch sets from the command line, scalp_map's own trades recosted
at the flat test cost with R from the signal's stop, and the report (no database here)."""

import math
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any, Literal

import pytest

from nifty.analytics.strategy_test import (
    keep_days,
    parse_set,
    render_scalp_map_markdown,
    scalp_map_trades,
)
from nifty.contracts import TradeRecord

T0 = datetime(2026, 12, 1, 4, 0, tzinfo=UTC)


def test_parse_set() -> None:
    assert parse_set("golden veto:golden_mode=veto") == ("golden veto", {"golden_mode": "veto"})
    assert parse_set("use_score=true,min_conf=2,k_mag=1.5") == (
        "use_score=true,min_conf=2,k_mag=1.5", {"use_score": True, "min_conf": 2, "k_mag": 1.5},
    )  # fmt: skip
    assert parse_set("first:setup_first=true,first_until=11:15") == (
        "first", {"setup_first": True, "first_until": "11:15"},
    )  # fmt: skip
    assert parse_set("first_until=11:15") == ("first_until=11:15", {"first_until": "11:15"})
    with pytest.raises(ValueError):
        parse_set("setup_c09")
    with pytest.raises(ValueError):
        parse_set("name:")


def trade(sig: datetime, side: Literal["long", "short"], entry: float, gross: float) -> TradeRecord:
    return TradeRecord(
        trade_id=f"t:{sig.isoformat()}", engine_id="research.scalp_map", instrument_id="x",
        side=side, signal_bar_start=sig, entry_time=sig + timedelta(minutes=3), entry_px=entry,
        exit_time=sig + timedelta(minutes=30), exit_px=entry + gross, exit_reason="SL",
        gross_pts=gross, cost_pts=5.1, net_pts=gross - 5.1, bars_held=9,
    )  # fmt: skip


def test_scalp_map_trades_recost_and_take_r_from_the_signal_stop() -> None:
    s1, s2 = T0, T0 + timedelta(hours=1)
    events = [
        SimpleNamespace(event_type="signal", bar_start_utc=s1, payload={"stop": 990.0}),
        SimpleNamespace(event_type="signal", bar_start_utc=s2,
                        payload={"stop": 1012.0, "setup": "T-09"}),
        SimpleNamespace(event_type="alert", bar_start_utc=s2, payload={"kind": "entry"}),
    ]  # fmt: skip
    a, b = scalp_map_trades([trade(s1, "long", 1000.0, 23.0), trade(s2, "short", 1004.0, -8.0)],
                            events, 3.0)  # fmt: skip
    assert (a.cost_pts, a.net_pts, a.r_multiple) == (3.0, 20.0, 2.0)
    assert a.flags == ["risk_pts=10.00", "setup=reaction"]
    assert (b.net_pts, b.r_multiple) == (-11.0, -11.0 / 8.0)
    assert b.flags == ["risk_pts=8.00", "setup=T-09"]


def row(name: str, mode: str, label: str) -> dict[str, Any]:
    card = {"label": label, "reason": "too few sessions/trades", "win_pct": 40.0,
            "breakeven_win_pct": 45.0, "avg_net_pts": -1.2, "avg_r": -0.1, "profit_factor": 0.9,
            "tuning_net_pts": -30.0, "heldout_net_pts": -5.0, "max_drawdown_pts": 60.0,
            "longest_losing_streak": 4,
            "rules": [{"name": "at least 60 sessions", "passed": False, "detail": "16"}]}  # fmt: skip
    return {"name": f"{name} ({mode})", "set": name, "mode": mode, "params": {"k": 1},
            "sessions": 16 if mode == "futures flow" else 750, "n_trades": 12,
            "random_avg_pts": -2.0, "random_share_at_least_as_good": math.nan,
            "setups": {"reaction": 10, "T-09": 2}, "scorecard": card}  # fmt: skip


def test_report_shows_price_only_and_flow_rows_separately() -> None:
    r = {"symbol": "NIFTY 50", "timeframe": "3m", "cost_pts": 3.0, "sessions": 750,
         "first": "2023-12-04", "last": "2026-12-21", "flow_sessions": 16,
         "rows": [row("defaults", "price only", "FAIL"),
                  row("defaults", "futures flow", "EDGE NOT ESTABLISHED")]}  # fmt: skip
    md = render_scalp_map_markdown(r)
    assert "# Strategy test: research.scalp_map (3m)" in md
    assert "| defaults | price only | 750 | 12 |" in md
    assert "| defaults | futures flow | 16 | 12 |" in md
    assert "**FAIL**" in md and "**EDGE NOT ESTABLISHED**" in md
    assert "only the 16 sessions with stored futures ticks" in md
    assert "reaction 10, T-09 2" in md


def test_keep_days_restricts_bars_sessions_and_trades_to_the_flow_days() -> None:
    d1, d2 = T0, T0 + timedelta(days=1)
    bars = [SimpleNamespace(bar_start_utc=d1), SimpleNamespace(bar_start_utc=d2)]
    sess = [d1.date(), d2.date()]
    trades = [trade(d1, "long", 1000.0, 5.0), trade(d2, "long", 1000.0, 6.0)]
    kb, ks, kt = keep_days(bars, sess, trades, {d2.date()}, lambda t: t.date())
    assert (kb, ks, [t.gross_pts for t in kt]) == ([bars[1]], [d2.date()], [6.0])

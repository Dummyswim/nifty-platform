"""strategy-test --ghost-map: the engine's trades recosted at the flat test cost (R from the stop
distance the engine records) and the report with per-setup rows (no database here)."""

import math
from datetime import UTC, datetime, timedelta
from typing import Any

from nifty.analytics.strategy_test import ghost_map_trades, render_ghost_map_markdown
from nifty.contracts import TradeRecord

T0 = datetime(2026, 12, 1, 4, 0, tzinfo=UTC)


def trade(gross: float, flags: list[str]) -> TradeRecord:
    return TradeRecord(
        trade_id="t", engine_id="research.ghost_map", instrument_id="x", side="long",
        signal_bar_start=T0, entry_time=T0 + timedelta(minutes=3), entry_px=1000.0,
        exit_time=T0 + timedelta(minutes=30), exit_px=1000.0 + gross, exit_reason="SL",
        gross_pts=gross, cost_pts=5.8, net_pts=gross - 5.8, bars_held=9, flags=flags,
    )  # fmt: skip


def test_ghost_map_trades_recost_and_take_r_from_the_recorded_risk() -> None:
    a, b = ghost_map_trades([trade(23.0, ["setup=X-03", "risk_pts=10.00"]),
                             trade(-8.0, ["setup=T-05"])], 3.0)  # fmt: skip
    assert (a.cost_pts, a.net_pts, a.r_multiple) == (3.0, 20.0, 2.0)
    assert a.flags == ["setup=X-03", "risk_pts=10.00"]
    assert (b.net_pts, b.r_multiple) == (-11.0, None)


def card(label: str) -> dict[str, Any]:
    return {"label": label, "reason": "too few", "win_pct": 40.0, "breakeven_win_pct": 45.0,
            "avg_net_pts": -1.2, "avg_r": -0.1, "profit_factor": 0.9, "tuning_net_pts": -30.0,
            "heldout_net_pts": -5.0, "max_drawdown_pts": 60.0, "longest_losing_streak": 4,
            "rules": [{"name": "at least 60 sessions", "passed": False, "detail": "16"}]}  # fmt: skip


def row(name: str, mode: str, label: str, setup: str | None = None) -> dict[str, Any]:
    return {"set": name, "mode": mode, "params": {"one_side": False}, "n_trades": 12,
            "sessions": 16 if mode == "futures flow" else 750, "random_avg_pts": -2.0,
            "random_share_at_least_as_good": math.nan, "setups": {"X-03": 10, "T-05": 2},
            "scorecard": card(label), "setup": setup}  # fmt: skip


def test_report_has_overall_and_per_setup_rows_by_data_kind() -> None:
    r = {"symbol": "NIFTY 50", "timeframe": "3m", "cost_pts": 3.0, "sessions": 750,
         "first": "2023-12-04", "last": "2026-12-21", "flow_sessions": 16,
         "rows": [row("defaults", "price only", "FAIL"),
                  row("defaults", "futures flow", "EDGE NOT ESTABLISHED")],
         "per_setup": [row("each setup", "price only", "FAIL", "X-03")]}  # fmt: skip
    md = render_ghost_map_markdown(r)
    assert "# Strategy test: research.ghost_map (3m)" in md
    assert "| defaults | price only | 750 | 12 |" in md
    assert "| defaults | futures flow | 16 | 12 |" in md
    assert "| X-03 | each setup | price only | 750 | 12 |" in md
    assert "**FAIL**" in md and "**EDGE NOT ESTABLISHED**" in md
    assert "proxy" in md and "X-03 10, T-05 2" in md
    assert "big-win lock" in md and "engine's own cost" in md


def test_each_setup_run_lifts_every_day_rule_that_lets_setups_block_each_other() -> None:
    from nifty.db.strategy_test import EACH_SETUP
    from nifty.engines.ghost_map.params import GhostParams

    p = GhostParams.model_validate(EACH_SETUP)
    assert not p.one_side and p.max_trades == 99
    assert p.big_win_opt >= 1e6 and p.big_win_r >= 1e6

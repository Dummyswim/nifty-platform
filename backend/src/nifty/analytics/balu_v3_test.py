"""Balu v3 (phase 1) against Balu v2.2 on the same bars, same cost, same "+1.5R after cost" bar.

All trades: signal at a bar close, entry at the next bar's open, resting stop and target
(`candle_exit`, conservative: a bar touching both counts as the stop), flat at the session's last
close, one position at a time.
- v3: the engine's own stop (beyond the sweep wick) and target (next liquidity level).
- v2.2 signals (zone held, confirmed zone sweep, buy/sell pressure): stop beyond the signal candle
  +- 2 points (skipped when tighter than 3 points or wider than 1 ATR, never tightened), target
  placed so a win nets exactly +1.5R after the cost.
Each row is also compared with random entries (random bar and side in the same session, same
stop and target distances) and judged by pass rule v2 (`verdict_v2`)."""

import math
from collections.abc import Callable, Sequence
from datetime import date, datetime
from statistics import mean
from typing import Any, Literal

from nifty.analytics.strategy_test import (
    Buffer,
    Signal,
    candle_exit,
    candle_plan,
    random_expectancies,
    verdict_v2,
)
from nifty.contracts import Bar, EngineEvent, TradeRecord

TARGET_R = 1.5
Side = Literal["long", "short"]


def v3_trades(
    bars: Sequence[Bar], sess: list[date], events: Sequence[EngineEvent], cost: float,
    engine_id: str, instrument_id: str,
) -> tuple[list[TradeRecord], dict[str, int]]:  # fmt: skip
    at = {b.bar_start_utc: i for i, b in enumerate(bars)}
    out: list[TradeRecord] = []
    skips: dict[str, int] = {}
    busy = -1
    for e in events:
        if e.event_type != "signal":
            continue
        i = at[e.bar_start_utc]
        if i + 1 >= len(bars) or sess[i + 1] != sess[i]:
            skips["no_next_bar"] = skips.get("no_next_bar", 0) + 1
            continue
        if i <= busy:
            skips["in_trade"] = skips.get("in_trade", 0) + 1
            continue
        side: Side = "long" if e.payload["side"] == "BUY" else "short"
        sgn, entry = (1.0 if side == "long" else -1.0), bars[i + 1].open
        if sgn * (entry - e.payload["stop"]) <= 0 or sgn * (e.payload["target"] - entry) <= 0:
            skips["opened_past_stop_or_target"] = skips.get("opened_past_stop_or_target", 0) + 1
            continue
        t, busy = candle_exit(bars, sess, i, side, e.payload["stop"], e.payload["target"], cost,
                              engine_id, instrument_id, "v3")  # fmt: skip
        out.append(t)
    return out, skips


def fixed_r_trades(
    bars: Sequence[Bar], sess: list[date], sigs: Sequence[Signal], atr: Sequence[float],
    cost: float, engine_id: str, instrument_id: str, tag: str,
) -> tuple[list[TradeRecord], dict[str, int]]:  # fmt: skip
    out: list[TradeRecord] = []
    skips: dict[str, int] = {}
    busy = -1
    for sg in sorted(sigs, key=lambda x: x.i):
        if sg.i <= busy:
            skips["in_trade"] = skips.get("in_trade", 0) + 1
            continue
        plan = candle_plan(bars, sess, sg.i, sg.side, atr, Buffer(2.0))
        if isinstance(plan, str):
            skips[plan] = skips.get(plan, 0) + 1
            continue
        entry, stop = plan
        s = 1.0 if sg.side == "long" else -1.0
        tgt = entry + s * (TARGET_R * abs(entry - stop) + cost)
        t, busy = candle_exit(bars, sess, sg.i, sg.side, stop, tgt, cost, engine_id,
                              instrument_id, tag)  # fmt: skip
        out.append(t)
    return out, skips


def twin(
    bars: Sequence[Bar], sess: list[date], cost: float, sig: Signal, real: TradeRecord
) -> TradeRecord | None:
    """Random entry with the real trade's stop and target distances."""
    e = sig.i + 1
    if e >= len(bars) or sess[e] != sess[sig.i]:
        return None
    fl = dict(f.split("=") for f in real.flags if "=" in f)
    s = 1.0 if sig.side == "long" else -1.0
    entry = bars[e].open
    stop, tgt = entry - s * float(fl["risk_pts"]), entry + s * float(fl["target_pts"])
    return candle_exit(bars, sess, sig.i, sig.side, stop, tgt, cost, "random", real.instrument_id,
                       "random")[0]  # fmt: skip


def row(
    name: str, trades: list[TradeRecord], skips: dict[str, int], bars: Sequence[Bar],
    sess: list[date], session_of: Callable[[datetime], date], cost: float, seed: int,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:  # fmt: skip
    rand = random_expectancies(
        trades, bars, sess, session_of, lambda s, r: twin(bars, sess, cost, s, r), seed
    )
    net = [t.net_pts for t in trades]
    exp = mean(net) if net else math.nan
    share = sum(r >= exp for r in rand) / len(rand) if rand and net else math.nan
    rs = [t.r_multiple for t in trades if t.r_multiple is not None]
    wins, losses = sum(x for x in net if x > 0), -sum(x for x in net if x <= 0)
    return {
        "name": name, "n_trades": len(trades), "skips": skips,
        "sessions_with_trades": len({session_of(t.entry_time) for t in trades}),
        "win_pct": 100 * sum(x > 0 for x in net) / len(net) if net else math.nan,
        "avg_r": mean(rs) if rs else math.nan, "avg_net_pts": exp, "total_net_pts": sum(net),
        "profit_factor": wins / losses if losses > 0 else math.nan,
        "random_avg_pts": mean(rand) if rand else math.nan, "random_share": share,
        "exits": {k: sum(t.exit_reason == k for t in trades) for k in ("TARGET", "STOP", "EOD")},
        "v2": verdict_v2(trades, sess, session_of, share), **(extra or {}),
    }  # fmt: skip


def _n(x: float, f: str = "+.2f") -> str:
    return "n/a" if x != x else format(x, f)


def render(r: dict[str, Any]) -> str:
    L = [
        "# Balu v3 (phase 1) vs Balu v2.2",
        "",
        f"{r['symbol']}, {r['timeframe']} candles, {r['sessions']} trading days "
        f"({r['first']} to {r['last']}), cost {r['cost_pts']:g} points per round trip, "
        "one trade at a time, entry at the next candle's open.",
        "",
        "| setup | trades | days with a trade | win % | avg R per trade | avg points "
        "| total points | profit factor | random entries avg points | share of random as good "
        "| pass rule v2 |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for x in r["rows"]:
        L.append(
            f"| {x['name']} | {x['n_trades']} | {x['sessions_with_trades']} | "
            f"{_n(x['win_pct'], '.0f')} | {_n(x['avg_r'])} | {_n(x['avg_net_pts'])} | "
            f"{_n(x['total_net_pts'], '+.0f')} | {_n(x['profit_factor'])} | "
            f"{_n(x['random_avg_pts'])} | {_n(x['random_share'])} | "
            f"{x['v2']['label']} ({x['v2']['reason']}) |"
        )
    L += ["", "## Why v3 setups were skipped (NO TRADE reasons)", ""]
    for name, n in r["no_trade"]:
        L.append(f"- {n} x {name}")
    L += ["", "## Exits and skips", ""]
    for x in r["rows"]:
        L.append(f"- {x['name']}: exits {x['exits']}, skipped {x['skips'] or 'none'}")
    return "\n".join(L)

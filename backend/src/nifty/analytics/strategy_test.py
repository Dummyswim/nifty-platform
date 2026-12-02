"""Strategy test (spec/07 statistics applied to engine signals). Index points; no option premium.

For each strategy: its trades over the stored sessions, net of an explicit round-trip cost, judged
by the research statistics (`evaluate` / `verdict`: chronological dev/val/eval split, session-
clustered bootstrap, leave-one-session-out, >= 60 sessions), compared with RANDOM entries that use
the same exit rule on the same sessions, plus a month-by-month table. Descriptive only: a pass is
a candidate, never proof.

Strategies (signal at a bar close, entry at the NEXT bar's open, flat by the session's last bar):
- `nvs`: NVS Scalper's own entries and exits (its broker, tv mode).
- NVS entries / Balu "zone held" entries with one of the exit rules below.
Exit rules (ideas from hybrid.pine):
- `fixed`: 12-point stop, time exit after 10 bars (the Research defaults);
- `swing`: stop beyond the last 5 bars' extreme + 0.1 ATR (at least 0.5 ATR); the trade is SKIPPED
  when that stop is wider than 1.5 ATR (never tightened to fit); time exit after 12 bars;
- `trail`: `swing`, and once the trade is +1R the stop trails 1.2 ATR behind the best close.
"""

import math
import random
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from statistics import mean
from typing import Any, Literal

from nifty.analytics.research import THRESHOLDS, evaluate, split_sessions, verdict
from nifty.contracts import Bar, TradeRecord
from nifty.execution.barriers import step_bar

Exit = Literal[
    "fixed", "swing", "trail", "hold"
]  # hold: no stop, exit after `hold_bars` (random twin of NVS)
EXITS: tuple[Exit, ...] = ("fixed", "swing", "trail")
FIXED_STOP_PTS, FIXED_HOLD = 12.0, 10
SWING_BARS, STOP_BUF_ATR, MIN_STOP_ATR, MAX_STOP_ATR, SWING_HOLD = 5, 0.10, 0.50, 1.50, 12
TRAIL_AFTER_R, TRAIL_ATR = 1.0, 1.20
ZONE_LOOKBACK, ZONE_ARM_BARS = 3, 6  # as web/src/indicators/zoneWatch.ts
RANDOM_SETS = 300
MIN_EVAL_TRADES = 30  # fewer trades in the untouched evaluation split cannot carry a verdict
MAX_RANDOM_SHARE = 0.05  # at most this share of random strategies may do as well


@dataclass(frozen=True)
class Signal:
    i: int  # index of the signal bar (entry at bars[i + 1].open)
    side: Literal["long", "short"]


def sessions_index(bars: Sequence[Bar], session_of: Callable[[datetime], date]) -> list[date]:
    return [session_of(b.bar_start_utc) for b in bars]


def zone_signals(bars: Sequence[Bar], plots: dict[datetime, dict[str, Any]]) -> list[Signal]:
    """Balu "zone held" (port of zoneWatch.ts): a close inside a demand (supply) zone arms; a later
    close above the 3-bar high (below the 3-bar low) within 6 bars is the signal; a close beyond the
    zone edge disarms."""
    out: list[Signal] = []
    armed: dict[int, tuple[int, float, float] | None] = {1: None, -1: None}
    prev: float | None = None
    for i, b in enumerate(bars):
        raw = plots.get(b.bar_start_utc)
        if raw is None:
            continue
        v = {k: (None if isinstance(x, float) and math.isnan(x) else x) for k, x in raw.items()}
        for side in (1, -1):
            a = armed[side]
            if not a or i <= a[0]:
                continue
            if side * (b.close - a[1]) < 0:
                pass
            elif side * (b.close - a[2]) > 0:
                out.append(Signal(i, "long" if side == 1 else "short"))
            elif i - a[0] < ZONE_ARM_BARS:
                continue
            armed[side] = None
        loc = v.get("loc_idx")
        for side in (1, -1):
            here = 0.0 if side == 1 else 2.0
            edge = v.get("tap_demand_bot" if side == 1 else "tap_supply_top")
            if loc != here or prev == here or armed[side] or edge is None:
                continue
            w = bars[max(0, i - ZONE_LOOKBACK + 1) : i + 1]
            trig = max(x.high for x in w) if side == 1 else min(x.low for x in w)
            armed[side] = (i, float(edge), trig)
        prev = loc
    return out


def _session_end(sess: list[date], i: int) -> int:
    """Index of the last bar of bar i's session."""
    j = i
    while j + 1 < len(sess) and sess[j + 1] == sess[i]:
        j += 1
    return j


def simulate(
    bars: Sequence[Bar],
    sess: list[date],
    sig: Signal,
    rule: Exit,
    atr: Sequence[float],
    cost: float,
    engine_id: str,
    instrument_id: str,
    hold_bars: int = 1,
) -> TradeRecord | None:
    """One trade under an exit rule, or None (no next bar in the session, or the swing stop is too
    wide)."""
    e = sig.i + 1
    end = _session_end(sess, sig.i)
    if e > end:
        return None
    s = 1.0 if sig.side == "long" else -1.0
    entry = bars[e].open
    a = atr[sig.i]
    stop: float | None
    if rule == "hold":
        stop, hold = None, hold_bars
    elif rule == "fixed":
        stop, hold = entry - s * FIXED_STOP_PTS, FIXED_HOLD
    else:
        if not a or math.isnan(a) or a <= 0:
            return None
        w = bars[max(0, sig.i - SWING_BARS + 1) : sig.i + 1]
        ext = min(x.low for x in w) if s > 0 else max(x.high for x in w)
        risk = max(s * (entry - ext) + STOP_BUF_ATR * a, MIN_STOP_ATR * a)
        if risk > MAX_STOP_ATR * a:
            return None
        stop, hold = entry - s * risk, SWING_HOLD
    risk_pts = s * (entry - stop) if stop is not None else math.nan
    best = entry
    mae = mfe = 0.0
    for k in range(e, end + 1):
        out = step_bar(sig.side, entry, stop, None, bars[k], "conservative")
        mae, mfe = max(mae, out.mae), max(mfe, out.mfe)
        reason, px = out.reason, out.px
        n = k - e + 1
        if reason is None and n >= hold:
            reason, px = "TIME", bars[k].close
        elif reason is None and k == end:
            reason, px = "EOD", bars[k].close
        if reason is not None:
            gross = s * (px - entry)
            return TradeRecord(
                trade_id=f"{engine_id}:{rule}:{bars[sig.i].bar_start_utc.isoformat()}",
                engine_id=engine_id,
                instrument_id=instrument_id,
                side=sig.side,
                signal_bar_start=bars[sig.i].bar_start_utc,
                entry_time=bars[e].bar_start_utc,
                entry_px=entry,
                exit_time=bars[k].bar_end_utc,
                exit_px=px,
                exit_reason=reason,
                gross_pts=gross,
                cost_pts=cost,
                net_pts=gross - cost,
                r_multiple=(gross - cost) / risk_pts if risk_pts > 0 else None,
                mae_pts=mae,
                mfe_pts=mfe,
                bars_held=n,
                execution_mode="conservative",
            )
        best = max(best, bars[k].close) if s > 0 else min(best, bars[k].close)
        if rule == "trail" and stop is not None and s * (best - entry) >= TRAIL_AFTER_R * risk_pts:
            t = best - s * TRAIL_ATR * a
            stop = max(stop, t) if s > 0 else min(stop, t)
    return None


def random_expectancies(
    real: Sequence[TradeRecord],
    bars: Sequence[Bar],
    sess: list[date],
    session_of: Callable[[datetime], date],
    trade_of: Callable[[Signal, TradeRecord], TradeRecord | None],
    seed: int,
    sets: int = RANDOM_SETS,
) -> list[float]:
    """Mean net points of `sets` random strategies: per real trade, a random bar of the SAME session
    (not its last) and a random side, traded with the same exit rule."""
    rng = random.Random(seed)
    by_day: dict[date, list[int]] = {}
    for i, d in enumerate(sess):
        by_day.setdefault(d, []).append(i)
    out = []
    for _ in range(sets):
        nets = []
        for r in real:
            idx = by_day.get(session_of(r.entry_time), [])[:-1]
            for _try in range(5):
                if not idx:
                    break
                t = trade_of(Signal(rng.choice(idx), rng.choice(("long", "short"))), r)
                if t is not None:
                    nets.append(t.net_pts)
                    break
        if nets:
            out.append(mean(nets))
    return out


def monthly(
    trades: Sequence[TradeRecord], session_of: Callable[[datetime], date]
) -> list[dict[str, Any]]:
    m: dict[str, list[float]] = {}
    for t in trades:
        m.setdefault(session_of(t.entry_time).strftime("%Y-%m"), []).append(t.net_pts)
    return [
        {
            "month": k,
            "n": len(v),
            "net_pts": sum(v),
            "avg_pts": sum(v) / len(v),
            "win_pct": 100 * sum(x > 0 for x in v) / len(v),
        }
        for k, v in sorted(m.items())
    ]


def judge(
    name: str,
    trades: Sequence[TradeRecord],
    bars: Sequence[Bar],
    sess: list[date],
    session_of: Callable[[datetime], date],
    max_hold: timedelta,
    rand: list[float],
    seed: int,
) -> dict[str, Any]:
    sessions = sorted(set(sess))
    assign = split_sessions(sessions)
    first: dict[str, datetime] = {}
    for b, d in zip(bars, sess, strict=True):
        first.setdefault(assign[d], b.bar_start_utc)
    ev = evaluate(trades, sessions, session_of, first, max_hold, seed)
    net = [t.net_pts for t in trades]
    exp = mean(net) if net else math.nan
    beat = sum(r >= exp for r in rand) / len(rand) if rand and net else math.nan
    v = strategy_verdict(verdict(ev, len(sessions)), ev["splits"]["eval"]["n"], beat)
    return {
        "name": name,
        "n_trades": len(trades),
        "sessions_with_trades": len({session_of(t.entry_time) for t in trades}),
        "win_pct": 100 * sum(x > 0 for x in net) / len(net) if net else math.nan,
        "avg_gross_pts": mean(t.gross_pts for t in trades) if trades else math.nan,
        "avg_net_pts": exp,
        "random_avg_pts": mean(rand) if rand else math.nan,
        "random_share_at_least_as_good": beat,  # small (< 0.05) = unlikely to be luck
        "evaluation": ev,
        "verdict": v,
        "monthly": monthly(trades, session_of),
        "thresholds": THRESHOLDS,
    }


def strategy_verdict(v: dict[str, Any], eval_trades: int, random_share: float) -> dict[str, Any]:
    """The research verdict plus two conditions it lacks: enough evaluation trades, and beating
    random entries. A research `candidate` failing them becomes `inconclusive` (too few trades) or
    `edge_not_established` (no better than random)."""
    few = eval_trades < MIN_EVAL_TRADES
    lucky = math.isnan(random_share) or random_share >= MAX_RANDOM_SHARE
    conds = [
        *v["conditions"],
        {
            "name": f"at least {MIN_EVAL_TRADES} evaluation trades",
            "passed": not few,
            "detail": f"{eval_trades} trades",
        },
        {
            "name": f"beats random entries (share as good < {MAX_RANDOM_SHARE})",
            "passed": not lucky,
            "detail": "n/a" if math.isnan(random_share) else f"{random_share:.2f}",
        },
    ]
    label, why = v["verdict"], v["reason"]
    if label == "candidate" and few:
        label, why = (
            "inconclusive",
            f"too few evaluation trades ({eval_trades} < {MIN_EVAL_TRADES})",
        )
    elif label == "candidate" and lucky:
        label, why = "edge_not_established", "no better than random entries"
    elif label == "edge_not_established":
        why = "; ".join(c["name"] for c in conds if not c["passed"])
    return {"verdict": label, "reason": why, "conditions": conds}


def atr_series(bars: Sequence[Bar], n: int = 14) -> list[float]:
    """Wilder ATR(n) per bar (NaN until n bars); the true range spans sessions, as on TV."""
    out: list[float] = []
    prev_c: float | None = None
    a = math.nan
    trs: list[float] = []
    for b in bars:
        tr = (
            b.high - b.low
            if prev_c is None
            else max(b.high - b.low, abs(b.high - prev_c), abs(b.low - prev_c))
        )
        prev_c = b.close
        if math.isnan(a):
            trs.append(tr)
            if len(trs) == n:
                a = sum(trs) / n
        else:
            a = (a * (n - 1) + tr) / n
        out.append(a)
    return out


_LABEL = {
    "candidate": "CANDIDATE",
    "inconclusive": "NOT ENOUGH DATA",
    "edge_not_established": "FAIL",
}


def _n(x: float | None, nd: int = 2) -> str:
    return "n/a" if x is None or (isinstance(x, float) and math.isnan(x)) else f"{x:+.{nd}f}"


def render_markdown(runs: Sequence[dict[str, Any]]) -> str:
    """Plain-language report of one or more `db.strategy_test.run` results (one per timeframe)."""
    tested = sum(len(r["strategies"]) for r in runs)
    head = runs[0]
    lines = [
        f"# Strategy test: {head['symbol']} ({', '.join(r['timeframe'] for r in runs)})",
        "",
        f"Data: {head['sessions']} sessions with stored 1m bars, {head['first']} to "
        f"{head['last']}. NVS settings changed: {head.get('nvs_params') or 'none'}. "
        f"Index points, one unit, round-trip cost {head['cost_pts']:g} points per "
        "trade (an assumption for option spread + charges, not measured). Entry at the next bar's "
        "open after a closed-bar signal; no position is held overnight.",
        "",
        "How to read it: **Avg net** is the average result per trade after cost. **Random** is "
        f"the average of {RANDOM_SETS} random strategies trading the same days with the same "
        "exits; **Random as good** is the share of them that did at least as well (below 0.05 = "
        "unlikely to be luck). **Eval** is the untouched last quarter of the sessions with its "
        "95 % range. A verdict needs every condition: positive evaluation range, validation "
        "agrees, no single day carries it, >= 60 sessions, >= "
        f"{MIN_EVAL_TRADES} evaluation trades, and beating random entries.",
        "",
        f"**{tested} strategy/timeframe combinations were tested**: with that many, about one can "
        "pass by chance, so a single CANDIDATE is a reason to keep watching, not to trade.",
        "",
    ]
    for r in runs:
        lines += [
            f"## {r['timeframe']}",
            "",
            "| Strategy | Trades | Days | Win % | Avg gross | Avg net | Random | Random as good "
            "| Eval (net, 95 % range) | Verdict |",
            "|---|---|---|---|---|---|---|---|---|---|",
        ]
        for s in r["strategies"]:
            e = s["evaluation"]["splits"]["eval"]
            ci = f"[{_n(e['ci_lo'], 1)}, {_n(e['ci_hi'], 1)}]"
            rng = f"{_n(e['expectancy_pts'])} {ci} ({e['n']} trades)"
            share = s["random_share_at_least_as_good"]
            lines.append(
                f"| {s['name']} | {s['n_trades']} | {s['sessions_with_trades']} | "
                f"{s['win_pct']:.0f} | "
                f"{_n(s['avg_gross_pts'])} | {_n(s['avg_net_pts'])} | {_n(s['random_avg_pts'])} | "
                f"{'n/a' if math.isnan(share) else f'{share:.2f}'} | {rng} | "
                f"**{_LABEL[s['verdict']['verdict']]}**: {s['verdict']['reason']} |"
            )
        lines.append("")
    return "\n".join(lines)

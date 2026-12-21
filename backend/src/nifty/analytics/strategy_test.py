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
Ladder (`ladder_trades`, vendor rules, stated not proven): the first touch of a ladder zone,
approached from outside, whose bar closes back on the zone's near side; stop = a close beyond the
far edge (exit at the next open); target 1.7R or the next ladder level; one trade per zone per
ladder; one position at a time.
"""

import json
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
    min_stop: float | None = None,
    skips: dict[str, int] | None = None,
) -> TradeRecord | None:
    """One trade under an exit rule, or None (no next bar in the session, the swing stop is too
    wide, or tighter than `min_stop`: counted in `skips["min_stop"]`). With `min_stop` the fixed
    stop is WIDENED to max(12, min_stop) (flag `widened_stop`), never the computed ones."""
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
        d = FIXED_STOP_PTS if min_stop is None else max(FIXED_STOP_PTS, min_stop)
        stop, hold = entry - s * d, FIXED_HOLD
    else:
        if not a or math.isnan(a) or a <= 0:
            return None
        w = bars[max(0, sig.i - SWING_BARS + 1) : sig.i + 1]
        ext = min(x.low for x in w) if s > 0 else max(x.high for x in w)
        risk = max(s * (entry - ext) + STOP_BUF_ATR * a, MIN_STOP_ATR * a)
        if risk > MAX_STOP_ATR * a:
            return None
        if min_stop is not None and risk < min_stop:
            if skips is not None:
                skips["min_stop"] = skips.get("min_stop", 0) + 1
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
                flags=[]
                if stop is None
                else [f"risk_pts={risk_pts:.2f}"]
                + (
                    ["widened_stop"] if rule == "fixed" and risk_pts > FIXED_STOP_PTS + 1e-9 else []
                ),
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


def _avg(v: Sequence[float]) -> float:
    return mean(v) if v else math.nan


LADDER_TARGET_R = 1.7


@dataclass(frozen=True)
class Ladder:
    start: datetime  # first chart bar of the zone bar (the ladder exists from its open)
    tf: str
    anchor: float
    zones: dict[str, tuple[float, float]]  # name -> (bottom, top)


def _next_level(lad: Ladder, zone: str) -> float:
    """Next ladder level towards the anchor: Target zone -> near edge of the weak zone, weak zone
    -> the anchor (the open)."""
    z = lad.zones
    return {
        "demand_target": z["demand"][0] if "demand" in z else lad.anchor,
        "demand": lad.anchor,
        "supply_target": z["supply"][1] if "supply" in z else lad.anchor,
        "supply": lad.anchor,
    }[zone]


def _next_zone(lad: Ladder, zone: str) -> float:
    """F29 / X-03 zone to zone: the near edge of the next zone in the trade's direction (demand ->
    the supply zone's bottom, demand target -> the demand zone's bottom, and the mirror)."""
    z = lad.zones
    return {
        "demand_target": z["demand"][0],
        "demand": z["supply"][0],
        "supply_target": z["supply"][1],
        "supply": z["demand"][1],
    }[zone]


def ladder_exit(
    bars: Sequence[Bar], sess: list[date], sig_i: int, side: Literal["long", "short"],
    stop_edge: float, target: float, cost: float, engine_id: str, instrument_id: str, tag: str,
) -> tuple[TradeRecord, int] | None:  # fmt: skip
    """Entry at bars[sig_i + 1].open; target hit intrabar (a gap through it fills at the open);
    stop = a CLOSE beyond `stop_edge`, filled at the next bar's open; flat at the session's last
    close. Returns (trade, index of the exit bar) or None when there is no entry bar or no risk."""
    e, end = sig_i + 1, _session_end(sess, sig_i)
    if e > end:
        return None
    s = 1.0 if side == "long" else -1.0
    entry = bars[e].open
    risk = s * (entry - stop_edge)
    if risk <= 0 or s * (target - entry) <= 0:
        return None
    mae = mfe = 0.0
    k, px, reason = e, entry, ""
    while True:
        b = bars[k]
        fav, adv = (b.high, b.low) if s > 0 else (b.low, b.high)
        if k > e and s * (b.open - target) >= 0:
            px, reason = b.open, "TARGET"
        elif s * (fav - target) >= 0:
            px, reason = target, "TARGET"
        mfe = max(mfe, s * ((px if reason else fav) - entry))
        mae = max(mae, s * (entry - adv)) if not reason else mae
        if reason:
            break
        if s * (b.close - stop_edge) < 0:  # closed beyond the far edge
            if k < end:
                k, px, reason = k + 1, bars[k + 1].open, "STOP"
            else:
                px, reason = b.close, "EOD"
            break
        if k == end:
            px, reason = b.close, "EOD"
            break
        k += 1
    gross = s * (px - entry)
    exit_time = bars[k].bar_start_utc if reason == "STOP" else bars[k].bar_end_utc
    return (
        TradeRecord(
            trade_id=f"{engine_id}:{tag}:{bars[sig_i].bar_start_utc.isoformat()}",
            engine_id=engine_id, instrument_id=instrument_id, side=side,
            signal_bar_start=bars[sig_i].bar_start_utc, entry_time=bars[e].bar_start_utc,
            entry_px=entry, exit_time=exit_time, exit_px=px, exit_reason=reason,
            gross_pts=gross, cost_pts=cost, net_pts=gross - cost,
            r_multiple=(gross - cost) / risk, mae_pts=mae, mfe_pts=mfe,
            bars_held=k - e + 1, execution_mode="conservative",
            flags=[f"risk_pts={risk:.2f}", f"target_pts={s * (target - entry):.2f}"],
        ),
        k,
    )  # fmt: skip


def ladder_trades(
    bars: Sequence[Bar], sess: list[date], ladders: Sequence[Ladder], cost: float,
    engine_id: str, instrument_id: str, *, tfs: tuple[str, ...] = ("1d",),
    zones: tuple[str, ...] = ("supply_target", "supply", "demand", "demand_target"),
    target: Literal["r", "next", "zone"] = "r", first_entry_min: int = 0,
    session_open: Callable[[date], datetime] | None = None, tag: str = "ladder",
    min_stop: float | None = None, skips: dict[str, int] | None = None,
) -> list[TradeRecord]:  # fmt: skip
    """Vendor zone rules. A zone's first interaction (low <= top for demand, high >= bottom for
    supply) uses it up; it is a signal only if the previous close (the bar's open on a session's
    first bar) was outside the zone on the approach side and the bar closes on that side of the far
    edge. Interactions before `first_entry_min` minutes after the open use the zone without a
    trade. Signals while a position is open are skipped."""
    by_start = sorted((x for x in ladders if x.tf in tfs), key=lambda x: x.start)
    active: dict[str, tuple[Ladder, date]] = {}  # tf -> (ladder, session it started in)
    used: set[tuple[str, datetime, str]] = set()
    out: list[TradeRecord] = []
    li, busy_until = 0, -1
    for i, b in enumerate(bars):
        while li < len(by_start) and by_start[li].start <= b.bar_start_utc:
            active[by_start[li].tf] = (by_start[li], sess[i])
            li += 1
        prev = bars[i - 1].close if i and sess[i - 1] == sess[i] else b.open
        early = session_open is not None and b.bar_start_utc < session_open(sess[i]) + timedelta(
            minutes=first_entry_min
        )
        for tf in tfs:
            got = active.get(tf)
            if got is None or (tf != "1w" and got[1] != sess[i]):  # D/4H ladders end with the day
                continue
            lad = got[0]
            for zn in zones:
                key = (tf, lad.start, zn)
                if key in used or zn not in lad.zones:
                    continue
                bot, top = lad.zones[zn]
                long = zn.startswith("demand")
                if not (b.low <= top if long else b.high >= bot):
                    continue
                used.add(key)
                if early or i <= busy_until:
                    continue
                ok = (prev > top and b.close >= bot) if long else (prev < bot and b.close <= top)
                if not ok:
                    continue
                side: Literal["long", "short"] = "long" if long else "short"
                edge = bot if long else top
                if min_stop is not None and i + 1 < len(bars) and sess[i + 1] == sess[i]:
                    if abs(bars[i + 1].open - edge) < min_stop:
                        if skips is not None:
                            skips["min_stop"] = skips.get("min_stop", 0) + 1
                        continue
                if target == "r":
                    e = i + 1
                    if e >= len(bars) or sess[e] != sess[i]:
                        continue
                    entry = bars[e].open
                    tgt = entry + (1 if long else -1) * LADDER_TARGET_R * abs(entry - edge)
                elif target == "zone":
                    tgt = _next_zone(lad, zn)
                else:
                    tgt = _next_level(lad, zn)
                r = ladder_exit(bars, sess, i, side, edge, tgt, cost, engine_id, instrument_id,
                                f"{tag}:{tf}:{zn}")  # fmt: skip
                if r is not None:
                    out.append(r[0])
                    busy_until = r[1]
    return out


def ladder_twin(
    bars: Sequence[Bar], sess: list[date], sig: Signal, real: TradeRecord, cost: float,
    instrument_id: str,
) -> TradeRecord | None:  # fmt: skip
    """Random twin of a ladder trade: random bar and side, the real trade's risk and target
    distances, the same close-based stop."""
    fl = dict(f.split("=") for f in real.flags if "=" in f)
    risk, tgt = float(fl["risk_pts"]), float(fl["target_pts"])
    e = sig.i + 1
    if e >= len(bars) or sess[e] != sess[sig.i]:
        return None
    s = 1.0 if sig.side == "long" else -1.0
    entry = bars[e].open
    r = ladder_exit(bars, sess, sig.i, sig.side, entry - s * risk, entry + s * tgt, cost,
                    "random", instrument_id, "random")  # fmt: skip
    return None if r is None else r[0]


# Ladder pass rules (the user's, 2026-12-05). "No better than random" = at least half of the
# random strategies did as well; "clearly better" = fewer than MAX_RANDOM_SHARE did.
LADDER_RULES = {"min_sessions": 60, "min_trades": 100, "min_avg_r": 1.5, "min_profit_factor": 1.3,
                "max_random_share": MAX_RANDOM_SHARE, "fail_random_share": 0.5}  # fmt: skip


def scorecard(
    trades: Sequence[TradeRecord], sessions: Sequence[date],
    session_of: Callable[[datetime], date], random_share: float, zone_gate: bool | None = None,
) -> dict[str, Any]:  # fmt: skip
    """PASS needs every rule; FAIL = negative after cost or no better than random; anything else
    (or too few sessions/trades) = EDGE NOT ESTABLISHED. Tuning = dev + val sessions (first 75 %),
    held-out = eval (last 25 %). A failed zone-accuracy gate means the result does not count."""
    R = LADDER_RULES
    net = [t.net_pts for t in trades]
    rs = [t.r_multiple for t in trades if t.r_multiple is not None]
    assign = split_sessions(sorted(set(sessions)))
    tune = [t.net_pts for t in trades if assign[session_of(t.entry_time)] != "eval"]
    held = [t.net_pts for t in trades if assign[session_of(t.entry_time)] == "eval"]
    wins, losses = [x for x in net if x > 0], [-x for x in net if x <= 0]
    pf = sum(wins) / sum(losses) if losses and sum(losses) > 0 else math.inf if wins else math.nan
    months = monthly(trades, session_of)
    best = max((m["net_pts"] for m in months), default=0.0)
    total = sum(net)
    eq = dd = streak = longest = 0.0
    peak = 0.0
    for x in net:
        eq += x
        peak = max(peak, eq)
        dd = max(dd, peak - eq)
        streak = streak + 1 if x <= 0 else 0
        longest = max(longest, streak)
    avg_win = mean(wins) if wins else math.nan
    avg_loss = mean(losses) if losses else math.nan
    n_sess = len(set(sessions))
    avg_r = mean(rs) if rs else math.nan
    avg_net = mean(net) if net else math.nan
    rules = [
        ("at least 60 sessions", n_sess >= R["min_sessions"], f"{n_sess}"),
        ("about 100 or more trades", len(trades) >= R["min_trades"], f"{len(trades)}"),
        ("average R after cost >= +1.5R", avg_r >= R["min_avg_r"], f"{avg_r:+.2f}R"),
        ("clearly better than random (share as good < 0.05)",
         random_share < R["max_random_share"], f"{random_share:.2f}"),
        ("profitable in the tuning period", sum(tune) > 0, f"{sum(tune):+.0f} pts"),
        ("profitable in the held-out period", sum(held) > 0, f"{sum(held):+.0f} pts"),
        ("profit factor > 1.3", pf > R["min_profit_factor"], f"{pf:.2f}"),
        ("no single month makes all the profit", total > 0 and total - best > 0,
         f"total {total:+.0f}, best month {best:+.0f}"),
    ]  # fmt: skip
    few = n_sess < R["min_sessions"] or len(trades) < R["min_trades"]
    if all(ok for _, ok, _ in rules):
        label, why = "PASS", "every rule met"
    elif not net or avg_net <= 0:
        label, why = "FAIL", "not profitable after cost" if net else "no trades"
    elif math.isnan(random_share) or random_share >= R["fail_random_share"]:
        label, why = "FAIL", "no better than random entries"
    else:
        label = "EDGE NOT ESTABLISHED"
        why = "too few sessions/trades" if few else "; ".join(n for n, ok, _ in rules if not ok)
    if zone_gate is False:
        why = f"{why} (does not count: zone accuracy gate failed)"
    return {
        "label": label, "reason": why, "counts": zone_gate is not False,
        "rules": [{"name": n, "passed": ok, "detail": d} for n, ok, d in rules],
        "win_pct": 100 * len(wins) / len(net) if net else math.nan,
        "breakeven_win_pct": 100 * avg_loss / (avg_win + avg_loss) if wins and losses else math.nan,
        "avg_win_pts": avg_win, "avg_loss_pts": avg_loss, "profit_factor": pf,
        "max_drawdown_pts": dd, "longest_losing_streak": int(longest), "avg_r": avg_r,
        "avg_net_pts": avg_net, "tuning_net_pts": sum(tune), "heldout_net_pts": sum(held),
        "tuning_avg_pts": _avg(tune), "heldout_avg_pts": _avg(held),
    }  # fmt: skip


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
        "avg_r": mean(rs)
        if (rs := [t.r_multiple for t in trades if t.r_multiple is not None])
        else math.nan,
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
    note = head.get("note")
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
        *([note, ""] if note else []),
        f"**{tested} strategy/timeframe combinations were tested**: with that many, about one can "
        "pass by chance, so a single CANDIDATE is a reason to keep watching, not to trade.",
        "",
    ]
    for r in runs:
        if r.get("zone_accuracy"):
            lines += _render_ladder(r)
            continue
        lines += [
            f"## {r['timeframe']}",
            "",
            "| Strategy | Trades | Days | Win % | Avg gross | Avg net | Avg R | Random "
            "| Random as good | Eval (net, 95 % range) | Verdict |",
            "|---|---|---|---|---|---|---|---|---|---|---|",
        ]
        for s in r["strategies"]:
            e = s["evaluation"]["splits"]["eval"]
            ci = f"[{_n(e['ci_lo'], 1)}, {_n(e['ci_hi'], 1)}]"
            rng = f"{_n(e['expectancy_pts'])} {ci} ({e['n']} trades)"
            share = s["random_share_at_least_as_good"]
            lines.append(
                f"| {s['name']} | {s['n_trades']} | {s['sessions_with_trades']} | "
                f"{s['win_pct']:.0f} | "
                f"{_n(s['avg_gross_pts'])} | {_n(s['avg_net_pts'])} | {_n(s.get('avg_r'))} | "
                f"{_n(s['random_avg_pts'])} | "
                f"{'n/a' if math.isnan(share) else f'{share:.2f}'} | {rng} | "
                f"**{_LABEL[s['verdict']['verdict']]}**: {s['verdict']['reason']} |"
            )
        lines.append("")
    return "\n".join(lines)


def _f(x: float, fmt: str = "+.2f") -> str:
    return "n/a" if x is None or (isinstance(x, float) and math.isnan(x)) else format(x, fmt)


def _render_ladder(r: dict[str, Any]) -> list[str]:
    za = r["zone_accuracy"]
    out = [
        f"## Zone accuracy gate (within +-{za['tolerance_pts']:g} pts on {za['n_gated']} dated "
        f"days): **{'PASSED' if za['passed'] else 'FAILED'}** ({za['n_ok']}/{za['n_gated']} days)",
        "",
        "| Day | Open | ATR(20) | Worst edge error | Within tolerance |",
        "|---|---|---|---|---|",
    ]
    for z in za["rows"]:
        tag = ("yes" if z["ok"] else "**no**") if z["gated"] else "not gated"
        out.append(
            f"| {z['day']} | {z['open']:.2f} | {z['atr']:.1f} | {z['max_err_pts']:.1f} | {tag} |"
        )
    if not za["passed"]:
        out += ["", "By the rule, **the backtest below does not count** while this gate fails."]
    out += [
        "",
        f"## Strategies ({r['timeframe']}, {r['cost_pts']:g} pts cost per trade)",
        "",
        "| Strategy | Trades | Win % | Break-even win % | Avg net | Avg R | Profit factor "
        "| Random avg | Random as good | Tuning net | Held-out net | Max drawdown | Longest losing "
        "streak | Verdict |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for s in r["strategies"]:
        c = s["scorecard"]
        out.append(
            f"| {s['name']} | {s['n_trades']} | {_f(c['win_pct'], '.0f')} | "
            f"{_f(c['breakeven_win_pct'], '.0f')} | {_f(c['avg_net_pts'])} | {_f(c['avg_r'])} | "
            f"{_f(c['profit_factor'], '.2f')} | {_f(s['random_avg_pts'])} | "
            f"{_f(s['random_share_at_least_as_good'], '.2f')} | "
            f"{_f(c['tuning_net_pts'], '+.0f')} | "
            f"{_f(c['heldout_net_pts'], '+.0f')} | {_f(c['max_drawdown_pts'], '.0f')} | "
            f"{c['longest_losing_streak']} | **{c['label']}**: {c['reason']} |"
        )
    out += ["", "Rules per strategy (yes / no, value):", ""]
    for s in r["strategies"]:
        rules = "; ".join(
            f"{x['name']}: {'yes' if x['passed'] else 'no'} ({x['detail']})"
            for x in s["scorecard"]["rules"]
        )
        out.append(f"- **{s['name']}**: {rules}")
    out.append("")
    return out


# ---- ladder zones as a FILTER on other strategies' trades ------------------------------------
AT_ZONE_BARS = 3  # "at zone": the signal bar or one of the 2 before it touched a same-side zone
ZONE_FILTERS = ("at_zone", "not_into_zone")
MIN_KEPT = 30


def zone_ok(
    bars: Sequence[Bar], sess: list[date], i: int, side: Literal["long", "short"],
    lad: Ladder, mode: str,
) -> bool:  # fmt: skip
    """`at_zone`: a long needs a Demand / Demand Target touch (a short a Supply one) on the signal
    bar or the 2 bars before it (same session). `not_into_zone`: a long is dropped when the signal
    close is inside a Supply / Supply Target zone or less than one Supply Zone width below it
    (mirror for shorts); everything else is kept."""
    own = ("demand", "demand_target") if side == "long" else ("supply", "supply_target")
    opp = ("supply", "supply_target") if side == "long" else ("demand", "demand_target")
    z = lad.zones
    if mode == "at_zone":
        for j in range(max(0, i - AT_ZONE_BARS + 1), i + 1):
            if sess[j] != sess[i]:
                continue
            b = bars[j]
            if any(b.low <= z[k][1] and b.high >= z[k][0] for k in own if k in z):
                return True
        return False
    c = bars[i].close
    for k in opp:
        if k not in z:
            continue
        bot, top = z[k]
        w = (z["supply"][1] - z["supply"][0]) if "supply" in z else top - bot
        if (bot - w <= c <= top) if side == "long" else (bot <= c <= top + w):
            return False
    return True


def filter_lift(base: Sequence[float], kept: Sequence[float], seed: int, sets: int = 2000) -> float:
    """Share of random subsets of `base` (same size as `kept`) whose mean is at least the kept
    mean: small (< 0.05) = the filter picks better trades than chance would."""
    if not kept or len(kept) >= len(base):
        return math.nan
    rng = random.Random(seed)
    target = mean(kept)
    hits = sum(mean(rng.sample(list(base), len(kept))) >= target for _ in range(sets))
    return hits / sets


def filter_row(
    name: str, mode: str, base: Sequence[TradeRecord], kept: Sequence[TradeRecord],
    heldout: Callable[[TradeRecord], bool], seed: int,
) -> dict[str, Any]:  # fmt: skip
    """LIFT needs: kept avg > all avg, random-subset share < 0.05, kept beats all in the held-out
    (last 25 %) sessions too, and >= MIN_KEPT kept trades."""
    bn, kn = [t.net_pts for t in base], [t.net_pts for t in kept]
    bh = [t.net_pts for t in base if heldout(t)]
    kh = [t.net_pts for t in kept if heldout(t)]
    share = filter_lift(bn, kn, seed)
    lift = _avg(kn) - _avg(bn)
    if len(kn) < MIN_KEPT:
        label = "NOT ENOUGH DATA"
    elif lift > 0 and share < MAX_RANDOM_SHARE and _avg(kh) > _avg(bh):
        label = "LIFT"
    else:
        label = "NO LIFT"
    return {
        "name": name, "filter": mode, "n_all": len(bn), "n_kept": len(kn),
        "avg_all": _avg(bn), "avg_kept": _avg(kn), "lift_pts": lift, "subset_share": share,
        "heldout_all": _avg(bh), "heldout_kept": _avg(kh),
        "win_kept": 100 * sum(x > 0 for x in kn) / len(kn) if kn else math.nan, "label": label,
    }  # fmt: skip


def render_filter_markdown(runs: Sequence[dict[str, Any]]) -> str:
    n = sum(len(r["rows"]) for r in runs)
    head = runs[0]
    lines = [
        f"# Ladder zones as a filter on NVS / Balu trades: {head['symbol']}",
        "",
        f"Data: {head['sessions']} sessions, {head['first']} to {head['last']}; only sessions "
        "with a daily ladder count (the first ~20 warm up the ATR). Index points, "
        f"{head['cost_pts']:g} pts cost per trade. Trades are the strategy test's own (same "
        "entries and exits); the filter only removes some.",
        "",
        "- **at zone**: keep a long only if the signal bar or one of the 2 before it touched a "
        "Demand / Demand Target zone (shorts: Supply / Supply Target).",
        "- **not into zone**: drop a long whose signal close is inside a Supply / Supply Target "
        "zone or less than one Supply Zone width below it (shorts mirrored).",
        "- **Random subset**: share of 2,000 random subsets of the same size whose average is at "
        "least as good (below 0.05 = the filter beats chance). **LIFT** also needs the held-out "
        f"last quarter of sessions to improve and >= {MIN_KEPT} kept trades.",
        "",
        f"**{n} filter tests were run**: about {max(1, round(n * MAX_RANDOM_SHARE))} can show a "
        "LIFT by chance alone.",
        "",
    ]
    for r in runs:
        lines += [
            f"## {r['timeframe']}",
            "",
            "| Strategy | Filter | Trades all / kept | Avg net all | Avg net kept | Lift | Random "
            "subset | Held-out all / kept | Win % kept | Result |",
            "|---|---|---|---|---|---|---|---|---|---|",
        ]
        for x in r["rows"]:
            lines.append(
                f"| {x['name']} | {x['filter'].replace('_', ' ')} | {x['n_all']} / {x['n_kept']} "
                f"| {_n(x['avg_all'])} | {_n(x['avg_kept'])} | {_n(x['lift_pts'])} | "
                f"{'n/a' if math.isnan(x['subset_share']) else f'{x["subset_share"]:.2f}'} | "
                f"{_n(x['heldout_all'])} / {_n(x['heldout_kept'])} | "
                f"{_f(x['win_kept'], '.0f')} | **{x['label']}** |"
            )
        lines.append("")
    return "\n".join(lines)


# ---- C16b: scalper execution (candle stop) on the ladder's first touches -----------------------
SCALP_TARGET_CAP_PTS = 80.0  # R2: "zone to zone", about 80 points
SCALP_MIN_R_PTS = 3.0  # below this the 3-pt cost dominates
SCALP_MAX_R_ATR = 1.0  # risk wider than 1 x ATR(14) of the chart TF is skipped, never tightened


@dataclass(frozen=True)
class Buffer:
    pts: float = 2.0
    atr: float | None = None  # when set, the buffer is atr x ATR(14) of the chart TF

    def of(self, a: float) -> float:
        return self.pts if self.atr is None else self.atr * a

    @property
    def label(self) -> str:
        return f"{self.pts:g} pts" if self.atr is None else f"{self.atr:g} ATR"


def r2_target(lad: Ladder, side: Literal["long", "short"], entry: float) -> float:
    """min(entry + 80, next ladder edge above the entry) for longs: Demand Target -> Demand bottom
    -> the open -> Supply bottom -> Supply Target bottom; mirrored for shorts."""
    z = lad.zones
    if side == "long":
        edges = [z[k][0] for k in ("demand", "supply", "supply_target") if k in z] + [lad.anchor]
        nxt = min((x for x in edges if x > entry), default=math.inf)
        return min(entry + SCALP_TARGET_CAP_PTS, nxt)
    edges = [z[k][1] for k in ("supply", "demand", "demand_target") if k in z] + [lad.anchor]
    nxt = max((x for x in edges if x < entry), default=-math.inf)
    return max(entry - SCALP_TARGET_CAP_PTS, nxt)


def candle_exit(
    bars: Sequence[Bar], sess: list[date], sig_i: int, side: Literal["long", "short"],
    stop: float, target: float, cost: float, engine_id: str, instrument_id: str, tag: str,
) -> tuple[TradeRecord, int]:  # fmt: skip
    """Entry at bars[sig_i + 1].open; resting stop and target from the entry bar on
    (`step_bar`, conservative: a bar hitting both = stop; a gap through the stop fills at the
    open and its overshoot is flagged); flat at the session's last close."""
    e, end = sig_i + 1, _session_end(sess, sig_i)
    s = 1.0 if side == "long" else -1.0
    entry = bars[e].open
    risk = s * (entry - stop)
    mae = mfe = 0.0
    flags = [f"risk_pts={risk:.2f}", f"target_pts={s * (target - entry):.2f}"]
    k = e
    while True:
        o = step_bar(side, entry, stop, target, bars[k], "conservative")
        mae, mfe = max(mae, o.mae), max(mfe, o.mfe)
        reason, px = o.reason, o.px
        if reason == "STOP" and "gap_through_stop" in o.flags:
            flags.append(f"overshoot_pts={s * (stop - px):.2f}")
        if reason is None and k == end:
            reason, px = "EOD", bars[k].close
        if reason is not None:
            break
        k += 1
    gross = s * (px - entry)
    return (
        TradeRecord(
            trade_id=f"{engine_id}:{tag}:{bars[sig_i].bar_start_utc.isoformat()}",
            engine_id=engine_id, instrument_id=instrument_id, side=side,
            signal_bar_start=bars[sig_i].bar_start_utc, entry_time=bars[e].bar_start_utc,
            entry_px=entry, exit_time=bars[k].bar_end_utc, exit_px=px, exit_reason=reason,
            gross_pts=gross, cost_pts=cost, net_pts=gross - cost, r_multiple=(gross - cost) / risk,
            mae_pts=mae, mfe_pts=mfe, bars_held=k - e + 1, execution_mode="conservative",
            flags=flags,
        ),
        k,
    )  # fmt: skip


def candle_plan(
    bars: Sequence[Bar], sess: list[date], i: int, side: Literal["long", "short"],
    atr: Sequence[float], buf: Buffer, min_stop: float | None = None,
) -> tuple[float, float] | str:  # fmt: skip
    """(entry, stop) for a signal on bar i, or the skip reason."""
    e = i + 1
    if e >= len(bars) or sess[e] != sess[i]:
        return "no_next_bar"
    a = atr[i]
    if a != a or a <= 0:
        return "no_atr"
    entry = bars[e].open
    stop = bars[i].low - buf.of(a) if side == "long" else bars[i].high + buf.of(a)
    risk = entry - stop if side == "long" else stop - entry
    if risk < SCALP_MIN_R_PTS:
        return "r_below_3pts"
    if min_stop is not None and risk < min_stop:
        return "min_stop"
    if risk > SCALP_MAX_R_ATR * a:
        return "r_above_1atr"
    return entry, stop


def ladder_scalp_trades(
    bars: Sequence[Bar], sess: list[date], ladders: Sequence[Ladder], atr: Sequence[float],
    cost: float, engine_id: str, instrument_id: str, *,
    trigger: Literal["touch", "reject"] = "touch", target: Literal["r1", "r2"] = "r1",
    zones: tuple[str, ...] = ("supply", "demand"), buf: Buffer = Buffer(), tag: str = "scalp",
    min_stop: float | None = None,
) -> tuple[list[TradeRecord], dict[str, int]]:  # fmt: skip
    """C16b: daily ladder, first touch of each zone per day (T1 touch: low <= Demand top / high >=
    Supply bottom; T2 reject: touch and the bar closes back on the zone's near side, beyond its far
    edge, and in the trade's direction), candle stop beyond the trigger bar +- buffer, target 1.7R
    (r1) or `r2_target`. One position at a time; returns (trades, skip counts)."""
    by_day: dict[date, Ladder] = {}
    starts = {x.start: x for x in ladders if x.tf == "1d"}
    for i, b in enumerate(bars):
        if b.bar_start_utc in starts:
            by_day[sess[i]] = starts[b.bar_start_utc]
    used: set[tuple[date, str]] = set()
    skips: dict[str, int] = {}
    out: list[TradeRecord] = []
    busy_until = -1
    for i, b in enumerate(bars):
        lad = by_day.get(sess[i])
        if lad is None or lad.start > b.bar_start_utc:
            continue
        for zn in zones:
            if (sess[i], zn) in used or zn not in lad.zones:
                continue
            bot, top = lad.zones[zn]
            long = zn.startswith("demand")
            if not (b.low <= top if long else b.high >= bot):
                continue
            used.add((sess[i], zn))
            if i <= busy_until:
                skips["in_trade"] = skips.get("in_trade", 0) + 1
                continue
            if trigger == "reject" and not (
                (b.close >= bot and b.close > b.open)
                if long
                else (b.close <= top and b.close < b.open)
            ):
                skips["not_rejected"] = skips.get("not_rejected", 0) + 1
                continue
            side: Literal["long", "short"] = "long" if long else "short"
            plan = candle_plan(bars, sess, i, side, atr, buf, min_stop)
            if isinstance(plan, str):
                skips[plan] = skips.get(plan, 0) + 1
                continue
            entry, stop = plan
            r = entry - stop if long else stop - entry
            tgt = (
                entry + (1 if long else -1) * LADDER_TARGET_R * r
                if target == "r1"
                else r2_target(lad, side, entry)
            )
            if (tgt - entry) * (1 if long else -1) <= 0:
                skips["no_room"] = skips.get("no_room", 0) + 1
                continue
            t, k = candle_exit(bars, sess, i, side, stop, tgt, cost, engine_id, instrument_id,
                               f"{tag}:{zn}")  # fmt: skip
            out.append(t)
            busy_until = k
    return out, skips


def candle_twin(
    bars: Sequence[Bar], sess: list[date], sig: Signal, real: TradeRecord, atr: Sequence[float],
    buf: Buffer, target: str, cost: float, instrument_id: str, min_stop: float | None = None,
) -> TradeRecord | None:  # fmt: skip
    """Random twin: random bar and side, the same candle stop and skip rules, target 1.7R (r1) or
    the real trade's target distance (r2)."""
    plan = candle_plan(bars, sess, sig.i, sig.side, atr, buf, min_stop)
    if isinstance(plan, str):
        return None
    entry, stop = plan
    s = 1.0 if sig.side == "long" else -1.0
    if target == "r1":
        tgt = entry + s * LADDER_TARGET_R * abs(entry - stop)
    else:
        fl = dict(f.split("=") for f in real.flags if "=" in f)
        tgt = entry + s * float(fl["target_pts"])
    return candle_exit(bars, sess, sig.i, sig.side, stop, tgt, cost, "random", instrument_id,
                       "random")[0]  # fmt: skip


def scalp_stats(trades: Sequence[TradeRecord]) -> dict[str, Any]:
    win = [t.r_multiple for t in trades if t.net_pts > 0 and t.r_multiple is not None]
    loss = [t.r_multiple for t in trades if t.net_pts <= 0 and t.r_multiple is not None]
    over = [float(f.split("=")[1]) for t in trades for f in t.flags if f.startswith("overshoot")]
    return {
        "avg_winner_r": _avg(win), "avg_loser_r": _avg(loss), "gap_stops": len(over),
        "avg_overshoot_pts": _avg(over),
        "exits": {r: sum(t.exit_reason == r for t in trades) for r in ("TARGET", "STOP", "EOD")},
    }  # fmt: skip


def render_scalp_markdown(runs: Sequence[dict[str, Any]]) -> str:
    rows = [x for r in runs for x in r["rows"]]
    main = [x for x in rows if not x["sensitivity"]]
    head = runs[0]
    passes = [x for x in rows if x["scorecard"]["label"] == "PASS"]
    lines = [
        "# C16b: ladder first touches with a scalper candle stop",
        "",
        f"Data: {head['sessions']} sessions, {head['first']} to {head['last']}; "
        f"{head['cost_pts']:g} pts cost per trade. Daily ladder, first touch of each zone per day, "
        "entry at the next bar's open, stop = trigger bar's low - buffer (long) / high + buffer "
        "(short), resting stop and target from the entry bar (a bar hitting both = stop; a gap "
        f"through the stop fills at the open), flat at the close. Skipped: R < "
        f"{SCALP_MIN_R_PTS:g} pts or R > {SCALP_MAX_R_ATR:g} x ATR(14) of the chart timeframe. "
        "R2 target = min(entry + 80 pts, next ladder edge).",
        "",
        "Pass rules (all): >= 60 sessions, >= ~100 trades, avg R >= +1.5R after cost, better than "
        "random entries (share < 0.05), profitable in tuning AND held-out, profit factor > 1.3, "
        "no single month makes all the profit. Note: with a 1.7R target no trade can earn more "
        "than ~+1.7R, so a +1.5R AVERAGE needs ~95 % winners.",
        "",
        f"**{len(main)} main rows + {len(rows) - len(main)} buffer-sensitivity rows**: chance "
        f"alone would pass about {len(rows) * MAX_RANDOM_SHARE:.1f} of them. A pass counts only "
        "if its neighbours (same version on the other timeframe, or with the other buffers) are "
        "positive too.",
        "",
    ]
    if not passes:
        verdict = "no version passes. **GTI (ladder) goes back to display-only.**"
    elif any(x["confirmed"] for x in passes):
        verdict = "a confirmed pass exists (see the table): GTI stays under test."
    else:
        verdict = "only unconfirmed (marginal) passes. **GTI (ladder) goes back to display-only.**"
    lines += [f"**Verdict:** {verdict}", ""]
    for r in runs:
        lines += [
            f"## {r['timeframe']}",
            "",
            "| Version | Trades | Skipped | Win % | BE win % | Avg net | Avg R | Avg loser R | "
            "Avg winner R | PF | Max DD | Losing streak | Gap stops (avg overshoot) | Beat random "
            "(p) | Tuning / held-out avg net | Verdict |",
            "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|",
        ]
        for x in r["rows"]:
            c, st = x["scorecard"], x["stats"]
            p = x["random_share"]
            beat = "n/a" if p != p else f"{'yes' if p < MAX_RANDOM_SHARE else 'no'} ({p:.2f})"
            sk = ", ".join(f"{k} {v}" for k, v in sorted(x["skips"].items())) or "0"
            ov = f"{st['gap_stops']} ({_f(st['avg_overshoot_pts'], '.1f')})"
            name = x["name"] + (" *(sensitivity)*" if x["sensitivity"] else "")
            conf = "" if c["label"] != "PASS" else (" (confirmed)" if x["confirmed"] else
                                                    " (unconfirmed)")  # fmt: skip
            lines.append(
                f"| {name} | {x['n_trades']} | {sk} | {_f(c['win_pct'], '.0f')} | "
                f"{_f(c['breakeven_win_pct'], '.0f')} | {_f(c['avg_net_pts'])} | "
                f"{_f(c['avg_r'])} | {_f(st['avg_loser_r'])} | {_f(st['avg_winner_r'])} | "
                f"{_f(c['profit_factor'], '.2f')} | {_f(c['max_drawdown_pts'], '.0f')} | "
                f"{c['longest_losing_streak']} | {ov} | {beat} | "
                f"{_f(c['tuning_avg_pts'])} / {_f(c['heldout_avg_pts'])} | "
                f"**{c['label']}**{conf}: {c['reason']} |"
            )
        lines.append("")
    return "\n".join(lines)


# ---- C18: pass rule v2 + minimum stop --------------------------------------------------------
# v1 (`scorecard`, avg R >= +1.5R) is superseded but still reported: with a ~1.7R target it needs
# ~95 % winners (C16b). v2 judges expectancy in R instead; the min stop keeps cost <= ~0.2R.
V2_RULES = {"min_avg_r": 0.20, "min_profit_factor": 1.3, "max_random_share": MAX_RANDOM_SHARE,
            "min_sessions": 60, "min_trades": 100, "min_eval_trades": MIN_EVAL_TRADES}  # fmt: skip
MIN_STOP_PTS = 15.0  # 3-pt cost / 0.2R


def risk_pts(t: TradeRecord) -> float | None:
    for f in t.flags:
        if f.startswith("risk_pts="):
            return float(f.split("=")[1])
    return None


def verdict_v2(
    trades: Sequence[TradeRecord], sessions: Sequence[date],
    session_of: Callable[[datetime], date], random_share: float,
) -> dict[str, Any]:  # fmt: skip
    """All must hold: avg R >= +0.20 net of cost (every trade needs a stop, else `fail (no R)`),
    profit factor > 1.3, random share < 0.05, net > 0 in dev AND in held-out (eval), >= 60
    sessions, >= 100 trades and >= 30 held-out trades. `passed` is later labelled `candidate`
    or `candidate + neighbours OK` (never proof)."""
    R = V2_RULES
    net = [t.net_pts for t in trades]
    no_r = not trades or any(t.r_multiple is None or risk_pts(t) is None for t in trades)
    rs = [t.r_multiple for t in trades if t.r_multiple is not None]
    avg_r = math.nan if no_r else mean(rs)
    wins, losses = sum(x for x in net if x > 0), -sum(x for x in net if x <= 0)
    pf = wins / losses if losses > 0 else (math.inf if wins > 0 else math.nan)
    assign = split_sessions(sorted(set(sessions)))
    dev = [t.net_pts for t in trades if assign[session_of(t.entry_time)] == "dev"]
    held = [t.net_pts for t in trades if assign[session_of(t.entry_time)] == "eval"]
    n_sess = len(set(sessions))
    rules = [
        ("avg R >= +0.20 after cost", not no_r and avg_r >= R["min_avg_r"],
         "n/a (no stop)" if no_r else f"{avg_r:+.2f}R"),
        ("profit factor > 1.3", pf > R["min_profit_factor"], f"{pf:.2f}"),
        ("better than random (p < 0.05)", random_share < R["max_random_share"],
         "n/a" if random_share != random_share else f"{random_share:.2f}"),
        ("net > 0 in dev", sum(dev) > 0, f"{sum(dev):+.0f} pts"),
        ("net > 0 in held-out", sum(held) > 0, f"{sum(held):+.0f} pts"),
        (">= 60 sessions, >= 100 trades, >= 30 held-out trades",
         n_sess >= R["min_sessions"] and len(trades) >= R["min_trades"]
         and len(held) >= R["min_eval_trades"], f"{n_sess} / {len(trades)} / {len(held)}"),
    ]  # fmt: skip
    passed = all(ok for _, ok, _ in rules)
    if passed:
        reason = "every rule met"
    elif no_r:
        reason = "no R (exit has no stop)"
    else:
        reason = "; ".join(n for n, ok, _ in rules if not ok)
    return {
        "passed": passed, "label": "pass" if passed else "fail", "reason": reason,
        "rules": [{"name": n, "passed": ok, "detail": d} for n, ok, d in rules],
        "avg_r": avg_r, "profit_factor": pf, "dev_net_pts": sum(dev),
        "heldout_net_pts": sum(held), "heldout_trades": len(held),
    }  # fmt: skip


def rescore_row(
    name: str, trades: Sequence[TradeRecord], skips: dict[str, int], sessions: Sequence[date],
    session_of: Callable[[datetime], date], random_share: float, cost: float, **extra: Any,
) -> dict[str, Any]:  # fmt: skip
    """One report row: v1 (+1.5R `scorecard`) and v2 side by side, plus the cost share of R."""
    v1 = scorecard(trades, sessions, session_of, random_share)
    v2 = verdict_v2(trades, sessions, session_of, random_share)
    stops = [r for t in trades if (r := risk_pts(t)) is not None]
    avg_stop = _avg(stops)
    st = scalp_stats(trades)
    return {
        "name": name, "n_trades": len(trades), "skips": dict(skips), "v1": v1, "v2": v2,
        "random_share": random_share, "avg_stop_pts": avg_stop,
        "cost_pct_r": 100 * cost / avg_stop if stops else math.nan,
        "widened": sum("widened_stop" in t.flags for t in trades),
        "avg_winner_r": st["avg_winner_r"], "avg_loser_r": st["avg_loser_r"],
        "changed": (v1["label"] == "PASS") != v2["passed"], **extra,
    }  # fmt: skip


def label_candidates(
    rows: Sequence[dict[str, Any]], neighbours: Callable[[dict[str, Any], dict[str, Any]], bool]
) -> None:  # noqa: E501
    """v2 passes become `candidate`, or `candidate + neighbours OK` when every neighbour row
    (`neighbours(row, other)`) is net-positive (and at least one exists)."""
    for x in rows:
        if not x["v2"]["passed"]:
            continue
        nb = [y for y in rows if y is not x and neighbours(x, y)]
        ok = bool(nb) and all((y["v1"]["avg_net_pts"] or 0) > 0 for y in nb)
        x["v2"]["label"] = "candidate + neighbours OK" if ok else "candidate"


def _rescore_table(rows: Sequence[dict[str, Any]], first_col: str) -> list[str]:
    out = [
        f"| {first_col} | Trades | Skipped (min-stop) | Win % | BE win % | Avg net | Avg R | "
        "Avg stop | Cost % of R | Avg loser R | Avg winner R | PF | Max DD | Losing streak | "
        "Beat random (p) | Dev / held-out net | v1 (+1.5R) | v2 | Changed |",
        "|" + "---|" * 19,
    ]
    for x in rows:
        v1, v2 = x["v1"], x["v2"]
        p = x["random_share"]
        beat = "n/a" if p != p else f"{'yes' if p < MAX_RANDOM_SHARE else 'no'} ({p:.2f})"
        no_r = v2["avg_r"] != v2["avg_r"]

        def rcol(v: float, no_r: bool = no_r) -> str:
            return "n/a" if no_r else _f(v)

        stop = _f(x["avg_stop_pts"], ".1f") + (f" ({x['widened']} widened)" if x["widened"] else "")
        out.append(
            f"| {x['name']} | {x['n_trades']} | {x['skips'].get('min_stop', 0)} | "
            f"{_f(v1['win_pct'], '.0f')} | {_f(v1['breakeven_win_pct'], '.0f')} | "
            f"{_f(v1['avg_net_pts'])} | {rcol(v2['avg_r'])} | {'n/a' if no_r else stop} | "
            f"{'n/a' if no_r else _f(x['cost_pct_r'], '.0f') + ' %'} | "
            f"{rcol(x['avg_loser_r'])} | {rcol(x['avg_winner_r'])} | "
            f"{_f(v1['profit_factor'], '.2f')} | {_f(v1['max_drawdown_pts'], '.0f')} | "
            f"{v1['longest_losing_streak']} | {beat} | "
            f"{_f(v2['dev_net_pts'], '+.0f')} / {_f(v2['heldout_net_pts'], '+.0f')} | "
            f"{v1['label']} | **{v2['label']}**: {v2['reason']} | "
            f"{'**yes**' if x['changed'] else ''} |"
        )
    return out


def render_rescore_markdown(r: dict[str, Any]) -> str:
    rows = [x for t in r["tables"] for x in t["rows"]]
    passes = [x for x in rows if x["v2"]["passed"]]
    k = len(rows)
    lines = [
        f"# Strategy re-score (C18): {r['symbol']}",
        "",
        f"**Summary:** {k} versions tested; about {0.05 * k:.1f} could pass v2 by luck at the "
        "5 % level. v2 passes: "
        + (", ".join(f"{x['name']} ({x['v2']['label']})" for x in passes) if passes else "**none**")
        + ".",
        "",
        f"Data: {r['sessions']} sessions, {r['first']} to {r['last']}; {r['cost_pts']:g} pts "
        "round-trip cost per trade; entries at the next bar's open, flat by the session's last "
        "bar; the random twin uses the same exits and min-stop.",
        "",
        "**v2 pass rule (all):** avg R >= +0.20 after cost (R = initial stop from the fill); "
        "profit factor > 1.3; better than random entries (p < 0.05); net > 0 in dev and in "
        "held-out; >= 60 sessions, >= 100 trades, >= 30 held-out trades. A pass is only a "
        "*candidate*; *candidate + neighbours OK* when the same strategy on the adjacent "
        "timeframe(s) and min-stop setting(s) is net-positive too. Exits without a stop have no R "
        "and cannot pass. **v1** = the old rule (avg >= +1.5R etc.), superseded, shown for "
        "comparison; **Changed** = pass status differs.",
        "",
        *([r["note"], ""] if r.get("note") else []),
        "**Minimum stop:** a computed stop (swing, trail, NVS's own, ladder) tighter than the "
        "min-stop is skipped and counted; the fixed 12-pt stop is widened to max(12, min-stop) and "
        "marked *widened*. Cost % of R = cost / average stop.",
        "",
    ]
    for t in r["tables"]:
        lines += [f"## {t['title']}", "", *_rescore_table(t["rows"], t["first_col"]), ""]
    return "\n".join(lines)


# ---- C19: classic Nifty setups (signals only; exits = EXITS, judged by verdict_v2) ---------------
OR_MINUTES = 15
PULLBACK_TREND_BARS = 6
PULLBACK_MAX_PER_SIDE = 2


def session_vwap(
    bars: Sequence[Bar], sess: list[date], fut_1m: dict[datetime, float] | None = None
) -> list[float]:
    """Session VWAP of hlc3 as NVS computes it: each bar weighted by the NIFTY futures volume of
    its 1m minutes (`fut_1m`; a bar with a missing minute is left out), TWAP for a session where
    no bar has futures volume (the index itself has no volume). Includes the current bar."""
    out: list[float] = []
    pv = v = tp = 0.0
    n = 0
    for i, b in enumerate(bars):
        if i == 0 or sess[i] != sess[i - 1]:
            pv = v = tp = 0.0
            n = 0
        h3 = (b.high + b.low + b.close) / 3
        n += 1
        tp += h3
        if fut_1m:
            mins = int((b.bar_end_utc - b.bar_start_utc).total_seconds() // 60)
            vols = [fut_1m.get(b.bar_start_utc + timedelta(minutes=k)) for k in range(mins)]
            if all(x is not None for x in vols):
                w = sum(x for x in vols if x is not None)
                if w > 0:
                    pv, v = pv + h3 * w, v + w
        out.append(pv / v if v > 0 else tp / n)
    return out


def weighted_sessions(bars: Sequence[Bar], sess: list[date], fut_1m: dict[datetime, float]) -> int:
    """Sessions in which at least one bar has futures volume (VWAP truly volume-weighted)."""
    return len({sess[i] for i, b in enumerate(bars) if b.bar_start_utc in fut_1m})


def orb_vwap_signals(
    bars: Sequence[Bar], sess: list[date], session_open: Callable[[date], datetime],
    or_minutes: int = OR_MINUTES, fut_1m: dict[datetime, float] | None = None,
) -> list[Signal]:  # fmt: skip
    """Opening range = bars starting in the first `or_minutes`. After it, the first close above the
    range high with the close above session VWAP is a long; the mirror a short; one each per day."""
    vw = session_vwap(bars, sess, fut_1m)
    out: list[Signal] = []
    hi = lo = math.nan
    done: set[str] = set()
    for i, b in enumerate(bars):
        if i == 0 or sess[i] != sess[i - 1]:
            hi, lo, done = -math.inf, math.inf, set()
        end = session_open(sess[i]) + timedelta(minutes=or_minutes)
        if b.bar_start_utc < end:
            hi, lo = max(hi, b.high), min(lo, b.low)
            continue
        if not math.isfinite(hi):
            continue
        if "long" not in done and b.close > hi and b.close > vw[i]:
            out.append(Signal(i, "long"))
            done.add("long")
        if "short" not in done and b.close < lo and b.close < vw[i]:
            out.append(Signal(i, "short"))
            done.add("short")
    return out


def prev_day_signals(
    bars: Sequence[Bar], sess: list[date], mode: Literal["break", "reject"]
) -> list[Signal]:
    """Previous session's high / low (from these bars). `break`: the first close above PDH (long)
    / below PDL (short) after the previous close was not beyond it. `reject`: the first bar whose
    high reaches PDH but closes back below it (short), mirrored at PDL (long). One per level per
    day."""
    hl: dict[date, tuple[float, float]] = {}
    for b, d in zip(bars, sess, strict=True):
        h, lo = hl.get(d, (-math.inf, math.inf))
        hl[d] = (max(h, b.high), min(lo, b.low))
    days = sorted(hl)
    prev = {d: hl[days[k - 1]] for k, d in enumerate(days) if k}
    out: list[Signal] = []
    done: set[tuple[date, str]] = set()
    for i, b in enumerate(bars):
        d = sess[i]
        if d not in prev:
            continue
        pdh, pdl = prev[d]
        pc = bars[i - 1].close if i and sess[i - 1] == d else b.open
        if mode == "break":
            if (d, "h") not in done and b.close > pdh >= pc:
                out.append(Signal(i, "long"))
                done.add((d, "h"))
            if (d, "l") not in done and b.close < pdl <= pc:
                out.append(Signal(i, "short"))
                done.add((d, "l"))
        else:
            if (d, "h") not in done and b.high >= pdh > b.close and pc < pdh:
                out.append(Signal(i, "short"))
                done.add((d, "h"))
            if (d, "l") not in done and b.low <= pdl < b.close and pc > pdl:
                out.append(Signal(i, "long"))
                done.add((d, "l"))
    return out


def vwap_pullback_signals(
    bars: Sequence[Bar], sess: list[date], fut_1m: dict[datetime, float] | None = None
) -> list[Signal]:
    """Uptrend: the previous PULLBACK_TREND_BARS closes all above session VWAP and VWAP higher than
    that many bars ago; signal = the bar's low touches VWAP and it closes above it (long). Mirror
    for shorts; at most PULLBACK_MAX_PER_SIDE per side per day."""
    vw = session_vwap(bars, sess, fut_1m)
    n = PULLBACK_TREND_BARS
    out: list[Signal] = []
    count: dict[tuple[date, str], int] = {}
    for i, b in enumerate(bars):
        j = i - n
        if j < 0 or sess[j] != sess[i]:
            continue
        prior = range(j, i)
        for side in ("long", "short"):
            s = 1 if side == "long" else -1
            trend = all(s * (bars[k].close - vw[k]) > 0 for k in prior) and s * (vw[i] - vw[j]) > 0
            touch = (b.low <= vw[i] < b.close) if s > 0 else (b.high >= vw[i] > b.close)
            key = (sess[i], side)
            if trend and touch and count.get(key, 0) < PULLBACK_MAX_PER_SIDE:
                out.append(Signal(i, side))
                count[key] = count.get(key, 0) + 1
    return out


# ---- research.scalp_map's own trades (GTI step 2: `strategy-test --scalp-map`) ---------------
def parse_set(text: str) -> tuple[str, dict[str, Any]]:
    """A switch set from the command line: `name:k=v,k=v` or `k=v,k=v` (named by its text).
    Values are JSON where they parse (true, 2, 1.5), else plain text (veto)."""
    head, sep, rest = text.partition(":")
    name, body = (head, rest) if sep and "=" not in head else (text, text)
    params: dict[str, Any] = {}
    for part in filter(None, (x.strip() for x in body.split(","))):
        k, eq, v = part.partition("=")
        if not eq or not k.strip():
            raise ValueError(f"expected key=value, got {part!r}")
        try:
            params[k.strip()] = json.loads(v)
        except json.JSONDecodeError:
            params[k.strip()] = v.strip()
    if not params:
        raise ValueError(f"no settings in {text!r}")
    return name.strip(), params


def scalp_map_trades(
    trades: Sequence[TradeRecord], events: Sequence[Any], cost: float
) -> list[TradeRecord]:
    """The engine's trades at the test's flat cost; R = net / |entry - the signal's stop|.
    Flags carry the risk and the setup (reaction = today's setup)."""
    sig = {e.bar_start_utc: e.payload for e in events if e.event_type == "signal"}
    out = []
    for t in trades:
        p = sig.get(t.signal_bar_start, {})
        risk = abs(t.entry_px - p["stop"]) if "stop" in p else None
        net = t.gross_pts - cost
        out.append(t.model_copy(update={
            "cost_pts": cost, "net_pts": net, "r_multiple": net / risk if risk else None,
            "flags": [*t.flags, *([f"risk_pts={risk:.2f}"] if risk else []),
                      f"setup={p.get('setup', 'reaction')}"],
        }))  # fmt: skip
    return out


def ghost_map_trades(trades: Sequence[TradeRecord], cost: float) -> list[TradeRecord]:
    """research.ghost_map's trades at the test's flat cost; R = net / the stop distance the engine
    records in the `risk_pts=` flag (None without it)."""
    out = []
    for t in trades:
        risk = next((float(f.split("=", 1)[1]) for f in t.flags if f.startswith("risk_pts=")), 0.0)
        net = t.gross_pts - cost
        out.append(
            t.model_copy(
                update={
                    "cost_pts": cost,
                    "net_pts": net,
                    "r_multiple": net / risk if risk > 0 else None,
                }
            )
        )
    return out


def keep_days(
    bars: Sequence[Any], sess: list[date], trades: Sequence[TradeRecord], days: set[date],
    session_of: Callable[[datetime], date],
) -> tuple[list[Any], list[date], list[TradeRecord]]:  # fmt: skip
    """Bars, session labels and trades of the given days only (a run over every session, judged
    on the days that have futures flow)."""
    keep = [i for i, d in enumerate(sess) if d in days]
    return (
        [bars[i] for i in keep],
        [sess[i] for i in keep],
        [t for t in trades if session_of(t.entry_time) in days],
    )


def render_scalp_map_markdown(r: dict[str, Any]) -> str:
    """Report of `db.strategy_test.run_scalp_map`: one row per switch set and data kind."""
    lines = [
        f"# Strategy test: research.scalp_map ({r['timeframe']})",
        "",
        f"Data: {r['sessions']} sessions of stored 1m bars, {r['first']} to {r['last']}. Index "
        f"points, one unit, flat round-trip cost {r['cost_pts']:g} points per trade (an "
        "assumption, not measured). scalp_map's own entries and exits; R = net points / the "
        "signal's stop distance. Random = the same number of random trades per day, held as long.",
        "",
        "**Price only** runs every session with no futures flow (candle colours from price when "
        "`proxy_colors` is on, else none). **Futures flow** runs only the "
        f"{r['flow_sessions']} sessions with stored futures ticks (the engine runs over every "
        "session, so zones and the previous day are real; only trades on flow days count), so "
        "it cannot reach the 60-session rule yet.",
        "",
        "Descriptive research, not advice: every setting is PROVISIONAL and nothing here has a "
        "proven edge. With this many rows, one can pass by chance.",
        "",
        "| Set | Data | Sessions | Trades | Win % | Break-even win % | Avg net | Avg R "
        "| Profit factor | Random avg | Random as good | Tuning net | Held-out net | Max drawdown "
        "| Verdict |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for x in r["rows"]:
        c = x["scorecard"]
        lines.append(
            f"| {x['set']} | {x['mode']} | {x['sessions']} | {x['n_trades']} | "
            f"{_f(c['win_pct'], '.0f')} | {_f(c['breakeven_win_pct'], '.0f')} | "
            f"{_f(c['avg_net_pts'])} | {_f(c['avg_r'])} | {_f(c['profit_factor'], '.2f')} | "
            f"{_f(x['random_avg_pts'])} | {_f(x['random_share_at_least_as_good'], '.2f')} | "
            f"{_f(c['tuning_net_pts'], '+.0f')} | {_f(c['heldout_net_pts'], '+.0f')} | "
            f"{_f(c['max_drawdown_pts'], '.0f')} | **{c['label']}**: {c['reason']} |"
        )
    lines += ["", "Settings and trades per setup:", ""]
    seen: set[str] = set()
    for x in r["rows"]:
        if x["set"] in seen:
            continue
        seen.add(x["set"])
        lines.append(f"- **{x['set']}**: `{json.dumps(x['params'], sort_keys=True)}`")
    for x in r["rows"]:
        most = sorted(x["setups"].items(), key=lambda kv: (-kv[1], kv[0]))
        per = ", ".join(f"{k} {v}" for k, v in most) or "no trades"
        lines.append(f"- {x['set']} ({x['mode']}): {per}")
    lines += ["", "Rules per row (yes / no, value):", ""]
    for x in r["rows"]:
        rules = "; ".join(
            f"{y['name']}: {'yes' if y['passed'] else 'no'} ({y['detail']})"
            for y in x["scorecard"]["rules"]
        )
        lines.append(f"- **{x['set']} ({x['mode']})**: {rules}")
    lines.append("")
    return "\n".join(lines)


def _gm_row(x: dict[str, Any], first: list[str]) -> str:
    c = x["scorecard"]
    return (
        "| " + " | ".join(first) + f" | {x['sessions']} | {x['n_trades']} | "
        f"{_f(c['win_pct'], '.0f')} | {_f(c['breakeven_win_pct'], '.0f')} | "
        f"{_f(c['avg_net_pts'])} | {_f(c['avg_r'])} | {_f(c['profit_factor'], '.2f')} | "
        f"{_f(x['random_avg_pts'])} | {_f(x['random_share_at_least_as_good'], '.2f')} | "
        f"{_f(c['tuning_net_pts'], '+.0f')} | {_f(c['heldout_net_pts'], '+.0f')} | "
        f"{_f(c['max_drawdown_pts'], '.0f')} | **{c['label']}**: {c['reason']} |"
    )


def render_ghost_map_markdown(r: dict[str, Any]) -> str:
    """Report of `db.strategy_test.run_ghost_map`: one row per run and data kind, then one row per
    setup of the "each setup" run (GTI's one-side and two-trade rules off, so every setup gets its
    trades; still one position at a time)."""
    cols = (
        "| Sessions | Trades | Win % | Break-even win % | Avg net | Avg R | Profit factor "
        "| Random avg | Random as good | Tuning net | Held-out net | Max drawdown | Verdict |"
    )
    sep = "|---" * 13 + "|"
    lines = [
        f"# Strategy test: research.ghost_map ({r['timeframe']})",
        "",
        f"Data: {r['sessions']} sessions of stored 1m bars, {r['first']} to {r['last']}. Index "
        f"points, one unit, flat round-trip cost {r['cost_pts']:g} points per trade (an "
        "assumption, not measured). Ghost Map's own entries (stop orders on 1m bars) and exits; "
        "R = net points / the stop distance. Random = the same number of random trades per day, "
        "held as long.",
        "",
        "**Price only** runs every session with no futures flow: every candle colour is the OHLC "
        "proxy, so every trade is tagged `proxy`. **Futures flow** runs every session with the "
        f"stored futures ticks and judges only the {r['flow_sessions']} sessions that have them "
        "(real colours), so it cannot reach the 60-session rule yet.",
        "",
        "The big-win lock (B-06) is decided with the engine's own cost (3.1 + 0.1 a minute), not "
        "this flat cost, so at the flat cost a slightly different set of trades could have been "
        "taken. The each setup run lifts one side a day, the two-trade cap and the big-win lock; "
        "one position at a time still lets setups block each other.",
        "",
        "Descriptive research, not advice: every setting is PROVISIONAL and nothing here has a "
        "proven edge. With this many rows, one can pass by chance.",
        "",
        "| Run | Data " + cols,
        "|---|---" + sep,
    ]
    lines += [_gm_row(x, [x["set"], x["mode"]]) for x in r["rows"]]
    lines += ["", "Per setup (each setup run):", "", "| Setup | Run | Data " + cols,
              "|---|---|---" + sep]  # fmt: skip
    lines += [_gm_row(x, [x["setup"], x["set"], x["mode"]]) for x in r["per_setup"]]
    lines += ["", "Settings and trades per setup:", ""]
    seen: set[str] = set()
    for x in r["rows"]:
        if x["set"] not in seen:
            seen.add(x["set"])
            lines.append(f"- **{x['set']}**: `{json.dumps(x['params'], sort_keys=True)}`")
    for x in r["rows"]:
        most = sorted(x["setups"].items(), key=lambda kv: (-kv[1], kv[0]))
        per = ", ".join(f"{k} {v}" for k, v in most) or "no trades"
        lines.append(f"- {x['set']} ({x['mode']}): {per}")
    lines.append("")
    return "\n".join(lines)

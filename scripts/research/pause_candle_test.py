"""Pause-candle continuation test (analysis only; changes nothing in the engines or the DB).

Rules (long; short mirrors), on NIFTY 50 index bars resampled from stored 1m bars:
- impulse bar i-1: up bar, body >= IMPULSE_BODY of its range, range >= IMPULSE_ATR x ATR(14);
- pause bar i (same session): body <= PAUSE_BODY x impulse body, range <= PAUSE_RANGE x impulse
  range, low >= the impulse body's midpoint (gave back at most half of it);
- optional filter `vwap`: pause close above session VWAP (futures-volume weighted where stored,
  TWAP elsewhere, as NVS);
- signal only when the pause bar starts >= 15 min after the open and ends <= 14:30 IST;
- entry: buy-stop at pause high + 0.05, live for the next ENTRY_BARS bars of the session; a bar
  opening above the trigger fills at its open; cancelled if price touches the stop first;
- stop: pause low - STOP_BUF_PTS; skipped if risk < min-stop (C18) or > MAX_STOP_ATR x ATR;
- target: entry + k x risk (k in TARGETS); else exit at the close after HOLD bars or at the
  session's last bar. On the fill bar only the stop is checked (pessimistic); later bars use
  `step_bar` conservative (stop first when both are inside one bar);
- one trade at a time; 3 pts round-trip cost; judged by pass rule v2 with the random twin
  (random bar and side in the same session, same risk in points and same target multiple).

Run from the repo root:
  .venv/bin/python scripts/research/pause_candle_test.py --out docs/research/pause-candle-test.md
"""

import argparse
import math
import random
from collections.abc import Callable, Sequence
from datetime import date, timedelta
from typing import Any, Literal

from nifty.analytics.strategy_test import (
    atr_series,
    judge,
    label_candidates,
    render_rescore_markdown,
    rescore_row,
    session_vwap,
    sessions_index,
    weighted_sessions,
)
from nifty.contracts import Bar, TradeRecord
from nifty.db.bars import read_bars
from nifty.db.fut_volume import fut_volume_for
from nifty.db.instruments import find_instrument
from nifty.db.session import get_engine
from nifty.execution.barriers import step_bar
from nifty.marketdata.resample import resample
from nifty.marketdata.validation import validate_bars
from nifty.timeutil import Calendar

IMPULSE_BODY, IMPULSE_ATR = 0.70, 1.0
PAUSE_BODY, PAUSE_RANGE = 0.50, 0.60
ENTRY_BARS, HOLD, STOP_BUF_PTS, TICK, MAX_STOP_ATR = 2, 12, 1.0, 0.05, 1.5
FIRST_MIN, LAST_MIN = 15, 315  # minutes after the open: 09:30 .. 14:30 IST
TFS = ("3m", "5m", "15m")
TF_MIN = {"3m": 3, "5m": 5, "15m": 15}
MIN_STOPS = (10.0, 15.0, 20.0)
TARGETS = (1.5, 2.0)
FILTERS = ("none", "vwap")
RANDOM_SETS = 300
Side = Literal["long", "short"]


def pauses(
    bars: Sequence[Bar], sess: list[date], atr: Sequence[float], vw: Sequence[float],
    opens: dict[date, Any], flt: str,
) -> list[tuple[int, Side]]:  # fmt: skip
    out: list[tuple[int, Side]] = []
    for i in range(1, len(bars)):
        if sess[i] != sess[i - 1] or math.isnan(atr[i - 1]):
            continue
        imp, p = bars[i - 1], bars[i]
        mins = (p.bar_start_utc - opens[sess[i]]).total_seconds() / 60
        if mins < FIRST_MIN or (p.bar_end_utc - opens[sess[i]]).total_seconds() / 60 > LAST_MIN:
            continue
        rng, body = imp.high - imp.low, abs(imp.close - imp.open)
        if rng <= 0 or body < IMPULSE_BODY * rng or rng < IMPULSE_ATR * atr[i - 1]:
            continue
        if abs(p.close - p.open) > PAUSE_BODY * body or p.high - p.low > PAUSE_RANGE * rng:
            continue
        mid = (imp.open + imp.close) / 2
        if imp.close > imp.open and p.low >= mid and (flt == "none" or p.close > vw[i]):
            out.append((i, "long"))
        elif imp.close < imp.open and p.high <= mid and (flt == "none" or p.close < vw[i]):
            out.append((i, "short"))
    return out


def _session_end(sess: list[date], i: int) -> int:
    j = i
    while j + 1 < len(sess) and sess[j + 1] == sess[i]:
        j += 1
    return j


def walk(
    bars: Sequence[Bar], sess: list[date], e: int, entry: float, side: Side, risk: float,
    k: float, cost: float, iid: str, sig_i: int, tag: str,
) -> TradeRecord:  # fmt: skip
    """Trade from bar e (filled at `entry` inside it) to its exit."""
    s = 1.0 if side == "long" else -1.0
    stop, target = entry - s * risk, entry + s * k * risk
    end = _session_end(sess, e)
    mae = mfe = 0.0
    reason, px, k_exit = "", 0.0, e
    for j in range(e, end + 1):
        b = bars[j]
        if j == e:  # fill bar: only the stop counts (pessimistic)
            worst = b.low if s > 0 else b.high
            mae = max(0.0, s * (entry - worst))
            if s * (worst - stop) <= 0:
                reason, px, mae = "STOP", stop, risk
            else:
                mfe = max(0.0, s * ((b.high if s > 0 else b.low) - entry))
        else:
            o = step_bar(side, entry, stop, target, b, "conservative")
            mae, mfe = max(mae, o.mae), max(mfe, o.mfe)
            if o.reason is not None:
                reason, px = o.reason, o.px
        if not reason and j - e + 1 >= HOLD:
            reason, px = "TIME", b.close
        elif not reason and j == end:
            reason, px = "EOD", b.close
        if reason:
            k_exit = j
            break
    gross = s * (px - entry)
    return TradeRecord(
        trade_id=f"pause:{tag}:{bars[sig_i].bar_start_utc.isoformat()}",
        engine_id="research.pause_candle",
        instrument_id=iid,
        side=side,
        signal_bar_start=bars[sig_i].bar_start_utc,
        entry_time=bars[e].bar_start_utc,
        entry_px=entry,
        exit_time=bars[k_exit].bar_end_utc,
        exit_px=px,
        exit_reason="SL" if reason == "STOP" else reason,
        gross_pts=gross,
        cost_pts=cost,
        net_pts=gross - cost,
        r_multiple=(gross - cost) / risk,
        mae_pts=mae,
        mfe_pts=mfe,
        bars_held=k_exit - e + 1,
        execution_mode="conservative",
        flags=[f"risk_pts={risk:.2f}"],
    )


def trade_pause(
    bars: Sequence[Bar], sess: list[date], atr: Sequence[float], i: int, side: Side, k: float,
    min_stop: float, cost: float, iid: str, skips: dict[str, int],
) -> TradeRecord | None:  # fmt: skip
    s = 1.0 if side == "long" else -1.0
    p = bars[i]
    trig = p.high + TICK if s > 0 else p.low - TICK
    stop = p.low - STOP_BUF_PTS if s > 0 else p.high + STOP_BUF_PTS
    end = _session_end(sess, i)
    for e in range(i + 1, min(i + ENTRY_BARS, end) + 1):
        b = bars[e]
        if s * (b.open - trig) >= 0:
            entry = b.open
        elif s * ((b.high if s > 0 else b.low) - trig) >= 0:
            entry = trig
        else:
            if s * ((b.low if s > 0 else b.high) - stop) <= 0:
                skips["cancelled"] = skips.get("cancelled", 0) + 1
                return None
            continue
        risk = s * (entry - stop)
        if risk < min_stop:
            skips["min_stop"] = skips.get("min_stop", 0) + 1
            return None
        if risk > MAX_STOP_ATR * atr[i]:
            skips["too_wide"] = skips.get("too_wide", 0) + 1
            return None
        return walk(bars, sess, e, entry, side, risk, k, cost, iid, i, "real")
    skips["no_fill"] = skips.get("no_fill", 0) + 1
    return None


def random_twin(
    real: Sequence[TradeRecord], bars: Sequence[Bar], sess: list[date],
    session_of: Callable[[Any], date], k: float, cost: float, iid: str, seed: int,
) -> list[float]:  # fmt: skip
    """Mean net points of RANDOM_SETS random strategies: per real trade, a random bar of the same
    session (entry at its next open, never the last bar), random side, same risk and target."""
    rng = random.Random(seed)
    by_day: dict[date, list[int]] = {}
    for i, d in enumerate(sess):
        by_day.setdefault(d, []).append(i)
    out = []
    for _ in range(RANDOM_SETS):
        nets = []
        for r in real:
            idx = by_day[session_of(r.entry_time)][:-1]
            i = rng.choice(idx)
            side: Side = rng.choice(("long", "short"))
            risk = float(r.flags[0].split("=")[1])
            nets.append(
                walk(bars, sess, i + 1, bars[i + 1].open, side, risk, k, cost, iid, i, "rnd").net_pts
            )
        out.append(sum(nets) / len(nets))
    return out


def run(symbol: str, cost: float, seed: int) -> dict[str, Any]:
    cal = Calendar.load()
    with get_engine().begin() as conn:
        ins = find_instrument(conn, symbol)
        if ins is None:
            raise SystemExit(f"unknown symbol {symbol!r}")
        ok, _ = validate_bars(read_bars(conn, ins.instrument_id, "1m", None, None), cal)
        fut = fut_volume_for(conn, ins, ok, cal) or {}
    iid = ins.instrument_id
    tables, rows_all, days, n_w = [], [], [], 0
    for tf in TFS:
        bars = [b for b in resample(ok, tf, cal) if b.finalized]
        sess = sessions_index(bars, cal.session_date)
        days = sorted(set(sess))
        opens = {d: cal.session_bounds(d)[0] for d in days}
        atr, vw = atr_series(bars), session_vwap(bars, sess, fut)
        n_w = weighted_sessions(bars, sess, fut)
        rows = []
        for flt in FILTERS:
            sigs = pauses(bars, sess, atr, vw, opens, flt)
            for k in TARGETS:
                for ms in MIN_STOPS:
                    sk: dict[str, int] = {"signals": len(sigs)}
                    trades: list[TradeRecord] = []
                    busy_until = None
                    for i, side in sigs:
                        if busy_until is not None and bars[i].bar_end_utc <= busy_until:
                            sk["busy"] = sk.get("busy", 0) + 1
                            continue
                        t = trade_pause(bars, sess, atr, i, side, k, ms, cost, iid, sk)
                        if t is not None:
                            trades.append(t)
                            busy_until = t.exit_time
                    rand = random_twin(trades, bars, sess, cal.session_date, k, cost, iid, seed)
                    j = judge("pause", trades, bars, sess, cal.session_date,
                              timedelta(minutes=TF_MIN[tf] * HOLD), rand, seed)  # fmt: skip
                    name = f"pause ({flt}) {k:g}R · min-stop {ms:g}"
                    rows.append(rescore_row(
                        name, trades, sk, sess, cal.session_date,
                        j["random_share_at_least_as_good"], cost,
                        strat=f"{flt} {k:g}R", tf=tf, min_stop=ms,
                    ))  # fmt: skip
                    print(tf, name, len(trades), "trades", rows[-1]["v2"]["reason"][:60], flush=True)
        rows_all += rows
        tables.append({"title": f"Pause candle, {tf}", "first_col": "Version", "rows": rows})
    tf_list, ms_sorted = list(TFS), sorted(MIN_STOPS)
    adj = lambda seq, a, b: abs(seq.index(a) - seq.index(b)) == 1
    label_candidates(
        rows_all,
        lambda x, y: y["strat"] == x["strat"]
        and ((y["min_stop"] == x["min_stop"] and adj(tf_list, x["tf"], y["tf"]))
             or (y["tf"] == x["tf"] and adj(ms_sorted, x["min_stop"], y["min_stop"]))),
    )  # fmt: skip
    return {
        "symbol": ins.tradingsymbol, "cost_pts": cost, "sessions": len(days),
        "first": days[0].isoformat(), "last": days[-1].isoformat(), "tables": tables,
        "note": "Pause-candle rules: see `scripts/research/pause_candle_test.py` docstring. Entry "
                "is a stop order at the pause candle's high / low (not the next open); skipped "
                "counts: signals, cancelled (stop touched first), no_fill, min_stop, too_wide, "
                f"busy (a trade was open). VWAP futures-weighted on {n_w} of {len(days)} "
                "sessions, TWAP on the rest.",
    }  # fmt: skip


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbol", default="NIFTY 50")
    ap.add_argument("--cost-pts", type=float, default=3.0)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--out")
    a = ap.parse_args()
    md = render_rescore_markdown(run(a.symbol, a.cost_pts, a.seed)).replace(
        "# Strategy re-score (C18)", "# Pause-candle test"
    ).replace(
        "entries at the next bar's open, flat by the session's last bar; the random twin uses the "
        "same exits and min-stop.",
        "entries by stop order at the pause candle's high / low, flat by the session's last bar; "
        "the random twin enters a random bar's open with the same risk and target.",
    )
    if a.out:
        with open(a.out, "w") as f:
            f.write(md + "\n")
        print("wrote", a.out)
    else:
        print(md)


if __name__ == "__main__":
    main()

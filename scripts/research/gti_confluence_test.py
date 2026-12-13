"""GTI-style confluence backtest (analysis only; changes nothing in the engines or the DB).

Setup (coordinator brief, 2026-12-07), 3m NIFTY index bars, daily ladder `pine.ladder_zones`:
- SELL: a bar reaches the Supply or Supply Target zone (high >= bottom, close <= top) and is
  yellow or blue; optional bubble on that bar or the next; optional weekly filter close < weekly
  pivot. BUY mirrors it (magenta or yellow into Demand / Demand Target, close > weekly pivot).
- Entry next bar open. Stop (user update 2026-12-07) = `close_back`: a close back into the zone
  against the trade (short: above the zone's bottom; long: below its top), filled at the next
  open. Reference rows use `far`: a close beyond the zone's far edge (the vendor rule).
  R = (zone far edge, or the signal bar's extreme if further) - entry, for both.
- One trade per zone per day, one position at a time, 3 pts cost.
- Exits: (a) 1.7R target, (b) next zone (Supply -> Demand top, Supply Target -> the open),
  (c) opposite colour at an opposite zone or end of day. Never overnight (the user dropped (d)).
Extra families from the vendor's settings guide (2026-12-07), see their docstrings:
- `first_touch` (C): the day's first touch of a zone, no colour; the zone-only baseline.
- `candle_range` (A): break of a blue candle's high (stop its low) / magenta candle's low, 1.7R,
  with and without the "not at the opposite zone on the first attempt" exceptions.
- `parrot` (B): break of a parrot-green (yellow rule, up) candle's low, stop the previous candle's
  high, 1.7R, with and without a big-uptrend filter.
The heavy-selling candle is called MAGENTA (the app's colour; the brief's "black").

Candle colours (k = 2): blue = up bar, z >= 2; magenta = down bar, z >= 2; yellow = z >= 2 and body
<= 30 % of the range (on a down bar = GTI "orange", a sell trigger with yellow and blue);
bubble = z >= 3 (flow: a sell bubble confirms a sell, a buy bubble a buy). z sources:
- `vol` / `vol_tod`: NIFTY futures 1m volume per 3m bar (roll `volume`), last 50 bars / same time
  of day over 20 sessions. Only sessions with futures volume.
- `flow` / `flow_tod`: real delta colours of `pine.flow_candles` (ticks only).
- `range` / `range_tod`: full-history SUBSTITUTE, z of the 3m bar's high-low range (not volume).
- `price`: no z at all: blue = up bar, magenta = down bar, yellow = body <= 30 % of range.
- `any`: no colour condition (zone + weekly filter only).

Reuses `analytics.strategy_test` (ladder_exit, random_expectancies, judge, scorecard, monthly) and
the ladder / flow engines unchanged. Run from backend/:
  ../.venv/bin/python ../scripts/research/gti_confluence_test.py --out <dir>
"""

import argparse
import json
import math
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from statistics import mean
from typing import Any, Literal

from sqlalchemy import text

from nifty.analytics.strategy_test import (
    Ladder,
    Signal,
    judge,
    ladder_exit,
    monthly,
    random_expectancies,
    scorecard,
    session_vwap,
    sessions_index,
)
from nifty.contracts import Bar, TradeRecord
from nifty.db.bars import read_bars
from nifty.db.fut_flow import fut_flow_1m
from nifty.db.fut_volume import fut_volume_1m
from nifty.db.instruments import find_instrument
from nifty.db.session import get_engine
from nifty.engines import pinekit as pk
from nifty.engines.base import load_builtin_engines
from nifty.engines.ladder.parity import zone_accuracy
from nifty.engines.runner import run_batch
from nifty.marketdata.validation import validate_bars
from nifty.timeutil import IST, Calendar

Side = Literal["long", "short"]
K, BUBBLE_Z, BODY = 2.0, 3.0, 0.30
TARGET_R = 1.7
OVERNIGHT_EXIT_MIN = 11 * 60 + 30  # 11:30 IST
COST = 3.0
EID = "research.gti_confluence"
EXIT_NAMES = {"a": "1.7R", "b": "next zone", "c": "opposite colour / EOD"}
SANITY_DAYS = (date(2026, 1, 9), date(2026, 1, 12), date(2026, 6, 25))


@dataclass
class Colours:
    name: str
    valid: list[bool]
    blue: list[bool]
    magenta: list[bool]
    yellow: list[bool]
    bubble: list[bool] | None  # None = no bubble concept for this source
    bub_sell: list[bool] | None = None  # flow only: bubble with net selling (delta < 0)
    bub_buy: list[bool] | None = None
    sessions: set[date] = field(default_factory=set)  # sessions this source covers


def z_colours(name: str, bars: Sequence[Bar], sess: list[date], x: list[float | None], tod: bool) -> Colours:
    n = len(bars)
    zs, tz = pk.ZScore(50, 20), pk.TodZScore(20, 5)
    valid, blue, magenta, yellow, bub = [False] * n, [False] * n, [False] * n, [False] * n, [False] * n
    covered: set[date] = set()
    for i, b in enumerate(bars):
        v = x[i]
        if v is None:
            continue
        covered.add(sess[i])
        z = tz.update(str(pk.bar_minutes_ist(b.bar_start_utc)), v) if tod else zs.update(v)
        if z != z:
            continue
        valid[i] = True
        rng, body = b.high - b.low, abs(b.close - b.open)
        blue[i] = z >= K and b.close > b.open
        magenta[i] = z >= K and b.close < b.open
        yellow[i] = z >= K and rng > 0 and body <= BODY * rng
        bub[i] = z >= BUBBLE_Z
    return Colours(name, valid, blue, magenta, yellow, bub, sessions=covered)


def price_colours(bars: Sequence[Bar], sess: list[date], any_colour: bool) -> Colours:
    n = len(bars)
    if any_colour:
        t = [True] * n
        return Colours("any", t, t, t, t, None, sessions=set(sess))
    blue = [b.close > b.open for b in bars]
    magenta = [b.close < b.open for b in bars]
    yellow = [(b.high - b.low) > 0 and abs(b.close - b.open) <= BODY * (b.high - b.low) for b in bars]
    return Colours("price", [True] * n, blue, magenta, yellow, None, sessions=set(sess))


def flow_colours(name: str, bars: Sequence[Bar], plots: dict[datetime, dict[str, Any]]) -> Colours:
    n = len(bars)
    valid, blue, magenta, yellow, bub = [False] * n, [False] * n, [False] * n, [False] * n, [False] * n
    bs, bb = [False] * n, [False] * n
    covered: set[date] = set()
    for i, b in enumerate(bars):
        p = plots.get(b.bar_start_utc) or {}
        zv = p.get("vol_z")
        if p.get("delta") is None or p.get("delta") != p.get("delta"):
            continue
        covered.add(Calendar.session_date(b.bar_start_utc))
        if zv is None or zv != zv:
            continue
        valid[i] = True
        code = p.get("flow_color")
        c = int(code) if code is not None and code == code else 0
        blue[i], magenta[i], yellow[i] = c == 1, c == 2, c in (3, 4)
        bub[i] = zv >= BUBBLE_Z
        bs[i] = bub[i] and p["delta"] < 0
        bb[i] = bub[i] and p["delta"] > 0
    return Colours(name, valid, blue, magenta, yellow, bub, bs, bb, sessions=covered)


@dataclass(frozen=True)
class Setup:
    conf: int  # bar whose close confirms (signal bar, or the next bar when its bubble confirms)
    sig: int
    side: Side
    zone: str
    bot: float
    top: float
    ext: float  # signal bar(s) extreme on the stop side


def setups(
    bars: Sequence[Bar], sess: list[date], lad: dict[date, Ladder], wpiv: list[float | None],
    col: Colours, weekly: bool, bubble: bool,
) -> list[Setup]:  # fmt: skip
    out = []
    for i, b in enumerate(bars):
        L = lad.get(sess[i])
        if L is None or not col.valid[i]:
            continue
        for zn in ("supply_target", "supply", "demand", "demand_target"):
            if zn not in L.zones:
                continue
            bot, top = L.zones[zn]
            short = zn.startswith("supply")
            if short:
                if not (b.high >= bot and b.close <= top and (col.yellow[i] or col.blue[i])):
                    continue
            elif not (b.low <= top and b.close >= bot and (col.yellow[i] or col.magenta[i])):
                continue
            if weekly:
                w = wpiv[i]
                if w is None or (b.close >= w if short else b.close <= w):
                    continue
            conf = i
            if bubble:
                assert col.bubble is not None
                # GTI: a sell (red) bubble confirms a sell, a buy (green) bubble a buy; the volume
                # proxy has no delta, so any z >= 3 bar counts
                bl = col.bubble if col.bub_sell is None else (col.bub_sell if short else col.bub_buy)
                assert bl is not None
                if bl[i]:
                    conf = i
                elif i + 1 < len(bars) and sess[i + 1] == sess[i] and bl[i + 1]:
                    c = bars[i + 1].close
                    if (c > top) if short else (c < bot):  # stop already hit on the confirm bar
                        continue
                    conf = i + 1
                else:
                    continue
            ext = max(x.high for x in bars[i : conf + 1]) if short else min(x.low for x in bars[i : conf + 1])
            out.append(Setup(conf, i, "short" if short else "long", zn, bot, top, ext))
    return sorted(out, key=lambda s: (s.conf, s.sig))


def session_end(sess: list[date], i: int, ends: dict[date, int]) -> int:
    return ends[sess[i]]


def gti_exit(
    bars: Sequence[Bar], sess: list[date], conf: int, side: Side, stop_edge: float,
    target: float | None, end: int, opp: Callable[[int], bool] | None, r_pts: float, tag: str,
    stop_label: str = "STOP", need_stop_side: bool = True,
) -> tuple[TradeRecord, int] | None:  # fmt: skip
    """Same mechanics as `ladder_exit` (target intrabar, a gap through it fills at the open; stop =
    a close beyond `stop_edge`, filled at the next open), plus an optional `opp` exit (a bar
    closing with the opposite signal: out at the next open) and an `end` bar index that may lie in
    a later session. R = net / `r_pts`."""
    e = conf + 1
    if e > end or sess[e] != sess[conf]:
        return None
    s = 1.0 if side == "long" else -1.0
    entry = bars[e].open
    if (need_stop_side and s * (entry - stop_edge) <= 0) or r_pts <= 0 or (target is not None and s * (target - entry) <= 0):
        return None
    mae = mfe = 0.0
    k, px, reason = e, entry, ""
    while True:
        b = bars[k]
        fav, adv = (b.high, b.low) if s > 0 else (b.low, b.high)
        if target is not None:
            if k > e and s * (b.open - target) >= 0:
                px, reason = b.open, "TARGET"
            elif s * (fav - target) >= 0:
                px, reason = target, "TARGET"
        mfe = max(mfe, s * ((px if reason else fav) - entry))
        mae = max(mae, s * (entry - adv)) if not reason else mae
        if reason:
            break
        stop_hit = s * (b.close - stop_edge) < 0
        if stop_hit or (opp is not None and opp(k)):
            if k < end:
                k, px, reason = k + 1, bars[k + 1].open, stop_label if stop_hit else "OPP"
            else:
                px, reason = b.close, "EOD"
            break
        if k == end:
            px, reason = b.close, "EOD" if sess[k] == sess[e] else "NEXT_DAY_1130"
            break
        k += 1
    gross = s * (px - entry)
    exit_time = bars[k].bar_start_utc if reason in ("STOP", "CLOSE_BACK", "OPP") else bars[k].bar_end_utc
    return (
        TradeRecord(
            trade_id=f"{EID}:{tag}:{bars[conf].bar_start_utc.isoformat()}", engine_id=EID,
            instrument_id="kite:NSE:NIFTY 50", side=side, signal_bar_start=bars[conf].bar_start_utc,
            entry_time=bars[e].bar_start_utc, entry_px=entry, exit_time=exit_time, exit_px=px,
            exit_reason=reason, gross_pts=gross, cost_pts=COST, net_pts=gross - COST,
            r_multiple=(gross - COST) / r_pts, mae_pts=mae, mfe_pts=mfe, bars_held=k - e + 1,
            execution_mode="conservative",
            flags=[f"risk_pts={s * (entry - stop_edge):.2f}", f"r_pts={r_pts:.2f}",
                   f"target_pts={'nan' if target is None else f'{s * (target - entry):.2f}'}"],
        ),
        k,
    )  # fmt: skip


@dataclass
class Ctx:
    bars: list[Bar]
    sess: list[date]
    lad: dict[date, Ladder]
    wpiv: list[float | None]
    ends: dict[date, int]  # session -> last bar index
    overnight_end: dict[date, int]  # session -> last bar index ending <= 11:30 IST next session


def next_zone(L: Ladder, zone: str) -> float | None:
    z = L.zones
    m = {
        "supply": z["demand"][1] if "demand" in z else None,
        "supply_target": L.anchor,
        "demand": z["supply"][0] if "supply" in z else None,
        "demand_target": L.anchor,
    }
    return m[zone]


def opp_fn(c: Ctx, col: Colours, side: Side) -> Callable[[int], bool]:
    """For a short: a magenta candle touching today's Demand / Demand Target; mirrored for a long."""

    def f(k: int) -> bool:
        L = c.lad.get(c.sess[k])
        if L is None or not col.valid[k]:
            return False
        b = c.bars[k]
        if side == "short":
            return col.magenta[k] and any(b.low <= L.zones[z][1] for z in ("demand", "demand_target") if z in L.zones)
        return col.blue[k] and any(b.high >= L.zones[z][0] for z in ("supply", "supply_target") if z in L.zones)

    return f


def trade_one(
    c: Ctx, col: Colours, st: Setup, exit_kind: str, tag: str, stop: str
) -> tuple[TradeRecord, int] | None:
    e = st.conf + 1
    if e >= len(c.bars) or c.sess[e] != c.sess[st.conf]:
        return None
    long = st.side == "long"
    entry = c.bars[e].open
    # close_back (user, 2026-12-07): out when a close re-enters the zone against the trade (short:
    # close above the zone's bottom; long: close below its top). far: close beyond the far edge.
    edge = (st.top if long else st.bot) if stop == "close_back" else (st.bot if long else st.top)
    r_pts = (entry - min(st.bot, st.ext)) if long else (max(st.top, st.ext) - entry)
    L = c.lad[c.sess[st.conf]]
    end = c.ends[c.sess[st.conf]]
    tgt: float | None
    opp = None
    if exit_kind == "a":
        tgt = entry + (1 if long else -1) * TARGET_R * r_pts
    elif exit_kind == "b":
        tgt = next_zone(L, st.zone)
        if tgt is None:
            return None
    else:
        tgt, opp = None, opp_fn(c, col, st.side)
    if stop == "close_back":
        return gti_exit(c.bars, c.sess, st.conf, st.side, edge, tgt, end, opp, r_pts, tag,
                        "CLOSE_BACK", need_stop_side=False)  # fmt: skip
    return gti_exit(c.bars, c.sess, st.conf, st.side, edge, tgt, end, opp, r_pts, tag)


def first_touch_setups(c: Ctx, weekly: bool) -> list[Setup]:
    """The day's first touch of each zone (high >= bottom for supply, low <= top for demand); a
    setup only if that bar closes on the near side of the far edge (and passes the weekly filter)."""
    out = []
    seen: set[tuple[date, str]] = set()
    for i, b in enumerate(c.bars):
        L = c.lad.get(c.sess[i])
        if L is None:
            continue
        for zn, (bot, top) in L.zones.items():
            short = zn.startswith("supply")
            if (c.sess[i], zn) in seen or not (b.high >= bot if short else b.low <= top):
                continue
            seen.add((c.sess[i], zn))
            if (b.close > top) if short else (b.close < bot):
                continue
            w = c.wpiv[i]
            if weekly and (w is None or (b.close >= w if short else b.close <= w)):
                continue
            out.append(Setup(i, i, "short" if short else "long", zn, bot, top, b.high if short else b.low))
    return sorted(out, key=lambda s: s.conf)


def run_variant(
    c: Ctx, col: Colours, weekly: bool, bubble: bool, exit_kind: str, tag: str, stop: str,
    first_touch: bool = False,
) -> tuple[list[TradeRecord], dict[str, int]]:  # fmt: skip
    trades: list[TradeRecord] = []
    used: set[tuple[date, str]] = set()
    busy_until = -1
    sk = {"busy": 0, "zone_used": 0, "no_trade": 0}
    todo = first_touch_setups(c, weekly) if first_touch else setups(c.bars, c.sess, c.lad, c.wpiv, col, weekly, bubble)
    for st in todo:
        key = (c.sess[st.conf], st.zone)
        if key in used:
            sk["zone_used"] += 1
            continue
        if st.conf <= busy_until:
            sk["busy"] += 1
            continue
        r = trade_one(c, col, st, exit_kind, tag, stop)
        if r is None:
            sk["no_trade"] += 1
            continue
        used.add(key)
        trades.append(r[0])
        busy_until = r[1]
    return trades, sk


def twin(c: Ctx, col: Colours, exit_kind: str, stop: str, s: Signal, real: TradeRecord) -> TradeRecord | None:
    """Random twin: random bar and side of the same session, the real trade's stop and target
    distances (or, for (c), the same opposite-colour exit), same end of trade."""
    fl = dict(f.split("=") for f in real.flags if "=" in f)
    risk, r_pts = float(fl["risk_pts"]), float(fl["r_pts"])
    e = s.i + 1
    if e >= len(c.bars) or c.sess[e] != c.sess[s.i]:
        return None
    sg = 1.0 if s.side == "long" else -1.0
    entry = c.bars[e].open
    end = c.ends[c.sess[s.i]]
    if exit_kind == "c":
        tgt, opp = None, opp_fn(c, col, s.side)
    else:
        tgt, opp = entry + sg * float(fl["target_pts"]), None
    r = gti_exit(c.bars, c.sess, s.i, s.side, entry - sg * risk, tgt, end, opp, r_pts, "random",
                 "CLOSE_BACK" if stop == "close_back" else "STOP", stop != "close_back")  # fmt: skip
    return None if r is None else r[0]


def stop_exit(
    c: Ctx, e: int, side: Side, entry: float, stop: float, target: float, tag: str, sig: int,
    entry_open: bool,
) -> tuple[TradeRecord, int] | None:  # fmt: skip
    """Resting stop and target from bar e (the fill bar), flat at the session's last close.
    A bar touching both = stop (conservative). On the fill bar itself only its part after the
    fill is unknown, so a stop or target touched on it counts (stop first). A gap through either
    on a later bar fills at that bar's open."""
    s = 1.0 if side == "long" else -1.0
    risk = s * (entry - stop)
    if risk <= 0:
        return None
    end = c.ends[c.sess[e]]
    mae = mfe = 0.0
    k = e
    while True:
        b = c.bars[k]
        fav, adv = (b.high, b.low) if s > 0 else (b.low, b.high)
        px, reason = 0.0, ""
        if k > e or entry_open:
            if k > e and s * (b.open - stop) <= 0:
                px, reason = b.open, "STOP"
            elif k > e and s * (b.open - target) >= 0:
                px, reason = b.open, "TARGET"
        if not reason and s * (adv - stop) <= 0:
            px, reason = stop, "STOP"
        elif not reason and s * (fav - target) >= 0:
            px, reason = target, "TARGET"
        mae = max(mae, s * (entry - adv))
        mfe = max(mfe, s * (fav - entry))
        if not reason and k == end:
            px, reason = b.close, "EOD"
        if reason:
            break
        k += 1
    gross = s * (px - entry)
    return (
        TradeRecord(
            trade_id=f"{EID}:{tag}:{c.bars[sig].bar_start_utc.isoformat()}", engine_id=EID,
            instrument_id="kite:NSE:NIFTY 50", side=side, signal_bar_start=c.bars[sig].bar_start_utc,
            entry_time=c.bars[e].bar_start_utc, entry_px=entry, exit_time=c.bars[k].bar_end_utc, exit_px=px,
            exit_reason=reason, gross_pts=gross, cost_pts=COST, net_pts=gross - COST,
            r_multiple=(gross - COST) / risk, mae_pts=mae, mfe_pts=mfe, bars_held=k - e + 1,
            execution_mode="conservative",
            flags=[f"risk_pts={risk:.2f}", f"r_pts={risk:.2f}", f"target_pts={s * (target - entry):.2f}"],
        ),
        k,
    )  # fmt: skip


def near_zone(L: Ladder | None, b: Bar, kinds: tuple[str, str]) -> bool:
    """Candle in or near a zone: overlaps [bottom - width, top + width] of either zone."""
    if L is None:
        return False
    for zn in kinds:
        if zn in L.zones:
            bot, top = L.zones[zn]
            w = top - bot
            if b.high >= bot - w and b.low <= top + w:
                return True
    return False


def breakout_trades(
    c: Ctx, col: Colours, kind: str, exceptions: bool, trend_filter: bool, vw: list[float],
    datr: dict[date, float], tag: str,
) -> tuple[list[TradeRecord], dict[str, int]]:  # fmt: skip
    """A) `range`: a blue candle arms a buy stop at its high (stop loss its low); a magenta candle a
    sell stop at its low (stop loss its high). With `exceptions`, a blue candle in/near Supply or
    Supply Target (magenta near Demand / Demand Target) arms nothing.
    B) `parrot`: an up candle with the yellow rule arms a sell stop at its low, stop loss the
    previous candle's high. `trend_filter` skips it when the close is above a rising session VWAP
    (higher than 5 bars ago; TWAP where no futures volume) AND more than 1 daily ATR above the
    day's open.
    An armed order lives until the session ends, the stop-loss level trades first (cancelled), or a
    newer candle of the same side re-arms it. Fill at the trigger (or the open if it gaps past),
    from the bar after the candle. Target 1.7R. One position at a time."""
    trades: list[TradeRecord] = []
    sk = {"armed": 0, "exception": 0, "trend": 0, "cancelled": 0, "busy": 0}
    pend: dict[Side, tuple[int, float, float] | None] = {"long": None, "short": None}
    busy_until = -1
    for i, b in enumerate(c.bars):
        if i and c.sess[i] != c.sess[i - 1]:
            pend = {"long": None, "short": None}
        # fill or cancel orders armed on earlier bars
        for side in ("long", "short"):
            p = pend[side]
            if p is None:
                continue
            sig, trig, sl = p
            s = 1.0 if side == "long" else -1.0
            if i <= busy_until:
                continue
            gap_fill = s * (b.open - trig) >= 0
            if s * (b.open - sl) <= 0:
                pend[side] = None
                sk["cancelled"] += 1
                continue
            if gap_fill or s * ((b.high if s > 0 else b.low) - trig) >= 0:
                entry = b.open if gap_fill else trig
                tgt = entry + s * TARGET_R * s * (entry - sl)
                r = stop_exit(c, i, side, entry, sl, tgt, tag, sig, gap_fill)
                pend[side] = None
                if r is not None:
                    trades.append(r[0])
                    busy_until = r[1]
            elif s * ((b.low if s > 0 else b.high) - sl) <= 0:
                pend[side] = None
                sk["cancelled"] += 1
        if not col.valid[i] or i + 1 >= len(c.bars) or c.sess[i + 1] != c.sess[i]:
            continue
        L = c.lad.get(c.sess[i])
        up = b.close > b.open
        if kind == "range":
            if col.blue[i]:
                if exceptions and near_zone(L, b, ("supply", "supply_target")):
                    sk["exception"] += 1
                else:
                    pend["long"] = (i, b.high, b.low)
                    sk["armed"] += 1
            if col.magenta[i]:
                if exceptions and near_zone(L, b, ("demand", "demand_target")):
                    sk["exception"] += 1
                else:
                    pend["short"] = (i, b.low, b.high)
                    sk["armed"] += 1
        elif col.yellow[i] and up and i and c.sess[i - 1] == c.sess[i]:
            day_open = c.bars[next(j for j in range(i, -1, -1) if j == 0 or c.sess[j - 1] != c.sess[i])].open
            rising = i >= 5 and c.sess[i - 5] == c.sess[i] and vw[i] > vw[i - 5]
            a_ = datr.get(c.sess[i], math.nan)
            if trend_filter and b.close > vw[i] and rising and a_ == a_ and b.close - day_open > a_:
                sk["trend"] += 1
            else:
                pend["short"] = (i, b.low, c.bars[i - 1].high)
                sk["armed"] += 1
    return trades, sk


def break_twin(c: Ctx, s: Signal, real: TradeRecord) -> TradeRecord | None:
    """Random twin of a breakout trade: entry at the next open, the real trade's stop and target
    distances as resting orders."""
    fl = dict(f.split("=") for f in real.flags if "=" in f)
    risk, tg = float(fl["risk_pts"]), float(fl["target_pts"])
    e = s.i + 1
    if e >= len(c.bars) or c.sess[e] != c.sess[s.i]:
        return None
    sg = 1.0 if s.side == "long" else -1.0
    entry = c.bars[e].open
    r = stop_exit(c, e, s.side, entry, entry - sg * risk, entry + sg * tg, "random", s.i, True)
    return None if r is None else r[0]


def max_dd(net: Sequence[float]) -> float:
    eq = peak = dd = 0.0
    for x in net:
        eq += x
        peak = max(peak, eq)
        dd = max(dd, peak - eq)
    return dd


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--sets", type=int, default=300)
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    load_builtin_engines()
    cal = Calendar.load()
    eng = get_engine()
    with eng.connect() as conn:
        conn.execute(text("SET TRANSACTION READ ONLY"))
        ins = find_instrument(conn, "NIFTY 50")
        assert ins is not None
        ok, _ = validate_bars(read_bars(conn, ins.instrument_id, "1m", None, None), cal)
        start, end_ts = ok[0].bar_start_utc, ok[-1].bar_end_utc
        vol1m = fut_volume_1m(conn, start, end_ts, cal, "volume")
        flow1m = fut_flow_1m(conn, start, end_ts, cal, "volume")
    print(f"1m bars {len(ok)}; futures-volume minutes {len(vol1m)}; flow minutes {len(flow1m)}; {time.time() - t0:.0f}s")

    res = run_batch("pine.ladder_zones", {}, ok, "3m", instrument=ins, calendar=cal)
    bars = res.bars
    sess = sessions_index(bars, cal.session_date)
    plots = dict(res.plots)
    lad = {
        cal.session_date(e.bar_start_utc): Ladder(e.bar_start_utc, "1d", e.payload["anchor_pts"],
                                                  {k: (v[0], v[1]) for k, v in e.payload["zones"].items()})
        for e in res.events if e.event_type == "ladder" and e.payload["tf"] == "1d"
    }  # fmt: skip
    wpiv = [(plots.get(b.bar_start_utc) or {}).get("weekly_pivot") for b in bars]
    wpiv = [None if w is None or w != w else float(w) for w in wpiv]
    ends: dict[date, int] = {}
    for i, d in enumerate(sess):
        ends[d] = i
    days = sorted(ends)
    on_end: dict[date, int] = {}
    for j, d in enumerate(days):
        if j + 1 < len(days):
            nd = days[j + 1]
            lo = ends[days[j]] + 1
            k = lo
            while k <= ends[nd] and pk.bar_minutes_ist(bars[k].bar_end_utc) <= OVERNIGHT_EXIT_MIN:
                k += 1
            on_end[d] = max(lo, k - 1)
        else:
            on_end[d] = ends[d]
    c = Ctx(bars, sess, lad, wpiv, ends, on_end)

    # zone accuracy gate, as run_ladder
    ohlc: dict[str, list[float]] = {}
    for b, d in zip(bars, sess, strict=True):
        x = ohlc.get(d.isoformat())
        if x is None:
            ohlc[d.isoformat()] = [b.open, b.high, b.low, b.close]
        else:
            x[1], x[2], x[3] = max(x[1], b.high), min(x[2], b.low), b.close
    gate = zone_accuracy(sorted(ohlc), ohlc)

    # volume per 3m bar
    def per_bar(m1: dict[datetime, Any], f: Callable[[Any], float]) -> list[float | None]:
        outv: list[float | None] = []
        for b in bars:
            t, s, got = b.bar_start_utc, 0.0, False
            while t < b.bar_end_utc:
                if t in m1:
                    s += f(m1[t])
                    got = True
                t += timedelta(minutes=1)
            outv.append(s if got else None)
        return outv

    vol3 = per_bar(vol1m, float)
    rng3: list[float | None] = [b.high - b.low for b in bars]
    sources = [
        price_colours(bars, sess, True),
        price_colours(bars, sess, False),
        z_colours("range", bars, sess, rng3, False),
        z_colours("range_tod", bars, sess, rng3, True),
        z_colours("vol", bars, sess, vol3, False),
        z_colours("vol_tod", bars, sess, vol3, True),
    ]
    if flow1m:
        fsess = sorted({cal.session_date(t) for t in flow1m})
        lo = cal.session_bounds(fsess[0])[0]
        sub = [b for b in ok if b.bar_start_utc >= lo - timedelta(days=0)]
        for nm, tod in (("flow", False), ("flow_tod", True)):
            fr = run_batch("pine.flow_candles", {"fut_roll": "volume", "tod_baseline": tod}, sub, "3m",
                           instrument=ins, calendar=cal, fut_flow_1m=flow1m)  # fmt: skip
            sources.append(flow_colours(nm, bars, dict(fr.plots)))
    print(f"engines done {time.time() - t0:.0f}s; sessions {len(days)}, ladders {len(lad)}")

    # equivalence check: gti_exit == ladder_exit for a fixed target and no opp
    chk = 0
    for st in setups(bars, sess, lad, wpiv, sources[0], False, False)[:300]:
        tgt = next_zone(lad[sess[st.conf]], st.zone)
        if tgt is None:
            continue
        edge = st.bot if st.side == "long" else st.top
        a1 = ladder_exit(bars, sess, st.conf, st.side, edge, tgt, COST, EID, ins.instrument_id, "x")
        a2 = gti_exit(bars, sess, st.conf, st.side, edge, tgt, ends[sess[st.conf]], None, 1.0, "x")
        assert (a1 is None) == (a2 is None), st
        if a1 and a2:
            assert abs(a1[0].net_pts - a2[0].net_pts) < 1e-9 and a1[1] == a2[1], st
            chk += 1
    print(f"exit equivalence with ladder_exit: {chk} trades identical")

    rows: list[dict[str, Any]] = []
    all_trades: dict[str, list[TradeRecord]] = {}
    counts: dict[str, Any] = {}

    def record(
        tag: str, meta: dict[str, Any], trades: list[TradeRecord], sk: dict[str, int],
        twin_fn: Callable[[Signal, TradeRecord], TradeRecord | None], covered: set[date],
    ) -> None:  # fmt: skip
        idx = [i for i, d in enumerate(sess) if d in covered]
        sbars, ssess = [bars[i] for i in idx], [sess[i] for i in idx]
        rand = random_expectancies(trades, bars, sess, cal.session_date, twin_fn, a.seed, a.sets) if trades else []
        j = judge(tag, trades, sbars, ssess, cal.session_date, timedelta(hours=7), rand, a.seed)
        sc = scorecard(trades, ssess, cal.session_date, j["random_share_at_least_as_good"], gate["passed"])
        net = [t.net_pts for t in trades]
        rs = [t.r_multiple for t in trades if t.r_multiple is not None]
        rpts = [float(dict(f.split("=") for f in t.flags)["r_pts"]) for t in trades]
        rows.append({
            "tag": tag, **meta, "sessions": len(covered), "trades": len(trades), "skips": sk,
            "win_pct": sc["win_pct"], "be_win_pct": sc["breakeven_win_pct"],
            "avg_net": mean(net) if net else math.nan, "avg_r": mean(rs) if rs else math.nan,
            "median_r_pts": sorted(rpts)[len(rpts) // 2] if rpts else math.nan,
            "total": sum(net), "max_dd": max_dd(net), "pf": sc["profit_factor"],
            "tune_net": sc["tuning_net_pts"], "held_net": sc["heldout_net_pts"],
            "tune_avg": sc["tuning_avg_pts"], "held_avg": sc["heldout_avg_pts"],
            "rand_avg": j["random_avg_pts"], "rand_share": j["random_share_at_least_as_good"],
            "label": sc["label"], "reason": sc["reason"], "research_verdict": j["verdict"]["verdict"],
            "rules": sc["rules"], "monthly": monthly(trades, cal.session_date),
            "exits": {k: sum(t.exit_reason == k for t in trades) for k in {t.exit_reason for t in trades}},
        })  # fmt: skip
        all_trades[tag] = trades
        r = rows[-1]
        print(f"{tag:44s} n={len(trades):4d} avgnet={r['avg_net']:+7.2f} avgR={r['avg_r']:+6.2f} "
              f"rand={r['rand_avg']:+6.2f} share={r['rand_share']:.2f} {sc['label']}  {time.time() - t0:.0f}s", flush=True)  # fmt: skip

    for col in sources:
        n = len(bars)
        counts[col.name] = {"blue": sum(col.blue[i] and col.valid[i] for i in range(n)),
                            "magenta": sum(col.magenta[i] and col.valid[i] for i in range(n)),
                            "yellow": sum(col.yellow[i] and col.valid[i] for i in range(n)),
                            "bubble": None if col.bubble is None else sum(col.bubble),
                            "valid_bars": sum(col.valid), "sessions": len(col.sessions)}  # fmt: skip
        print("SRC", col.name, counts[col.name], flush=True)
        if not col.sessions:
            continue
        for stop, weekly, bubble, ek in [
            (st_, w, bu, e) for st_ in ("close_back", "far") for w in (False, True)
            for bu in ((False, True) if col.bubble is not None else (False,)) for e in "abc"
            if st_ == "close_back" or col.name in ("any", "range")
        ]:  # fmt: skip
            tag = f"zone|{col.name}|{stop}|{'wk' if weekly else 'nowk'}|{'bub' if bubble else 'nobub'}|{ek}"
            trades, sk = run_variant(c, col, weekly, bubble, ek, tag, stop)
            record(tag, {"family": "zone", "source": col.name, "stop": stop, "weekly": weekly, "bubble": bubble,
                         "exit": ek}, trades, sk,
                   lambda s, r, ek=ek, col=col, stop=stop: twin(c, col, ek, stop, s, r), col.sessions)  # fmt: skip

    # C) zone first touch (guide): the day's first touch of a zone, any colour; the zone is used
    # up by that touch whether or not it trades
    anyc = sources[0]
    for stop, weekly, ek in [(s_, w, e) for s_ in ("close_back", "far") for w in (False, True) for e in "abc"]:
        tag = f"first_touch|{stop}|{'wk' if weekly else 'nowk'}|{ek}"
        trades, sk = run_variant(c, anyc, weekly, False, ek, tag, stop, first_touch=True)
        record(tag, {"family": "first_touch", "source": "any", "stop": stop, "weekly": weekly, "bubble": False,
                     "exit": ek}, trades, sk,
               lambda s, r, ek=ek, stop=stop: twin(c, anyc, ek, stop, s, r), anyc.sessions)  # fmt: skip

    # A) candle range breakout and B) parrot green, intrabar stop / 1.7R target
    vw = session_vwap(bars, sess, vol1m)
    datr = {cal.session_date(e.bar_start_utc): float(e.payload["atr_pts"]) for e in res.events
            if e.event_type == "ladder" and e.payload["tf"] == "1d" and e.payload.get("atr_pts") is not None}  # fmt: skip
    for col in sources:
        if col.name in ("any", "price", "vol_tod", "flow_tod") or not col.sessions:
            continue
        for exc in (False, True):
            tag = f"candle_range|{col.name}|{'exceptions' if exc else 'no_exceptions'}"
            trades, sk = breakout_trades(c, col, "range", exc, False, vw, datr, tag)
            record(tag, {"family": "candle_range", "source": col.name, "exceptions": exc}, trades, sk,
                   lambda s, r: break_twin(c, s, r), col.sessions)  # fmt: skip
        for trend in (False, True):
            tag = f"parrot|{col.name}|{'trend_filter' if trend else 'no_filter'}"
            trades, sk = breakout_trades(c, col, "parrot", False, trend, vw, datr, tag)
            record(tag, {"family": "parrot", "source": col.name, "trend_filter": trend}, trades, sk,
                   lambda s, r: break_twin(c, s, r), col.sessions)  # fmt: skip

    # sanity days
    sanity = []
    for d in SANITY_DAYS:
        L = lad.get(d)
        info: dict[str, Any] = {"day": d.isoformat(), "in_data": d in ends, "ladder": None, "trades": {}}
        if L is not None:
            dbars = [bars[i] for i in range(len(bars)) if sess[i] == d]
            info["ladder"] = {"anchor": L.anchor, "zones": L.zones,
                              "day_high": max(b.high for b in dbars), "day_low": min(b.low for b in dbars),
                              "close": dbars[-1].close,
                              "weekly_pivot": next((wpiv[i] for i in range(len(bars)) if sess[i] == d), None)}  # fmt: skip
            for tag, tr in all_trades.items():
                if tag.split("|")[0] in ("any", "price", "range") and "|close_back|" in tag and tag.endswith(("|b", "|c")):
                    got = [t for t in tr if cal.session_date(t.entry_time) == d]
                    if got:
                        info["trades"][tag] = [{
                            "side": t.side, "entry_ist": t.entry_time.astimezone(IST).strftime("%H:%M"),
                            "entry": t.entry_px, "exit_ist": t.exit_time.astimezone(IST).strftime("%m-%d %H:%M"),
                            "exit": t.exit_px, "reason": t.exit_reason, "net": round(t.net_pts, 2),
                            "r": round(t.r_multiple or 0, 2), "zone": t.trade_id.split(":")[1].split("|")[0],
                        } for t in got]  # fmt: skip
        sanity.append(info)

    meta = {"sessions": len(days), "first": days[0].isoformat(), "last": days[-1].isoformat(),
            "ladder_sessions": len(lad), "gate": gate, "counts": counts, "exit_check": chk,
            "vol_sessions": sorted(d.isoformat() for d in sources[4].sessions),
            "flow_sessions": sorted({cal.session_date(t).isoformat() for t in flow1m}),
            "sets": a.sets, "seed": a.seed}  # fmt: skip
    (out / "results.json").write_text(json.dumps({"meta": meta, "rows": rows, "sanity": sanity}, default=str, indent=1))
    with (out / "trades.csv").open("w") as fh:
        fh.write("variant,side,signal_ist,entry_ist,entry,exit_ist,exit,reason,net_pts,r\n")
        for tag, tr in all_trades.items():
            for t in tr:
                fh.write(f"{tag},{t.side},{t.signal_bar_start.astimezone(IST):%Y-%m-%d %H:%M},"
                         f"{t.entry_time.astimezone(IST):%Y-%m-%d %H:%M},{t.entry_px:.2f},"
                         f"{t.exit_time.astimezone(IST):%Y-%m-%d %H:%M},{t.exit_px:.2f},{t.exit_reason},"
                         f"{t.net_pts:.2f},{t.r_multiple:.3f}\n")  # fmt: skip
    print(f"done {time.time() - t0:.0f}s -> {out}")


if __name__ == "__main__":
    main()

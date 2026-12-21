"""Ghost Map step 1b risk: the A7 confirmation score, the no-trade reasons (brief section 9 plus the
B-xx day rules), and `Book`: pending orders (stop B-09, next open, limit; OCO pairs), one position
(R-05), fills and exits on 1m bars, cost, and the day state (B-03 side, B-06 count and lock).

Fill rules (conservative): a buy stop fills at max(open, trigger), a buy limit at min(open,
trigger); on each 1m bar the stop is checked before the target, a bar opening through either fills
at its open, and the bar that fills an order checks only the stop. Exits decided at a chart bar's
close (X-03 close stop, R-09) fill at the next bar's open.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

BLUE, BLACK = 1, 2
NaN = float("nan")


def score(
    d: int, *, at_buy: bool, at_sell: bool, side: int, read: int, structure: int,
    cols3: list[int], trapped: int, pattern: bool, golden_in: bool,
) -> tuple[int, list[str]]:  # fmt: skip
    """A7: the items pointing the trade's way (c_oi and c_bb are Phase 2/3, not counted)."""
    items = []
    if (d > 0 and at_buy) or (d < 0 and at_sell):
        items.append("zone")
    if golden_in and side == d:
        items.append("golden")
    if read == d or structure == d:
        items.append("structure")
    if (BLUE if d > 0 else BLACK) in cols3 or trapped == d:
        items.append("inst")
    if pattern:
        items.append("pattern")
    return len(items), items


def col_strict(
    col: int, *, in_zone: bool, bf: float, lw: float, uw: float, r: float, zv: float,
    h_min: int, h_bf: float, h_wick: float, h_zv: float,
) -> int:  # fmt: skip
    """Phase 2 h1-h4: a BLUE / BLACK bar keeps its colour only when at least `h_min` of the hidden
    conditions hold (zone, body, the wick on its side, volume). Other colours pass through. Without
    volume (zv n/a, proxy bars) h4 cannot be judged, so at most the other three are asked for."""
    if h_min <= 0 or col not in (BLUE, BLACK):
        return col
    wick = lw if col == BLUE else uw
    n = in_zone + (bf >= h_bf) + (r > 0 and wick >= h_wick * r) + (zv == zv and zv >= h_zv)
    return col if n >= (h_min if zv == zv else min(h_min, 3)) else 0


def indicator_dir(
    c: float, vp: dict[str, Any] | None, bb: tuple[float, float, float] | None
) -> int:
    """P-02 ranking: yesterday's value area first, then the Bollinger mid; 0 = no opinion."""
    if vp is not None:
        if c > vp["vah"]:
            return 1
        if c < vp["val"]:
            return -1
    if bb is not None:
        return 1 if c > bb[1] else -1 if c < bb[1] else 0
    return 0


@dataclass(frozen=True)
class Facts:
    """The bar's state the no-trade rules read (directions: +1 / -1, 0 = none)."""

    phase: str
    locked_yellow: bool  # N-02
    mixed: bool  # N-04
    sweep: bool  # N-05
    structure: int  # N-06
    comp_area: bool  # N-07
    pattern: bool  # N-08
    day_side: int  # N-09
    in_window: bool  # N-10
    side: int  # golden side, N-13
    magnet: float  # B-02: (c - G) / ATR_D
    trades: int  # B-06
    locked: bool  # B-06
    busy: bool  # R-05: a position or an order is live
    comp: bool  # today in compression (P-05, in `need`)
    c06: bool  # C-06 cool-off
    stall: bool  # T-08 box holds
    c08_veto: int  # C-08: no chase this way
    touch3: int  # G-04: the gap line's direction at touch 3
    master: int  # C-05: a master doji ended a run this way


def reasons(
    d: int, kind: str, sc: int, need: int, risk_idx: float, f: Facts, *, golden_mode: str,
    magnet_on: bool, k_mag: float, one_side: bool, max_trades: int, require_pattern: bool,
    sl_max_idx: float, sl_max_opt: float, delta: float,
) -> list[str]:  # fmt: skip
    """Every true no-trade condition for a candidate (direction d, FADE or BREAK) as a string.
    N-12 (a bubble-only signal) cannot occur: no 1b setup is a bubble."""
    r = []
    if f.phase == "accumulation":
        r.append("N-01 accumulation")
    if f.locked_yellow:
        r.append("N-02 yellow lock")
    if sc < need:
        r.append(f"N-03 score {sc} < {need}")
    if f.mixed:
        r.append("N-04 mixed signals")
    if f.sweep:
        r.append("N-05 two blacks swept")
    if f.structure == -d:
        r.append("N-06 against structure")
    if f.comp_area:
        r.append("N-07 compression AREA")
    if require_pattern and not f.pattern:
        r.append("N-08 no pattern")
    if one_side and f.day_side not in (0, d):
        r.append("N-09 other side today")
    if not f.in_window:
        r.append("N-10 outside window")
    if risk_idx > sl_max_idx or risk_idx * delta > sl_max_opt:
        r.append(f"N-11 stop {risk_idx:.0f} too wide")
    if golden_mode == "veto" and f.side == -d:
        r.append("N-13 golden side")
    if magnet_on and abs(f.magnet) >= k_mag and (f.magnet > 0) == (d > 0):
        r.append("B-02 stretched from golden")
    if f.trades >= max_trades or f.locked:
        r.append("B-06 day done")
    if kind == "BREAK" and f.c06:
        r.append("C-06 unstructured")
    if kind == "BREAK" and f.stall:
        r.append("T-08 stall")
    if f.c08_veto == d:
        r.append("C-08 no chase")
    if f.touch3 == d:
        r.append("G-04 touch 3")
    if f.master == d:
        r.append("C-05 master doji")
    if f.busy:
        r.append("R-05 position or order live")
    return r


@dataclass(frozen=True)
class Sub:
    """A 1m bar inside the chart bar (the chart bar itself when there are none)."""

    end: datetime
    o: float
    h: float
    lo: float
    c: float
    start: datetime | None = None  # None: a 1m bar (end - 1 minute)


_M = timedelta(minutes=1)


def _t0(sb: Sub) -> datetime:
    return sb.start if sb.start is not None else sb.end - _M


class Book:
    def __init__(
        self, delta: float, cost_fixed: float, cost_per_min: float, tp1_opt: float | None,
        big_win_opt: float, big_win_r: float, max_risk: float = float("inf"),
    ) -> None:  # fmt: skip
        self.delta, self.cost_fixed, self.cost_per_min = delta, cost_fixed, cost_per_min
        self.max_risk = max_risk  # R-01 in index points, checked again at the fill price
        self.tp1_opt, self.big_opt, self.big_r = tp1_opt, big_win_opt, big_win_r
        self.pending: list[dict[str, Any]] = []
        self.pos: dict[str, Any] | None = None
        self.why_next: str | None = None
        self.new_day()

    def new_day(self) -> None:
        self.pending = []
        self.trades, self.side, self.opt, self.r = 0, 0, 0.0, 0.0

    @property
    def busy(self) -> bool:
        return self.pos is not None or bool(self.pending)

    @property
    def locked(self) -> bool:
        return self.opt >= self.big_opt or self.r >= self.big_r

    def place(self, orders: list[dict[str, Any]]) -> None:
        self.pending = [dict(o) for o in orders]

    def exit_next(self, why: str) -> None:
        if self.pos is not None:
            self.why_next = why

    def after_close(self, c: float) -> None:
        """X-03: a chart bar closing beyond the close stop exits at the next open."""
        p = self.pos
        if p is not None and p["close_stop"] is not None and p["d"] * (c - p["close_stop"]) < 0:
            self.why_next = "CLOSE_STOP"

    # ---- one chart bar --------------------------------------------------------------------------
    def step(self, subs: list[Sub], eod: datetime) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        why, self.why_next = self.why_next, None
        if why is not None and self.pos is not None:
            out.append(self._close(_t0(subs[0]), subs[0].o, why))
        start, fresh = 0, False
        if self.pending:
            k = self._fill(subs)
            if k is not None:
                start, fresh = k, True
        if self.pos is None:
            return out
        p = self.pos
        p["bars"] += 1
        d, stop, tgt = p["d"], p["stop"], p["target"]
        for j, sb in enumerate(subs[start:]):
            first = fresh and j == 0
            if not first and d * (sb.o - stop) <= 0:
                return [*out, self._close(_t0(sb), sb.o, "SL")]
            if d * ((sb.lo if d > 0 else sb.h) - stop) <= 0:
                return [*out, self._close(sb.end, stop, "SL")]
            p["last"] = [sb.end, sb.c]
            p["mfe"] = max(p["mfe"], d * ((sb.h if d > 0 else sb.lo) - p["entry"]))
            p["mae"] = max(p["mae"], -d * ((sb.lo if d > 0 else sb.h) - p["entry"]))
            if not first and d * (sb.o - tgt) >= 0:
                return [*out, self._close(_t0(sb), sb.o, "TARGET")]
            if not first and d * ((sb.h if d > 0 else sb.lo) - tgt) >= 0:
                return [*out, self._close(sb.end, tgt, "TARGET")]
            if sb.end >= eod:
                return [*out, self._close(sb.end, sb.c, "EOD")]
        return out

    def close_now(self, why: str) -> dict[str, Any]:
        """Close at the last 1m bar seen (a session ended without its 15:15 bar), so the overnight
        gap adds neither price nor minutes."""
        assert self.pos is not None
        end, px = self.pos.get("last") or [self.pos["t"], self.pos["entry"]]
        return self._close(end, px, why)

    def _fill(self, subs: list[Sub]) -> int | None:
        for k, sb in enumerate(subs):
            for o in self.pending:
                if o["until"] is not None and sb.end > o["until"]:
                    continue
                d, trig, kind = o["d"], o["trigger"], o["entry"]
                if kind == "next":
                    px = sb.o if k == 0 else None
                elif kind == "stop":
                    hit = sb.h >= trig if d > 0 else sb.lo <= trig
                    px = (max(sb.o, trig) if d > 0 else min(sb.o, trig)) if hit else None
                else:
                    hit = sb.lo <= trig if d > 0 else sb.h >= trig
                    px = (min(sb.o, trig) if d > 0 else max(sb.o, trig)) if hit else None
                if px is None:
                    continue
                self.pending = []
                risk = d * (px - o["stop"])
                if risk <= 0 or risk > self.max_risk or d * (o["target"] - px) <= 0:
                    return None  # the fill price breaks R-01 / R-03 (a gap through the levels)
                tgt = o["target"]
                if self.tp1_opt is not None:
                    tp1 = px + d * self.tp1_opt / self.delta
                    tgt = tp1 if d * (tp1 - tgt) < 0 else tgt
                self.pos = {"setup": o["setup"], "sig": o["sig"], "d": d, "t": _t0(sb),
                            "entry": px, "stop": o["stop"], "target": tgt,
                            "close_stop": o["close_stop"], "score": o["score"],
                            "proxy": o["proxy"], "mfe": 0.0, "mae": 0.0, "bars": 0}  # fmt: skip
                self.trades += 1
                self.side = self.side or d
                return k
        keep = []
        for o in self.pending:
            if o["entry"] == "next":
                continue
            o["ttl"] -= 1
            if o["ttl"] > 0 and (o["until"] is None or subs[-1].end < o["until"]):
                keep.append(o)
        self.pending = keep
        return None

    def _close(self, t: datetime, px: float, reason: str) -> dict[str, Any]:
        p, self.pos = self.pos, None
        assert p is not None
        d = p["d"]
        gross = d * (px - p["entry"])
        minutes = max(0, round((t - p["t"]).total_seconds() / 60))
        cost = self.cost_fixed + self.cost_per_min * minutes
        net = gross - cost
        risk = d * (p["entry"] - p["stop"])
        self.opt += net * self.delta
        self.r += net / risk if risk > 0 else 0.0
        return {"setup": p["setup"], "sig": p["sig"], "d": d, "entry_t": p["t"],
                "entry": p["entry"], "exit_t": t, "exit": px, "reason": reason, "gross": gross,
                "cost": cost, "net": net, "risk": risk, "mfe": max(p["mfe"], gross),
                "mae": max(p["mae"], -gross), "bars": p["bars"], "minutes": minutes,
                "score": p["score"], "proxy": p["proxy"], "stop": p["stop"]}  # fmt: skip

    # ---- snapshot -------------------------------------------------------------------------------
    def state(self) -> dict[str, Any]:
        def enc(o: dict[str, Any]) -> dict[str, Any]:  # JSON-safe: datetimes as ISO, NaN as None
            if o.get("last") is not None:
                o = o | {"last": [o["last"][0].isoformat(), o["last"][1]]}
            return {k: v.isoformat() if isinstance(v, datetime)
                    else None if isinstance(v, float) and v != v else v
                    for k, v in o.items()}  # fmt: skip

        return {"pending": [enc(o) for o in self.pending],
                "pos": None if self.pos is None else enc(self.pos), "why": self.why_next,
                "day": [self.trades, self.side, self.opt, self.r]}  # fmt: skip

    def load(self, st: dict[str, Any]) -> None:
        def dec(o: dict[str, Any]) -> dict[str, Any]:
            o = dict(o)
            for k in ("until", "t"):
                if isinstance(o.get(k), str):
                    o[k] = datetime.fromisoformat(o[k])
            if o.get("last") is not None:
                o["last"] = [datetime.fromisoformat(o["last"][0]), o["last"][1]]
            if "trigger" in o and o["trigger"] is None:
                o["trigger"] = NaN
            return o

        self.pending = [dec(o) for o in st["pending"]]
        self.pos = None if st["pos"] is None else dec(st["pos"])
        self.why_next = st["why"]
        self.trades, self.side, self.opt, self.r = st["day"]

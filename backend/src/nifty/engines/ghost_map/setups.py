"""Ghost Map step 1b setups (GHOST_MAP_BUILD_BRIEF Part B section 7 and the signal rules of sections
3-6): each reads the closed bar's facts (`Ctx`, built by core) and proposes candidate orders
(`Cand`) with entry, stop and target on the index. Core gates them (score, no-trade reasons, risk)
and places at most one. Levels are the brief's; where it leaves a choice the docstring of the
setup says what was chosen.
"""

from collections import deque
from collections.abc import Callable
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from nifty.engines.ghost_map.gaps import GapHit
from nifty.engines.ghost_map.params import GhostParams
from nifty.engines.gti.codes import HAMMER, STRONG_DOJI
from nifty.engines.gti.flow import Hit
from nifty.engines.gti.patterns import Mark, MWFound

NaN = float("nan")
BLUE, BLACK = 1, 2
Zone = tuple[float, float]  # (bottom, top)
Add = Callable[..., None]
Lvl = Callable[[float], float]


def next_up(p: float, zones: list[Zone], eps: float) -> float:
    above = [b for b, _ in zones if b > p + eps]
    return min(above) if above else NaN


def next_down(p: float, zones: list[Zone], eps: float) -> float:
    below = [t for _, t in zones if t < p - eps]
    return max(below) if below else NaN


@dataclass(frozen=True)
class Ctx:
    n: int  # bar count (all sessions)
    t: datetime
    first: bool  # the session's first bar
    o: float
    h: float
    lo: float
    c: float
    atr: float
    eps: float
    col: int  # A3 colour (proxy when no ticks)
    read: int
    shape: str | None
    pin: int
    at_buy: bool
    at_sell: bool
    side: int  # golden side
    comp: dict[str, Any] | None  # today's compression {on, type, bot, top}
    zones: list[Zone]  # every zone of every timeframe
    buy_zones: list[Zone]  # today's daily demand zones (T-06 whale)
    cpr: Zone | None
    marks: list[Mark]  # T-01, T-02, T-09 on this bar
    found: list[MWFound]  # M / W found on this bar
    gaps: list[GapHit]
    leg_hi_prev: float  # the leg's high before this bar (G-06 top)
    prev_c: float
    sl_price: float  # last confirmed swing low / high
    sh_price: float
    supports: list[float]  # PDL, last swing low, CPR (C-09 near support)
    resists: list[float]  # PDH, last swing high, CPR (C-09 near resistance)
    dem: list[Zone]  # demand zones of every timeframe
    sup: list[Zone]  # supply zones of every timeframe
    win_end: datetime | None  # end of today's entry window
    stopped: dict[str, Any] | None  # a trade stopped out on this bar {d, h, l}
    tick: list[Hit] = field(default_factory=list)  # gti.flow hits (tick rules)
    # Phase 2
    flow2: list[Hit] = field(default_factory=list)  # lvt, st, be, se, cluster hits
    vp_prev: dict[str, Any] | None = None  # yesterday's {poc, val, vah}
    seg: dict[str, Any] | None = None  # a half-session finished on this bar {shape, low, high}
    bb: tuple[float, float, float] | None = None  # chart Bollinger (lower, mid, upper)
    rsi: float = NaN
    rsi_prev: float = NaN


@dataclass(frozen=True)
class Cand:
    setup: str
    d: int
    kind: str  # FADE | BREAK (P-05)
    entry: str  # stop | next | limit
    trigger: float  # NaN for next
    stop: float
    target: float
    close_stop: float | None = None
    oco: str | None = None
    until_window: bool = False  # lives to the window's end instead of stop_ttl bars
    need_plus: int = 0  # extra confirmations needed (T-04, I-02)
    ttl: int | None = None  # bars the stop order lives (None: stop_ttl)


class Setups:
    def __init__(self, p: GhostParams) -> None:
        self.p = p
        self.hist: deque[list[Any]] = deque(maxlen=30)  # [t iso, o, h, l, c, col]
        self.c09: dict[str, Any] | None = None
        self.c08: list[Any] | None = None  # [d, level, bars left]: C-08 no chase
        self.visit: dict[str, list[Any]] = {}  # C-11: side -> [count, max h, min l, fired]
        self.c12: list[Any] = [None, 0, None, 0]  # [swing low, bears, swing high, bulls]
        self.t13: list[Any] | None = None  # [bars since hammer, flag low, flag bars]
        self.g06: list[float] | None = None  # [top, armed (0/1)]
        self.g07: list[Any] | None = None  # [d, pre-gap close, bars left]
        self.x11: dict[str, Any] | None = None
        self.i03: list[Any] | None = None  # [d, stop, bars left]
        self.arm: dict[str, int] = {}  # Phase 2: lvt / st / cl+ / cl- -> bars left
        self.seg: dict[str, Any] | None = None  # the last finished half-session (S-09)

    def new_day(self) -> None:
        """Intraday sequences end with the session (B-05). Swing (C-12) and gap (G-06) state spans
        sessions, as the 1a swings and gap counts do."""
        self.hist.clear()
        self.c09 = self.c08 = self.t13 = self.g07 = self.x11 = self.i03 = None
        self.visit = {}
        self.arm = {}  # LVT / ST / cluster arming is intraday; S-09 halves may span sessions

    # ---- per bar ------------------------------------------------------------------------------
    def step(self, x: Ctx) -> list[Cand]:
        p = self.p
        out: list[Cand] = []

        def add(setup: str, d: int, kind: str, trig: float, stop: float, target: float,
                **kw: Any) -> None:  # fmt: skip
            if kw.get("entry", "stop") == "next" or d * (target - trig) > 0:
                out.append(Cand(setup, d, kind, kw.pop("entry", "stop"), trig, stop, target, **kw))

        def up(q: float) -> float:
            return next_up(q, x.zones, x.eps)

        def dn(q: float) -> float:
            return next_down(q, x.zones, x.eps)

        buf = p.sl_buf
        if x.first and x.comp and x.comp.get("on"):
            if p.use_x01 and x.side == 1 and x.col == BLUE:
                trig = x.h + p.x01_tick
                add("X-01", 1, "BREAK", trig, max(x.comp["bot"] - buf, trig - 25),
                    up(x.comp["top"]), until_window=True)  # fmt: skip
            if p.use_x02 and x.side == -1 and x.col == BLACK:
                trig = x.lo - p.x01_tick
                add("X-02", -1, "BREAK", trig, trig + 25, dn(trig), until_window=True)
        if p.use_x03 and not x.first:  # a session-open gap is not "a close through" a zone
            self._x03(x, add, up, dn)
        for m in x.marks:
            if m.rule == "T-09" and p.use_x05:
                trig = x.h if m.d > 0 else x.lo
                stop = x.lo - buf if m.d > 0 else x.h + buf
                add("X-05", m.d, "FADE", trig, stop, up(trig) if m.d > 0 else dn(trig))
            elif m.rule == "T-01" and p.use_t01:
                add("T-01", m.d, "FADE", x.lo if m.d < 0 else x.h, x.h if m.d < 0 else x.lo,
                    m.target)  # fmt: skip
            elif m.rule == "T-02" and p.use_t02:
                add("T-02", m.d, "FADE", x.lo if m.d < 0 else x.h,
                    x.h + buf if m.d < 0 else x.lo - buf, m.target)  # fmt: skip
        if p.use_x06:
            self._c09(x, add)
        if p.use_x09 and x.shape == HAMMER and x.cpr is not None and x.at_buy:
            if x.lo <= x.cpr[1] and x.h >= x.cpr[0]:
                add("X-09", 1, "FADE", x.h, x.lo - buf, up(x.h))
        if p.use_x11:
            self._x11(x, add, up, dn)
        if p.use_c05 and x.shape == STRONG_DOJI:
            oco = f"C-05:{x.t.isoformat()}"
            add("C-05", 1, "BREAK", x.h, x.lo, up(x.h), oco=oco)
            add("C-05", -1, "BREAK", x.lo, x.h, dn(x.lo), oco=oco)
        self._c08(x, add, up, dn)
        if p.use_c10:
            if x.c < x.o and x.pin == 1 and x.at_buy:
                add("C-10", 1, "FADE", x.h, x.lo - buf, up(x.h))
            elif x.c > x.o and x.pin == -1 and x.at_sell:
                add("C-10", -1, "FADE", x.lo, x.h + buf, dn(x.lo))
        self._c11(x, add, up, dn)
        self._c12(x, add, up, dn)
        for f in x.found:
            if f.fake:
                continue  # equal tops / bottoms: never traded (decision 3)
            if f.top and p.use_t03:
                top2 = f.pts[-2][1]
                add("T-03", -1, "FADE", f.neck, f.neck + 0.5 * (top2 - f.neck), dn(f.neck),
                    need_plus=1 if p.t04_on else 0)  # fmt: skip
            if not f.top:
                stop = f.neck - 0.5 * (f.neck - f.low)
                whale = bool(x.buy_zones) and f.low < min(b for b, _ in x.buy_zones)
                tgt = up(up(f.neck)) if whale else up(f.neck)  # T-06: whale, two zones
                if p.use_t05:
                    add("T-05", 1, "FADE", f.neck, stop, tgt)
                g = self.g06
                if p.use_g06 and g is not None and g[1] and g[0] - p.g06_hi <= f.low <= g[
                        0] - p.g06_lo:  # fmt: skip
                    add("G-06", 1, "FADE", f.neck, stop, up(f.neck))
        self._t13(x, add, up)
        self._gaps(x, add, dn)
        self._tick(x, add, up, dn)
        self._phase2(x, add, up, dn)
        self.hist.append([x.t.isoformat(), x.o, x.h, x.lo, x.c, x.col])
        return out

    # ---- setups with memory -------------------------------------------------------------------
    def _x03(self, x: Ctx, add: Add, up: Lvl, dn: Lvl) -> None:
        """X-03: a close through a zone edge (the previous close on the other side), golden side
        agreeing, a blue (black) bar on this or the previous bar: enter at the next open; stop =
        a close back through the zone's far edge, with an intrabar stop sl_buf beyond it."""
        cols = [x.col, self.hist[-1][5] if self.hist else 0]
        for b, t in x.zones:
            if x.side == 1 and BLUE in cols and x.prev_c <= t < x.c:
                add("X-03", 1, "BREAK", NaN, b - self.p.sl_buf, up(t), entry="next",
                    close_stop=b)  # fmt: skip
                return
            if x.side == -1 and BLACK in cols and x.prev_c >= b > x.c:
                add("X-03", -1, "BREAK", NaN, t + self.p.sl_buf, dn(b), entry="next",
                    close_stop=t)  # fmt: skip
                return

    def _c09(self, x: Ctx, add: Add) -> None:
        """C-09 / X-06: strong bar (bf >= money_bf, range >= c09_strong ATR), the next bar weak
        (range <= c09_weak of the strong one); within c09_bars bars a break of the weak bar in the
        strong bar's direction, near support (resistance), places the stop at its other end."""
        p, s = self.p, self.c09
        r = x.h - x.lo
        if s is not None:
            if s["w"] is None:
                s["w"] = [x.h, x.lo] if r <= p.c09_weak * s["r"] else None
                if s["w"] is None:
                    s = self.c09 = None
            else:
                s["left"] -= 1
                s["lo"], s["hi"] = min(s["lo"], x.lo), max(s["hi"], x.h)
                d = s["d"]
                broke = x.lo < s["w"][1] if d < 0 else x.h > s["w"][0]
                if broke:
                    self.c09 = None
                    ext = s["lo"] if d < 0 else s["hi"]
                    lv = ([*x.supports, *(e for z in x.dem for e in z)] if d < 0
                          else [*x.resists, *(e for z in x.sup for e in z)])  # fmt: skip
                    if any(abs(ext - v) <= p.c09_near_atr * x.atr for v in lv):
                        trig = s["w"][0] if d < 0 else s["w"][1]
                        stop = ext - p.sl_buf if d < 0 else ext + p.sl_buf
                        risk = abs(trig - stop)
                        if risk <= p.c09_sl_opt / p.delta:
                            tgt = trig - d * max(25 / p.delta, 2 * risk)
                            add("X-06", -d, "FADE", trig, stop, tgt)
                    return
                if s["left"] <= 0:
                    self.c09 = None
        if self.c09 is None and r > 0 and x.atr == x.atr:
            bf = abs(x.c - x.o) / r
            if bf >= p.money_bf and r >= p.c09_strong * x.atr:
                self.c09 = {"d": 1 if x.c > x.o else -1, "r": r, "w": None, "left": p.c09_bars,
                            "lo": x.lo, "hi": x.h}  # fmt: skip

    def _x11(self, x: Ctx, add: Add, up: Lvl, dn: Lvl) -> None:
        """X-11: after a trade is stopped out at bar f, within x11_bars bars a W (M for a short)
        and then a close beyond the stop-out bar's far end: stop order there; stop = the extreme
        since f, sl_buf beyond."""
        s = self.x11
        if x.stopped is not None:
            st = x.stopped
            self.x11 = {"d": st["d"], "h": st["h"], "l": st["l"], "lo": st["l"], "hi": st["h"],
                        "left": self.p.x11_bars, "w": False}  # fmt: skip
            return
        if s is None:
            return
        s["lo"], s["hi"], s["left"] = min(s["lo"], x.lo), max(s["hi"], x.h), s["left"] - 1
        d = s["d"]
        s["w"] = s["w"] or any(not f.fake and f.top == (d < 0) for f in x.found)
        if s["w"] and (x.c > s["h"] if d > 0 else x.c < s["l"]):
            self.x11 = None
            if d > 0:
                add("X-11", 1, "FADE", s["h"], s["lo"] - self.p.sl_buf, up(s["h"]))
            else:
                add("X-11", -1, "FADE", s["l"], s["hi"] + self.p.sl_buf, dn(s["l"]))
        elif s["left"] <= 0:
            self.x11 = None

    def _c08(self, x: Ctx, add: Add, up: Lvl, dn: Lvl) -> None:
        """C-08: a money candle (bf >= money_bf, range >= c08_atr ATR): a limit at its 50 % (E2;
        E1 and E3 are not placed: one order at a time), stop sl_buf beyond its far end; no chase
        beyond h - 0.1 range for c08_veto_bars bars."""
        p = self.p
        if self.c08 is not None:
            self.c08[2] -= 1
            if self.c08[2] <= 0:
                self.c08 = None
        r = x.h - x.lo
        if r <= 0 or x.atr != x.atr or abs(x.c - x.o) / r < p.money_bf or r < p.c08_atr * x.atr:
            return
        d = 1 if x.c > x.o else -1
        self.c08 = [d, x.h - 0.1 * r if d > 0 else x.lo + 0.1 * r, p.c08_veto_bars]
        if p.use_c08:
            e2 = x.o + 0.5 * (x.c - x.o)
            if d > 0:
                add("C-08", 1, "FADE", e2, x.lo - p.sl_buf, up(x.h), entry="limit")
            else:
                add("C-08", -1, "FADE", e2, x.h + p.sl_buf, dn(x.lo), entry="limit")

    def _c11(self, x: Ctx, add: Add, up: Lvl, dn: Lvl) -> None:
        """C-11: the third bar reading +1 in one visit of a buy zone: stop order at the visit's
        high, stop sl_buf under its low (mirror at a sell zone). Once per visit."""
        for side, inz, d in (("buy", x.at_buy, 1), ("sell", x.at_sell, -1)):
            if not inz:
                self.visit.pop(side, None)
                continue
            v = self.visit.setdefault(side, [0, x.h, x.lo, False])
            v[1], v[2] = max(v[1], x.h), min(v[2], x.lo)
            v[0] += x.read == d
            if self.p.use_c11 and v[0] >= 3 and not v[3]:
                v[3] = True
                if d > 0:
                    add("C-11", 1, "FADE", v[1], v[2] - self.p.sl_buf, up(v[1]))
                else:
                    add("C-11", -1, "FADE", v[2], v[1] + self.p.sl_buf, dn(v[2]))

    def _c12(self, x: Ctx, add: Add, up: Lvl, dn: Lvl) -> None:
        """C-12: in a leg up (closes above the last swing low), the 4th and 5th bearish bars
        (c < o, bf >= 0.3) since that swing low: stop order at the bar's high (the brief's "a
        later close above it within 3 bars", as a stop order living stop_ttl bars). Mirror in a
        leg down."""
        s = self.c12
        r = x.h - x.lo
        bf = abs(x.c - x.o) / r if r > 0 else 0.0
        for i, piv, d in ((0, x.sl_price, 1), (2, x.sh_price, -1)):
            if piv != piv or d * (x.c - piv) <= 0:
                s[i], s[i + 1] = None, 0
                continue
            if s[i] != piv:
                s[i], s[i + 1] = piv, 0
            if d * (x.o - x.c) > 0 and bf >= 0.3:
                s[i + 1] += 1
                if self.p.use_c12 and s[i + 1] in (4, 5):
                    if d > 0:
                        add("C-12", 1, "FADE", x.h, x.lo - self.p.sl_buf, up(x.h))
                    else:
                        add("C-12", -1, "FADE", x.lo, x.h + self.p.sl_buf, dn(x.lo))

    def _t13(self, x: Ctx, add: Add, up: Lvl) -> None:
        """T-13: after a hammer, the flag's low (the bars since the hammer, at least two) is swept
        (wick through by eps, close back above) within t13_bars bars: stop order at the sweep
        bar's high, stop sl_buf under its low."""
        s = self.t13
        if s is not None:
            s[0] += 1
            if s[2] >= 2 and x.lo <= s[1] - x.eps and x.c > s[1]:
                self.t13 = None
                if self.p.use_t13:
                    add("T-13", 1, "FADE", x.h, x.lo - self.p.sl_buf, up(x.h))
                return
            s[1], s[2] = x.lo if s[1] is None else min(s[1], x.lo), s[2] + 1
            if s[0] >= self.p.t13_bars:
                self.t13 = None
        if x.shape == HAMMER:
            self.t13 = [0, None, 0]

    def _gaps(self, x: Ctx, add: Add, dn: Lvl) -> None:
        """G-04 touch 4: stop order at the touch bar's far end against the line, stop sl_buf
        beyond its other end. G-06: gap-down 1 records the leg's top; gap-down 2 arms the box.
        G-07: gap 4 arms a trade back toward the close before that gap on the first read against
        it at a zone within g07_bars bars."""
        p = self.p
        g7 = self.g07
        if g7 is not None:
            d, tgt = g7[0], g7[1]
            at = x.at_sell if d < 0 else x.at_buy
            if x.read == d and at:
                self.g07 = None
                if p.use_g07:
                    trig = x.lo if d < 0 else x.h
                    add("G-07", d, "FADE", trig, x.h + p.sl_buf if d < 0 else x.lo - p.sl_buf,
                        tgt)  # fmt: skip
            else:
                g7[2] -= 1
                if g7[2] <= 0:
                    self.g07 = None
        for g in x.gaps:
            if g.kind == "touch" and g.extra.get("arm") and p.use_g04:
                if g.d > 0:
                    add("G-04", -1, "BREAK", x.lo, x.h + p.sl_buf, dn(x.lo))
                else:
                    add("G-04", 1, "BREAK", x.h, x.lo - p.sl_buf, next_up(x.h, x.zones, x.eps))
            if g.kind != "gap":
                continue
            cnt = g.extra.get("cnt")
            if g.d < 0 and cnt == 1:
                self.g06 = [x.leg_hi_prev, 0.0] if x.leg_hi_prev == x.leg_hi_prev else None
            elif g.d < 0 and cnt == 2 and self.g06 is not None:
                self.g06[1] = 1.0
            elif g.d > 0:
                self.g06 = None
            if cnt == 4:
                self.g07 = [-g.d, x.prev_c, p.g07_bars]

    def _tick(self, x: Ctx, add: Add, up: Lvl, dn: Lvl) -> None:
        """Tick rules (switches off by default). X-07 (I-02): when the yellow lock ends, OCO stop
        orders at the box's high and low, stop at the other side, target the next zone; the long
        needs one more confirmation (his 80 % short claim). X-08 (I-06): the fuel close above the
        black bodies enters at the next open, stop sl_buf under the lowest black bar of the last
        30. I-03 / I-04: trapped sellers (buyers), then the next blue (black) bar within i03_wait
        bars: stop order at its high (low), stop sl_buf beyond the trapping bar."""
        p = self.p
        s = self.i03
        if s is not None:
            if x.col == (BLUE if s[0] > 0 else BLACK):
                self.i03 = None
                trig = x.h if s[0] > 0 else x.lo
                add("I-03" if s[0] > 0 else "I-04", s[0], "FADE", trig, s[1],
                    up(trig) if s[0] > 0 else dn(trig))  # fmt: skip
            else:
                s[2] -= 1
                if s[2] <= 0:
                    self.i03 = None
        for h in x.tick:
            if h.kind == "lock" and p.use_x07:
                top, bot = h.extra["top"], h.extra["bot"]
                oco = f"X-07:{x.t.isoformat()}"
                add("X-07", 1, "BREAK", top, bot, up(top), oco=oco, need_plus=1)
                add("X-07", -1, "BREAK", bot, top, dn(bot), oco=oco)
            elif h.kind == "fuel" and p.use_x08:
                want = BLACK if h.side > 0 else BLUE
                bars = [b for b in self.hist if b[5] == want]
                if bars:
                    stop = (min(b[3] for b in bars) - p.sl_buf if h.side > 0
                            else max(b[2] for b in bars) + p.sl_buf)  # fmt: skip
                    tgt = up(x.c) if h.side > 0 else dn(x.c)
                    add("X-08", h.side, "FADE", NaN, stop, tgt, entry="next")
            elif h.kind == "trap" and p.use_i03:
                src = h.extra["from"].isoformat()
                bar = next((b for b in self.hist if b[0] == src), None)
                if bar is not None:
                    stop = bar[3] - p.sl_buf if h.side > 0 else bar[2] + p.sl_buf
                    self.i03 = [h.side, stop, p.i03_wait]

    def _phase2(self, x: Ctx, add: Add, up: Lvl, dn: Lvl) -> None:
        """Phase 2 (switches off by default). I-09: an LVT arms longs and an ST arms the st_dir
        side for arm_bars bars; a W (M) breakout then enters at its neck (a short needs one more,
        T-04). X-04: an LVT and a bull cluster armed, then a W (mirror: ST with st_dir -1, a bear
        cluster, an M). I-10: a buying end places a sell stop at its low for be_bars bars, stop
        sl_buf over its high (selling end mirrors). S-09: two finished half-sessions shaped b and P
        (either order) place OCO stops at their joint range; the leg against the order's bias
        (b then P = +1) needs one more. IR-02: a touch of yesterday's VAL or POC with the low at
        the lower band and RSI under rsi_lo and rising: stop at the high (mirror at VAH)."""
        p, a = self.p, self.arm
        for k in list(a):
            a[k] -= 1
            if a[k] <= 0:
                del a[k]
        for h in x.flow2:
            if h.kind == "lvt":
                a["lvt"] = p.arm_bars
            elif h.kind == "st":
                a["st"] = p.arm_bars
            elif h.kind == "cluster" and h.side:
                a["cl+" if h.side > 0 else "cl-"] = p.arm_bars
            elif h.kind in ("be", "se") and p.use_i10:
                d = h.side
                trig = x.lo if d < 0 else x.h
                stop = x.h + p.sl_buf if d < 0 else x.lo - p.sl_buf
                add("I-10", d, "FADE", trig, stop, dn(trig) if d < 0 else up(trig), ttl=p.be_bars)
        for f in x.found:
            if f.fake:
                continue
            if f.top:
                stop, tgt = f.neck + 0.5 * (f.pts[-2][1] - f.neck), dn(f.neck)
                st_short = "st" in a and p.st_dir == -1
                if p.use_i09 and st_short:
                    add("I-09", -1, "FADE", f.neck, stop, tgt, need_plus=1)
                if p.use_x04 and st_short and "cl-" in a:
                    add("X-04", -1, "FADE", f.neck, stop, tgt, need_plus=1)
            else:
                stop, tgt = f.neck - 0.5 * (f.neck - f.low), up(f.neck)
                arm_long = "lvt" in a or ("st" in a and p.st_dir == 1)
                if p.use_i09 and arm_long:
                    add("I-09", 1, "FADE", f.neck, stop, tgt)
                if p.use_x04 and "lvt" in a and "cl+" in a:
                    add("X-04", 1, "FADE", f.neck, stop, tgt)
        if x.seg is not None:
            prev, self.seg = self.seg, x.seg
            pair = {prev["shape"], x.seg["shape"]} if prev else set()
            if p.use_s09 and prev is not None and pair == {"b", "P"}:
                lo, hi = min(prev["low"], x.seg["low"]), max(prev["high"], x.seg["high"])
                bias = 1 if prev["shape"] == "b" else -1
                oco = f"S-09:{x.t.isoformat()}"
                add("S-09", 1, "BREAK", hi, lo, up(hi), oco=oco, need_plus=int(bias < 0))
                add("S-09", -1, "BREAK", lo, hi, dn(lo), oco=oco, need_plus=int(bias > 0))
        vp, bb = x.vp_prev, x.bb
        if p.use_ir02 and vp is not None and bb is not None and x.rsi == x.rsi:
            tol = p.touch_atr * x.atr if x.atr == x.atr else 0.0

            def near(lv: float) -> bool:
                return x.lo - tol <= lv <= x.h + tol

            if (near(vp["val"]) or near(vp["poc"])) and x.lo <= bb[0] and x.rsi < p.rsi_lo \
                    and x.rsi > x.rsi_prev:  # fmt: skip
                add("IR-02", 1, "FADE", x.h, x.lo - p.sl_buf, up(x.h))
            elif (near(vp["vah"]) or near(vp["poc"])) and x.h >= bb[2] and x.rsi > p.rsi_hi \
                    and x.rsi < x.rsi_prev:  # fmt: skip
                add("IR-02", -1, "FADE", x.lo, x.h + p.sl_buf, dn(x.lo))

    # ---- snapshot -----------------------------------------------------------------------------
    def state(self) -> dict[str, Any]:
        return deepcopy({"hist": [list(b) for b in self.hist], "c09": self.c09,
                         "c08": self.c08, "visit": self.visit, "c12": self.c12, "t13": self.t13,
                         "g06": self.g06, "g07": self.g07, "x11": self.x11,
                         "i03": self.i03, "arm": self.arm, "seg": self.seg})  # fmt: skip

    def load(self, st: dict[str, Any]) -> None:
        self.hist = deque((list(b) for b in st["hist"]), maxlen=30)
        for k in ("c09", "c08", "visit", "c12", "t13", "g06", "g07", "x11", "i03"):
            setattr(self, k, deepcopy(st[k]))
        self.arm, self.seg = deepcopy(st.get("arm", {})), deepcopy(st.get("seg"))

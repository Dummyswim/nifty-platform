"""GTI institutional-candle detectors (GTI_EXECUTION_FORMULAS I-02..I-12), display marks only.

Each detector sees every chart bar (`Fb`), in order, and returns `Hit`s on the bar whose close
makes them known; a bar without futures flow comes with col 0 and NaN z, so only price rules use
it. `col` is the GTI colour (`zone_reader.rules.base_color`: 1 blue, 2 black / magenta, 3 yellow,
0 none). Thresholds are the formula document's [G]/[I] values,
passed in by the caller. `reset()` starts a session; `state()` / `load()` restore mid-stream.
"""

from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, NamedTuple

import nifty.engines.pinekit as pk

BLUE, BLACK, YELLOW = 1, 2, 3


class Fb(NamedTuple):
    t: datetime
    o: float
    h: float
    lo: float
    c: float
    col: int
    zd: float
    zv: float


@dataclass
class Hit:
    kind: str
    side: int  # +1 bullish, -1 bearish, 0 neutral
    p: float  # where to draw it
    t0: datetime  # the bar it belongs to
    extra: dict[str, Any] = field(default_factory=dict)


def _t(s: str | None) -> datetime | None:
    return None if s is None else datetime.fromisoformat(s)


def _s(t: datetime | None) -> str | None:
    return None if t is None else t.isoformat()


class YellowLock:
    """I-02: a yellow bar locks trading for `lock_min` minutes; the box over the lock is then
    traded on its first break (OCO stops at its high and low). A yellow during the lock is ignored;
    one after the box is complete starts a new lock."""

    def __init__(self, lock_min: int) -> None:
        self.lock = timedelta(minutes=lock_min)
        self.reset()

    def reset(self) -> None:
        self.t0: datetime | None = None
        self.t1: datetime | None = None
        self.top = self.bot = 0.0
        self.phase = ""  # "" | "lock" | "armed"

    def step(self, b: Fb) -> list[Hit]:
        out: list[Hit] = []
        if self.phase == "lock" and self.t0 is not None and b.t >= self.t0 + self.lock:
            out.append(Hit("lock", 0, self.top, self.t0,
                           {"t1": self.t1, "top": self.top, "bot": self.bot}))  # fmt: skip
            self.phase = "armed"
        if self.phase == "lock":
            self.top, self.bot, self.t1 = max(self.top, b.h), min(self.bot, b.lo), b.t
            return out
        if self.phase == "armed":
            up, dn = b.h > self.top, b.lo < self.bot
            if up or dn:
                side = 0 if up and dn else (1 if up else -1)
                out.append(Hit("lock_break", side, b.h if side > 0 else b.lo if side < 0 else b.c,
                               b.t))  # fmt: skip
                self.phase = ""
        if b.col == YELLOW and self.phase != "lock":
            self.t0, self.t1, self.top, self.bot, self.phase = b.t, b.t, b.h, b.lo, "lock"
        return out

    def state(self) -> dict[str, Any]:
        return {"t0": _s(self.t0), "t1": _s(self.t1), "top": self.top, "bot": self.bot,
                "phase": self.phase}  # fmt: skip

    def load(self, st: dict[str, Any]) -> None:
        self.t0, self.t1 = _t(st["t0"]), _t(st["t1"])
        self.top, self.bot, self.phase = st["top"], st["bot"], st["phase"]


class Trap:
    """I-03 / I-04: a black bar at a buy zone whose low holds (within eps) for the next n bars
    traps sellers (+1); a blue bar at a sell zone whose high holds traps buyers (-1)."""

    def __init__(self, n: int, eps_atr: float) -> None:
        self.n, self.eps_atr = n, eps_atr
        self.reset()

    def reset(self) -> None:
        self.pending: list[list[Any]] = []  # [side, t_b, level, bars left]

    def step(self, b: Fb, side: str | None, atr: float) -> list[Hit]:
        out: list[Hit] = []
        keep = []
        for d, tb, lvl, left in self.pending:
            if (d > 0 and b.lo < lvl) or (d < 0 and b.h > lvl):
                continue
            if left == 1:
                out.append(Hit("trap", d, b.lo if d > 0 else b.h, b.t, {"from": tb}))
            else:
                keep.append([d, tb, lvl, left - 1])
        self.pending = keep
        eps = self.eps_atr * atr if atr == atr else 0.0
        if b.col == BLACK and side == "buy":
            self.pending.append([1, b.t, b.lo - eps, self.n])
        elif b.col == BLUE and side == "sell":
            self.pending.append([-1, b.t, b.h + eps, self.n])
        return out

    def state(self) -> dict[str, Any]:
        return {"p": [[d, _s(t), lvl, left] for d, t, lvl, left in self.pending]}

    def load(self, st: dict[str, Any]) -> None:
        self.pending = [[d, _t(t), lvl, left] for d, t, lvl, left in st["p"]]


class Fuel:
    """I-05 / I-06: count black bars in the current visit of a buy zone (fuel for longs); once
    there are n, the first close above the highest black body top fires (+1). Mirror: blue bars
    in a sell zone, a close below the lowest blue body bottom (-1). A new visit resets its side."""

    def __init__(self, n: int) -> None:
        self.n = n
        self.reset()

    def reset(self) -> None:
        self.prev: str | None = None
        self.sides: dict[str, list[Any]] = {}  # "buy"/"sell" -> [count, level, fired]

    def step(self, b: Fb, side: str | None) -> list[Hit]:
        out: list[Hit] = []
        if side is not None and side != self.prev:
            self.sides[side] = [0, None, False]
        self.prev = side
        top, bot = max(b.o, b.c), min(b.o, b.c)
        for zs, (cnt, lvl, fired) in list(self.sides.items()):
            if fired or cnt < self.n or lvl is None:
                continue
            if (zs == "buy" and b.c > lvl) or (zs == "sell" and b.c < lvl):
                d = 1 if zs == "buy" else -1
                out.append(Hit("fuel", d, b.h if d > 0 else b.lo, b.t, {"level": lvl, "n": cnt}))
                self.sides[zs][2] = True
        want = BLACK if side == "buy" else BLUE if side == "sell" else None
        if side is not None and b.col == want and not self.sides[side][2]:
            st = self.sides[side]
            st[0] += 1
            edge = top if side == "buy" else bot
            st[1] = edge if st[1] is None else (max if side == "buy" else min)(st[1], edge)
            d = 1 if side == "buy" else -1
            out.append(Hit("fuel_n", d, b.lo if d > 0 else b.h, b.t, {"n": st[0]}))
        return out

    def state(self) -> dict[str, Any]:
        return {"prev": self.prev, "sides": {k: list(v) for k, v in self.sides.items()}}

    def load(self, st: dict[str, Any]) -> None:
        self.prev, self.sides = st["prev"], {k: list(v) for k, v in st["sides"].items()}


class Retest:
    """I-09: a level is retested when price has been at least `retest_atr`·ATR away from it and now
    comes within `touch_atr`·ATR. LVT (+1): a quiet retest of support (zv <= lvt_zv, close at or
    above it). ST: a quiet test of supply (zv <= lvt_zv, |zd| < st_zd), from below a level or on
    the first such bar of a sell-zone visit. Levels: fixed (the day's zone edges) and added ones
    (today's blue / black highs and lows, swings), the newest `max_levels` kept."""

    def __init__(self, retest_atr: float, touch_atr: float, lvt_zv: float, st_zd: float,
                 max_levels: int = 40) -> None:  # fmt: skip
        self.retest_atr, self.touch_atr = retest_atr, touch_atr
        self.lvt_zv, self.st_zd, self.max_levels = lvt_zv, st_zd, max_levels
        self.fixed: list[list[Any]] = []
        self.reset()

    def reset(self) -> None:
        self.levels: deque[list[Any]] = deque(maxlen=self.max_levels)  # [price, away up, away dn]
        self.in_sell, self.st_done = False, False

    def set_fixed(self, prices: list[float]) -> None:
        self.fixed = [[p, False, False] for p in prices]

    def add_level(self, p: float) -> None:
        self.levels.append([p, False, False])

    def step(self, b: Fb, atr: float, at_sell: bool) -> list[Hit]:
        out: list[Hit] = []
        if atr != atr:
            return out
        tol, far = self.touch_atr * atr, self.retest_atr * atr
        quiet = b.zv == b.zv and b.zv <= self.lvt_zv
        calm = b.zd == b.zd and abs(b.zd) < self.st_zd
        lvt: list[float] = []
        st: list[float] = []
        for lv in [*self.fixed, *self.levels]:
            p = lv[0]
            if b.lo - tol <= p <= b.h + tol:
                if lv[1] and quiet and b.c >= p:
                    lvt.append(p)
                if lv[2] and quiet and calm:
                    st.append(p)
                lv[1] = lv[2] = False
            else:
                lv[1] = lv[1] or b.lo >= p + far
                lv[2] = lv[2] or b.h <= p - far
        if lvt:
            out.append(Hit("lvt", 1, min(lvt, key=lambda x: abs(x - b.c)), b.t))
        if at_sell and not self.in_sell:
            self.st_done = False
        self.in_sell = at_sell
        if st:
            out.append(Hit("st", 0, min(st, key=lambda x: abs(x - b.c)), b.t))
        elif at_sell and not self.st_done and quiet and calm:
            out.append(Hit("st", 0, b.h, b.t, {"zone": True}))
            self.st_done = True
        return out

    def state(self) -> dict[str, Any]:
        return {"fixed": [list(x) for x in self.fixed], "lv": [list(x) for x in self.levels],
                "in": self.in_sell, "done": self.st_done}  # fmt: skip

    def load(self, st: dict[str, Any]) -> None:
        self.fixed = [list(x) for x in st["fixed"]]
        self.levels = deque((list(x) for x in st["lv"]), maxlen=self.max_levels)
        self.in_sell, self.st_done = st["in"], st["done"]


class EndOfLeg:
    """I-10: Buying End (-1) in an up leg (close above the last confirmed swing low) on a bar making
    a `look`-bar high, with delta z below the last swing high's by more than `div`, or a climax
    (zv >= k) with an upper wick >= `wick`·range. Selling End (+1) mirrors it. Also reports each
    confirmed swing (pivots swing_len/swing_len, known swing_len bars late)."""

    def __init__(self, swing_len: int, look: int, div: float, wick: float, k: float) -> None:
        self.n, self.look, self.div, self.wick, self.k = swing_len, look, div, wick, k
        self.reset()

    def reset(self) -> None:
        self.ph, self.pl = pk.PivotHigh(self.n, self.n), pk.PivotLow(self.n, self.n)
        self.zds: deque[float] = deque(maxlen=2 * self.n + 1)
        self.hs: deque[float] = deque(maxlen=self.look)
        self.ls: deque[float] = deque(maxlen=self.look)
        self.sh: list[float] | None = None  # [price, zd]
        self.sl: list[float] | None = None

    def step(self, b: Fb) -> list[Hit]:
        out: list[Hit] = []
        self.zds.append(b.zd)
        hi, lo = self.ph.update(b.h), self.pl.update(b.lo)
        if hi == hi:
            self.sh = [hi, self.zds[self.n]]
            out.append(Hit("swing_hi", 0, hi, b.t))
        if lo == lo:
            self.sl = [lo, self.zds[self.n]]
            out.append(Hit("swing_lo", 0, lo, b.t))
        r, top, bot = b.h - b.lo, max(b.o, b.c), min(b.o, b.c)
        climax = b.zv == b.zv and b.zv >= self.k and r > 0
        full = len(self.hs) == self.look
        if full and self.sl is not None and b.c > self.sl[0] and b.h >= max(self.hs):
            div = self.sh is not None and _lt(b.zd, self.sh[1] - self.div)
            if div or (climax and b.h - top >= self.wick * r):
                out.append(Hit("be", -1, b.h, b.t))
        if full and self.sh is not None and b.c < self.sh[0] and b.lo <= min(self.ls):
            div = self.sl is not None and _lt(self.sl[1] + self.div, b.zd)
            if div or (climax and bot - b.lo >= self.wick * r):
                out.append(Hit("se", 1, b.lo, b.t))
        self.hs.append(b.h)
        self.ls.append(b.lo)
        return out

    def state(self) -> dict[str, Any]:
        return {"ph": self.ph.state(), "pl": self.pl.state(), "zds": pk.enc(self.zds),
                "hs": list(self.hs), "ls": list(self.ls),
                "sh": None if self.sh is None else pk.enc(self.sh),
                "sl": None if self.sl is None else pk.enc(self.sl)}  # fmt: skip

    def load(self, st: dict[str, Any]) -> None:
        self.reset()
        self.ph.load(st["ph"])
        self.pl.load(st["pl"])
        self.zds.extend(pk.dec(st["zds"]))
        self.hs.extend(st["hs"])
        self.ls.extend(st["ls"])
        self.sh = None if st["sh"] is None else pk.dec(st["sh"])
        self.sl = None if st["sl"] is None else pk.dec(st["sl"])


def _lt(a: float, b: float) -> bool:
    return a == a and b == b and a < b


class BubbleCheck:
    """I-07 / I-08: a bubble is valid when bar i-1, i or i+1 has the institutional colour of its
    side (blue for buying, black for selling), so it may be decided one bar late. The session net
    sums the bands of valid buy bubbles minus valid sell bubbles; bias = its sign when
    |net| >= bias_min, else 0."""

    def __init__(self, bias_min: int) -> None:
        self.bias_min = bias_min
        self.reset()

    def reset(self) -> None:
        self.prev_col: int | None = None
        self.pending: list[Any] | None = None  # [t, side, tier, p]
        self.net = 0

    @property
    def bias(self) -> int:
        return (1 if self.net > 0 else -1) if abs(self.net) >= self.bias_min else 0

    def _hit(self, t: datetime, side: int, tier: int, p: float, valid: bool) -> Hit:
        if valid:
            self.net += side * tier
        return Hit("bubble_ok", side, p, t, {"valid": valid, "band": tier, "net": self.net})

    def step(self, b: Fb, tier: int, buying: bool) -> list[Hit]:
        out: list[Hit] = []
        if self.pending is not None:
            t, side, tr, p = self.pending
            out.append(self._hit(t, side, tr, p, b.col == (BLUE if side > 0 else BLACK)))
            self.pending = None
        if tier:
            side, want = (1, BLUE) if buying else (-1, BLACK)
            p = b.h if buying else b.lo
            if want in (self.prev_col, b.col):
                out.append(self._hit(b.t, side, tier, p, True))
            else:
                self.pending = [b.t, side, tier, p]
        self.prev_col = b.col
        return out

    def state(self) -> dict[str, Any]:
        pd = None if self.pending is None else [_s(self.pending[0]), *self.pending[1:]]
        return {"prev": self.prev_col, "pending": pd, "net": self.net}

    def load(self, st: dict[str, Any]) -> None:
        pd = st["pending"]
        self.pending = None if pd is None else [_t(pd[0]), *pd[1:]]
        self.prev_col, self.net = st["prev"], st["net"]


class Cluster:
    """I-11: two or more bars with a bull signal within the last `bars` flow bars, their closes
    spanning at most `span_atr`·ATR, are a bull cluster (+1); bear mirrors (-1); bull and bear
    together are mixed (0, sideways). One mark per kind per window."""

    def __init__(self, bars: int, span_atr: float) -> None:
        self.bars, self.span_atr = bars, span_atr
        self.reset()

    def reset(self) -> None:
        self.win: deque[tuple[bool, bool, float]] = deque(maxlen=self.bars)
        self.i = 0
        self.last: dict[str, int] = {}  # side -> bar index of its last mark

    def step(self, b: Fb, bull_n: int, bear_n: int, atr: float) -> list[Hit]:
        self.i += 1
        self.win.append((bull_n > 0, bear_n > 0, b.c))
        if not (bull_n or bear_n) or atr != atr:
            return []
        sig = [w for w in self.win if w[0] or w[1]]
        nb, nr = sum(w[0] for w in sig), sum(w[1] for w in sig)
        if max(w[2] for w in sig) - min(w[2] for w in sig) > self.span_atr * atr:
            return []
        side = 0 if nb and nr else 1 if nb >= 2 else -1 if nr >= 2 else None
        if side is None or self.i - self.last.get(str(side), -self.bars) < self.bars:
            return []
        self.last[str(side)] = self.i
        return [Hit("cluster", side, b.h if side >= 0 else b.lo, b.t)]

    def state(self) -> dict[str, Any]:
        return {"win": [list(w) for w in self.win], "i": self.i, "last": dict(self.last)}

    def load(self, st: dict[str, Any]) -> None:
        self.win = deque((tuple(w) for w in st["win"]), maxlen=self.bars)
        self.i, self.last = st["i"], dict(st["last"])


class TwoBlack:
    """I-12: after two black bars in a row, watch the next `bars` flow bars for the first of
    SWEEP (low below both by eps, close back above: avoid), RETRACE (close above both: buy dips,
    +1) and SELL_ON_RISE (high back in [low of the 2nd, mid of the 1st] with a bearish read, -1)."""

    def __init__(self, bars: int, eps_atr: float) -> None:
        self.bars, self.eps_atr = bars, eps_atr
        self.reset()

    def reset(self) -> None:
        self.prev: list[float] | None = None  # the previous bar if black: [h, l, mid]
        self.watch: list[float] | None = None  # [mid1, lo2, hi2, l_k2, left]

    def step(self, b: Fb, read: int, atr: float) -> list[Hit]:
        black = b.col == BLACK
        if black and self.prev is not None:
            h1, l1, m1 = self.prev
            self.watch = [m1, min(l1, b.lo), max(h1, b.h), b.lo, self.bars]
            self.prev = [b.h, b.lo, (b.h + b.lo) / 2]
            return []
        self.prev = [b.h, b.lo, (b.h + b.lo) / 2] if black else None
        if self.watch is None:
            return []
        m1, lo2, hi2, lk2, left = self.watch
        eps = self.eps_atr * atr if atr == atr else 0.0
        hit = None
        if b.lo < lo2 - eps and b.c > lo2:
            hit = Hit("two_black", 0, b.lo, b.t, {"branch": "sweep"})
        elif b.c > hi2:
            hit = Hit("two_black", 1, b.h, b.t, {"branch": "retrace"})
        elif lk2 <= b.h <= m1 and read == -1:
            hit = Hit("two_black", -1, b.h, b.t, {"branch": "sell_on_rise"})
        self.watch = None if hit is not None or left <= 1 else [m1, lo2, hi2, lk2, left - 1]
        return [] if hit is None else [hit]

    def state(self) -> dict[str, Any]:
        return {"prev": self.prev, "watch": self.watch}

    def load(self, st: dict[str, Any]) -> None:
        self.prev = None if st["prev"] is None else list(st["prev"])
        self.watch = None if st["watch"] is None else list(st["watch"])

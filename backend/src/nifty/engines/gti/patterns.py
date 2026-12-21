"""GTI candle patterns (Part B T-03, T-05, T-06): short patterns on k-bar pivots, known k bars
late, never spanning a session (call reset() at each new session).

M (T-03): swings low0, top1, neck, top2 within m_max_bars bars. Equal tops (|top2 - top1| <=
equal_atr ATR) are the fake M he warns about; a real M has a second swing at least m_ratio times
the first (small then big). Either counts on the first close below the neck within m_max_bars bars
of top2; a close above both tops drops it.

W (T-05): a pivot low L opens a series (attempt 1); later pivot lows within w_touch_atr ATR of L
are further attempts; a close below L - eps_atr ATR, or more than w_max_bars bars, ends it. On a
close above the neck (highest high since attempt 1): w_attempts attempts = W, two = fake W, one =
nothing. Shark (T-06): attempt 1 swept the lowest low of the shark_lookback bars before it.
Every threshold is PROVISIONAL.
"""

from dataclasses import dataclass
from typing import Any

import nifty.engines.pinekit as pk

NaN = pk.NaN
# is a high, bar index in the session, price, the bar's other end
Swing = tuple[bool, int, float, float]


@dataclass(frozen=True)
class MWFound:
    top: bool  # M, else W
    pts: tuple[tuple[str, float], ...]  # corners in time order, ending at (break bar, neck)
    neck: float
    ends: tuple[tuple[float, float], tuple[float, float]]  # (low, high) of the outer swing bars
    fake: bool
    shark: bool
    low: float  # W: the series low L; M: NaN


def _sw(s: list[Any]) -> Swing:
    return bool(s[0]), int(s[1]), float(s[2]), float(s[3])


class GtiMW:
    def __init__(
        self, k: int = 1, m_max_bars: int = 8, m_ratio: float = 1.5, equal_atr: float = 0.2,
        w_max_bars: int = 12, w_touch_atr: float = 0.15, w_attempts: int = 3,
        eps_atr: float = 0.05, shark_lookback: int = 20,
    ) -> None:  # fmt: skip
        self.k, self.m_max, self.ratio, self.equal = k, m_max_bars, m_ratio, equal_atr
        self.w_max, self.touch, self.w_n, self.eps = w_max_bars, w_touch_atr, w_attempts, eps_atr
        self.shark_n = shark_lookback
        self.reset()

    def reset(self) -> None:
        self._hi, self._lo = pk.PivotHigh(self.k, self.k), pk.PivotLow(self.k, self.k)
        self._t: list[str] = []
        self._h: list[float] = []
        self._l: list[float] = []
        self._c: list[float] = []
        self._sw: list[Swing] = []
        self._m: dict[str, Any] | None = None  # armed M
        self._m_done = -1  # bar of the top2 of the last M found
        self._w: dict[str, Any] | None = None  # open W series
        self.last_high = self.last_low = NaN

    # ---- per bar ----------------------------------------------------------------------------
    def step(self, t: str, o: float, h: float, lo: float, c: float, atr: float) -> list[MWFound]:
        self._t.append(t)
        self._h.append(h)
        self._l.append(lo)
        self._c.append(c)
        i, j = len(self._t) - 1, len(self._t) - 1 - self.k  # j: the bar the pivots speak about
        ph, pl = self._hi.update(h), self._lo.update(lo)
        if j >= 0 and atr == atr:
            if ph == ph:
                self.last_high = ph
                self._add_swing((True, j, ph, self._l[j]), atr)
            if pl == pl:
                self.last_low = pl
                self._add_swing((False, j, pl, self._h[j]), atr)
                self._w_attempt(j, pl, atr)
        return self._check(i, atr)

    def _add_swing(self, s: Swing, atr: float) -> None:
        """Alternating swings (of two highs in a row the higher stays); arms an M on a top."""
        last = self._sw[-1] if self._sw else None
        if last is not None and last[0] == s[0]:
            if not (s[2] > last[2] if s[0] else s[2] < last[2]):
                return
            self._sw[-1] = s
        else:
            self._sw.append(s)
            del self._sw[:-4]
        if not s[0]:
            return
        self._m = None
        if len(self._sw) < 4 or s[1] == self._m_done:
            return
        low0, top1, neck, top2 = self._sw[-4:]
        if top2[1] - low0[1] > self.m_max:
            return
        fake = abs(top2[2] - top1[2]) <= self.equal * atr
        if fake or top2[2] - neck[2] >= self.ratio * (top1[2] - low0[2]):
            self._m = {"sw": [list(x) for x in (low0, top1, neck, top2)], "fake": fake}

    def _w_attempt(self, j: int, p: float, atr: float) -> None:
        w = self._w
        if w is not None and abs(p - w["L"]) <= self.touch * atr:
            w["att"].append(j)
            return
        if w is not None and p > w["L"]:
            return  # a higher low: not an attempt
        prev = self._l[max(0, j - self.shark_n) : j]
        m = min(prev) if prev else NaN
        shark = m == m and p < m - self.eps * atr and self._c[j] > m
        self._w = {"L": p, "att": [j], "shark": shark}

    def _check(self, i: int, atr: float) -> list[MWFound]:
        out: list[MWFound] = []
        c, m = self._c[i], self._m
        if m is not None:
            low0, top1, neck, top2 = (_sw(x) for x in m["sw"])
            if c < neck[2]:
                self._m, self._m_done = None, top2[1]
                pts = tuple((self._t[s[1]], s[2]) for s in (low0, top1, neck, top2))
                out.append(MWFound(
                    True, (*pts, (self._t[i], neck[2])), neck[2],
                    ((top1[3], top1[2]), (top2[3], top2[2])), m["fake"], False, NaN,
                ))  # fmt: skip
            elif c > max(top1[2], top2[2]) or i > top2[1] + self.m_max:
                self._m = None
        w = self._w
        if w is not None and i > w["att"][-1]:
            a1 = w["att"][0]
            neck_px = max(self._h[a1:i])
            if i - a1 > self.w_max or c < w["L"] - self.eps * atr:
                self._w = None
            elif c > neck_px:
                self._w = None
                n = len(w["att"])
                if n >= 2:
                    out.append(self._w_found(w, i, neck_px, fake=n < self.w_n))
        return out

    def _w_found(self, w: dict[str, Any], i: int, neck: float, fake: bool) -> MWFound:
        att = w["att"]
        pts: list[tuple[str, float]] = []
        for a, b in zip(att, [*att[1:], None], strict=True):
            pts.append((self._t[a], self._l[a]))
            if b is not None:
                k = max(range(a, b), key=lambda x: self._h[x])
                pts.append((self._t[k], self._h[k]))
        pts.append((self._t[i], neck))
        ends = ((self._l[att[0]], self._h[att[0]]), (self._l[att[-1]], self._h[att[-1]]))
        return MWFound(False, tuple(pts), neck, ends, fake, bool(w["shark"]), float(w["L"]))

    # ---- snapshot ---------------------------------------------------------------------------
    def state(self) -> dict[str, Any]:
        return {
            "hi": self._hi.state(), "lo": self._lo.state(),
            "t": list(self._t), "h": list(self._h), "l": list(self._l), "c": list(self._c),
            "sw": [list(s) for s in self._sw], "m": self._m, "m_done": self._m_done,
            "w": self._w, "last": pk.enc([self.last_high, self.last_low]),
        }  # fmt: skip

    def load(self, st: dict[str, Any]) -> None:
        self._hi.load(st["hi"])
        self._lo.load(st["lo"])
        self._t, self._h, self._l, self._c = (list(st[x]) for x in ("t", "h", "l", "c"))
        self._sw = [_sw(s) for s in st["sw"]]
        self._m = None if st["m"] is None else dict(st["m"])
        self._m_done = st["m_done"]
        w = st["w"]
        self._w = None if w is None else {"L": w["L"], "att": list(w["att"]), "shark": w["shark"]}
        self.last_high, self.last_low = pk.dec(st["last"])

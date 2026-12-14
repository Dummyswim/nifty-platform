"""M (double top) and W (double bottom) on chart-bar swings (pure, plain floats).

A swing high (low) is a bar whose high (low) beats k bars on each side, so it is known k bars
late. M = two swing highs no more than tol ATR and max_bars bars apart, with a swing low at
least depth ATR under the lower of them in between. It counts once a bar closes below that low
(the neckline); a close above the tops, or max_bars bars after the second top, drops it. W is the
mirror. The second top of a drawn M never opens the next one (a triple top is one M, not two).
Thresholds are PROVISIONAL: nothing here has a tested edge.
"""

from collections import deque
from dataclasses import dataclass
from typing import Any

import nifty.engines.pinekit as pk

# is a high, bar start, price, the bar's other end, bar number in the session
Swing = tuple[bool, str, float, float, int]


def _swing(s: list[Any]) -> Swing:
    return bool(s[0]), str(s[1]), float(s[2]), float(s[3]), int(s[4])


def _range(s: Swing) -> tuple[float, float]:
    return (s[3], s[2]) if s[0] else (s[2], s[3])


@dataclass(frozen=True)
class Found:
    top: bool  # M (double top), else W
    pts: tuple[tuple[str, float], ...]  # the legs' corners in time order, ending at the break
    neck: float
    ends: tuple[tuple[float, float], tuple[float, float]]  # (low, high) of the two outer bars


class Patterns:
    def __init__(self, k: int, tol_atr: float, depth_atr: float, max_bars: int) -> None:
        self.k, self.tol, self.depth, self.max_bars = k, tol_atr, depth_atr, max_bars
        self.reset()

    def reset(self) -> None:
        """A new session: swings never span the overnight gap."""
        self._hi, self._lo = pk.PivotHigh(self.k, self.k), pk.PivotLow(self.k, self.k)
        self._win: deque[tuple[str, float, float, float]] = deque(maxlen=self.k + 1)  # t, h, l, c
        self._sw: list[Swing] = []
        self._pend: list[Swing] | None = None  # [the swing before,] first, middle, second
        self._done: Swing | None = None  # the second swing of the last pattern found
        self._n = 0

    def step(self, t: str, h: float, lo: float, c: float, atr: float) -> list[Found]:
        """One closed bar; the patterns its close completes (drawn late: see the module text)."""
        self._n += 1
        self._win.append((t, h, lo, c))
        found = self._break(t, c)
        ph, pl = self._hi.update(h), self._lo.update(lo)
        if len(self._win) <= self.k:
            return found
        t0, h0, lo0, _ = self._win[0]  # the bar the pivots speak about
        for s in ((True, t0, ph, lo0, self._n - self.k), (False, t0, pl, h0, self._n - self.k)):
            if s[2] == s[2] and self._add(s, atr):
                # the neckline may have gone while the second swing was waiting to be confirmed
                for tj, _, _, cj in list(self._win)[1:]:
                    found += self._break(tj, cj)
        return found

    def _add(self, s: Swing, atr: float) -> bool:
        """Keep swings alternating (of two highs in a row the higher stays). True = a candidate."""
        last = self._sw[-1] if self._sw else None
        if last is not None and last[0] == s[0]:
            if not (s[2] > last[2] if s[0] else s[2] < last[2]):
                return False
            self._sw[-1] = s
            if self._pend is not None and self._pend[-1] == last:
                self._pend = None  # its second top (bottom) was not the extreme after all
        else:
            self._sw.append(s)
            del self._sw[:-4]
        if atr != atr or len(self._sw) < 3:
            return False
        a, m, b = self._sw[-3:]
        gap = min(a[2], b[2]) - m[2] if b[0] else m[2] - max(a[2], b[2])
        if abs(b[2] - a[2]) > self.tol * atr or gap < self.depth * atr:
            return False
        if b[4] - a[4] > self.max_bars or a == self._done:
            return False
        lead = [x for x in self._sw[-4:-3] if a[4] - x[4] <= self.max_bars]
        self._pend = [*lead, a, m, b]
        return True

    def _break(self, t: str, c: float) -> list[Found]:
        p = self._pend
        if p is None:
            return []
        a, m, b = p[-3:]
        d = -1 if b[0] else 1  # M breaks down, W breaks up
        if d * (c - m[2]) > 0:
            self._pend, self._done = None, b
            pts = (*((s[1], s[2]) for s in p), (t, m[2]))
            return [Found(b[0], pts, m[2], (_range(a), _range(b)))]
        limit = max(a[2], b[2]) if b[0] else min(a[2], b[2])
        if d * (c - limit) < 0 or self._n > b[4] + self.max_bars:
            self._pend = None
        return []

    def state(self) -> dict[str, Any]:
        return {
            "hi": self._hi.state(),
            "lo": self._lo.state(),
            "win": [list(w) for w in self._win],
            "sw": [list(s) for s in self._sw],
            "pend": None if self._pend is None else [list(s) for s in self._pend],
            "done": None if self._done is None else list(self._done),
            "n": self._n,
        }

    def load(self, st: dict[str, Any]) -> None:
        self._hi.load(st["hi"])
        self._lo.load(st["lo"])
        self._win.clear()
        self._win.extend((w[0], w[1], w[2], w[3]) for w in st["win"])
        self._sw = [_swing(s) for s in st["sw"]]
        self._pend = None if st["pend"] is None else [_swing(s) for s in st["pend"]]
        self._done = None if st["done"] is None else _swing(st["done"])
        self._n = st["n"]

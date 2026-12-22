"""Ghost Map Phase 3 OI and IV helpers (brief T-10, T-11, A7 c_oi, S-07).

- `build_dir`: +1 a long build-up (OI up, price up), -1 a short build-up (OI up, price down),
  else 0.
- `OiWin`: build_dir over the last n bars of one session; a new session (a possible contract
  roll) or a bar without OI starts it again, so a roll never reads as a build-up.
- `PoleFlag`: a pole (>= pole_min bars closing the same way, range >= pole_atr * ATR) then a flag
  (<= flag_max bars, retracing <= retrace of the pole); a close beyond the flag in the pole's
  direction is a break, with the OI change from the pole's first bar to the break (NaN if missing).
  The bar that rejects a flag (too deep or too long) starts the next run.
- `IvRank`: today's opening ATM IV against the last `hist` sessions (tight = at or under the pct-th
  percentile); n/a before `min_n` sessions or without IV.
"""

import math
from collections import deque
from dataclasses import dataclass
from typing import Any

import nifty.engines.pinekit as pk

NaN = float("nan")


def _ok(x: float | None) -> bool:
    return x is not None and x == x


def build_dir(oi_now: float | None, oi_then: float | None, c_now: float, c_then: float) -> int:
    if not (_ok(oi_now) and _ok(oi_then) and _ok(c_now) and _ok(c_then)):
        return 0
    assert oi_now is not None and oi_then is not None
    if oi_now <= oi_then or c_now == c_then:
        return 0
    return 1 if c_now > c_then else -1


class OiWin:
    def __init__(self, n: int) -> None:
        self.n = n
        self.day: str | None = None
        self.win: deque[list[float]] = deque(maxlen=n + 1)  # [oi, close]

    def update(self, day: str, oi: float | None, c: float) -> int:
        if day != self.day or not _ok(oi):
            self.win.clear()
        self.day = day
        if not _ok(oi):
            return 0
        assert oi is not None
        self.win.append([oi, c])
        if len(self.win) <= self.n:
            return 0
        return build_dir(self.win[-1][0], self.win[0][0], self.win[-1][1], self.win[0][1])

    def state(self) -> dict[str, Any]:
        return {"day": self.day, "win": [list(x) for x in self.win]}

    def load(self, st: dict[str, Any]) -> None:
        self.day = st["day"]
        self.win = deque((list(x) for x in st["win"]), maxlen=self.n + 1)


@dataclass(frozen=True)
class FlagBreak:
    d: int
    t: str
    brk: float  # the breaking close
    flag_hi: float
    flag_lo: float
    risk_f: float  # |break - the flag's far extreme|
    doi: float  # OI(break) - OI(pole's first bar); NaN when either is missing


class PoleFlag:
    def __init__(self, pole_min: int = 3, pole_atr: float = 1.5, flag_max: int = 8,
                 retrace: float = 0.5) -> None:  # fmt: skip
        self.pole_min, self.pole_atr, self.flag_max, self.retrace = (
            pole_min, pole_atr, flag_max, retrace)  # fmt: skip
        self.day: str | None = None
        self.reset()

    def reset(self) -> None:
        self.prev_c = NaN
        self.run: list[float] | None = None  # [d, count, lo, hi, oi0]
        self.flag: list[float] | None = None  # [d, pole_lo, pole_hi, oi0, hi, lo, n]

    def _deep(self, f: list[float]) -> bool:
        d, plo, phi, _, hi, lo, n = f
        span = phi - plo
        back = (phi - lo) if d > 0 else (hi - plo)
        return n > self.flag_max or span <= 0 or back / span > self.retrace

    def step(self, day: str, t: str, o: float, h: float, lo: float, c: float, atr: float,
             oi: float | None) -> FlagBreak | None:  # fmt: skip
        if day != self.day:
            self.day = day
            self.reset()
        prev, self.prev_c = self.prev_c, c
        dirn = 0 if prev != prev else (c > prev) - (c < prev)
        f = self.flag
        if f is not None:
            d = int(f[0])
            if (d > 0 and c > f[4]) or (d < 0 and c < f[5]):
                doi = oi - f[3] if _ok(oi) and f[3] == f[3] else NaN  # type: ignore[operator]
                risk = c - f[5] if d > 0 else f[4] - c
                self.flag = self.run = None
                return FlagBreak(d, t, c, f[4], f[5], risk, doi)
            f[4], f[5], f[6] = max(f[4], h), min(f[5], lo), f[6] + 1
            if self._deep(f):
                self.flag, self.run = None, self._start(dirn, lo, h, oi)  # it may start a run
            return None
        r = self.run
        if r is not None and dirn == r[0]:
            r[1], r[2], r[3] = r[1] + 1, min(r[2], lo), max(r[3], h)
            return None
        if (
            r is not None
            and r[1] >= self.pole_min
            and atr == atr
            and r[3] - r[2] >= self.pole_atr * atr
        ):
            nf = [r[0], r[2], r[3], r[4], h, lo, 1.0]
            deep = self._deep(nf)
            self.flag, self.run = (None, self._start(dirn, lo, h, oi)) if deep else (nf, None)
            return None
        self.run = self._start(dirn, lo, h, oi)
        return None

    @staticmethod
    def _start(dirn: int, lo: float, h: float, oi: float | None) -> list[float] | None:
        return [float(dirn), 1.0, lo, h, oi if _ok(oi) else NaN] if dirn else None  # type: ignore[list-item]

    def state(self) -> dict[str, Any]:
        return {"day": self.day, "prev": pk.enc([self.prev_c]),
                "run": None if self.run is None else pk.enc(self.run),
                "flag": None if self.flag is None else pk.enc(self.flag)}  # fmt: skip

    def load(self, st: dict[str, Any]) -> None:
        self.day = st["day"]
        self.prev_c = pk.dec(st["prev"])[0]
        self.run = None if st["run"] is None else pk.dec(st["run"])
        self.flag = None if st["flag"] is None else pk.dec(st["flag"])


class IvRank:
    def __init__(self, hist: int = 60, min_n: int = 60, pct: float = 20.0) -> None:
        self.min_n, self.pct = min_n, pct
        self.hist: deque[float] = deque(maxlen=hist)

    def add(self, day_iv: float | None) -> bool | None:
        if not _ok(day_iv):
            return None
        assert day_iv is not None
        tight = None
        if len(self.hist) >= self.min_n:
            srt = sorted(self.hist)
            tight = day_iv <= srt[math.floor(self.pct / 100 * (len(srt) - 1))]
        self.hist.append(day_iv)
        return tight

    def state(self) -> dict[str, Any]:
        return {"hist": list(self.hist)}

    def load(self, st: dict[str, Any]) -> None:
        self.hist = deque(st["hist"], maxlen=self.hist.maxlen)

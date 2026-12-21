"""Ghost Map Phase 2 indicators.

- `value_area`: POC and the 70 % value area of a volume histogram (S-06).
- `Profile`: session and half-session volume profiles of the chart bars' hlc3 weighted by
  futures volume (a proxy: the index has no volume). A finished half-session gives its shape
  (S-09: P when the POC sits in the top third of its range, b in the bottom third, else D); a
  finished session gives POC / VAL / VAH, q = (VAH - VAL) / ATR_D and `tight` = q at or under the
  20th percentile of the last `hist` sessions (n/a before `min_sessions`). No volume: n/a, never a
  guessed profile; volume on fewer than `min_cover` of a half's (session's) bars: n/a too (a
  part-day profile would read too tight).
- `Bands`: Bollinger(20, 2) on chart closes (A7 c_bb, IR-02).
- `Bb15`: Bollinger on 15m buckets (S-08): `squeeze` when the band width ranks in its lowest
  `pct` % of the last `hist` buckets, `flat` when the mid barely moves (`flat_atr` ATR over
  `slope_bars`) and both bands were touched at least twice in the last `touch_bars` buckets.
  Buckets never span sessions (the key carries the session).
"""

import math
from collections import deque
from dataclasses import dataclass
from typing import Any

import nifty.engines.pinekit as pk

NaN = float("nan")


def value_area(bins: dict[int, float], frac: float = 0.7) -> tuple[int, int, int] | None:
    """(POC, VAL, VAH) bin indices: from the POC (ties: the lowest bin) add the larger neighbour
    (ties: the upper one; empty bins inside the range count as 0) until frac of the volume."""
    vol = {k: v for k, v in bins.items() if v > 0}
    if not vol:
        return None
    poc = max(sorted(vol), key=lambda k: vol[k])
    lo_k, hi_k = min(vol), max(vol)
    total, got = math.fsum(vol.values()), vol[poc]
    a = b = poc
    while got < frac * total and (a > lo_k or b < hi_k):
        up = vol.get(b + 1, 0.0) if b < hi_k else -1.0
        dn = vol.get(a - 1, 0.0) if a > lo_k else -1.0
        if up >= dn:
            b, got = b + 1, got + max(up, 0.0)
        else:
            a, got = a - 1, got + dn
    return poc, a, b


@dataclass
class ProfileOut:
    seg: dict[str, Any] | None = None  # a finished half-session: {shape, low, high, poc}
    sess: dict[str, Any] | None = None  # a finished session with volume: {poc, val, vah, q, tight}


class Profile:
    def __init__(self, bin_pts: float, hist: int = 60, min_sessions: int = 20,
                 pct: float = 20.0, min_cover: float = 0.9) -> None:  # fmt: skip
        self.bin, self.min_n, self.pct, self.min_cover = bin_pts, min_sessions, pct, min_cover
        self.hn, self.sn = [0, 0], [0, 0]  # [bars, bars with volume] of the half, the session
        self.hist: deque[float] = deque(maxlen=hist)
        self.key: list[Any] | None = None  # [day, half]
        self.sbins: dict[int, float] = {}
        self.hbins: dict[int, float] = {}
        self.hl: list[float] | None = None  # the half-session's [low, high]

    def _k(self, px: float) -> int:
        return math.floor(px / self.bin)

    def _seg(self) -> dict[str, Any]:
        va = value_area(self.hbins)
        if (
            va is None
            or self.hn[1] < self.min_cover * self.hn[0]
            or self.hl is None
            or self.hl[1] <= self.hl[0]
        ):
            return {"shape": None}
        lo, hi = self.hl
        poc = (va[0] + 0.5) * self.bin
        pos = (poc - lo) / (hi - lo)
        shape = "P" if pos >= 0.66 else "b" if pos <= 0.33 else "D"
        return {"shape": shape, "low": lo, "high": hi, "poc": poc}

    def _sess(self, atr_d: float) -> dict[str, Any] | None:
        va = value_area(self.sbins)
        if va is None or self.sn[1] < self.min_cover * self.sn[0]:
            return None
        poc, val, vah = (va[0] + 0.5) * self.bin, va[1] * self.bin, (va[2] + 1) * self.bin
        q = (vah - val) / atr_d if atr_d == atr_d and atr_d > 0 else NaN
        tight = None
        if q == q and len(self.hist) >= self.min_n:
            srt = sorted(self.hist)
            tight = q <= srt[math.floor(self.pct / 100 * (len(srt) - 1))]
        if q == q:
            self.hist.append(q)
        return {"poc": poc, "val": val, "vah": vah, "q": q, "tight": tight}

    def add(self, day: str, half: int, h: float, lo: float, c: float, vol: float | None,
            atr_d: float) -> ProfileOut:  # fmt: skip
        out = ProfileOut()
        if self.key is not None and [day, half] != self.key:
            out.seg = self._seg()
            self.hbins, self.hl, self.hn = {}, None, [0, 0]
            if day != self.key[0]:
                out.sess = self._sess(atr_d)
                self.sbins, self.sn = {}, [0, 0]
        self.key = [day, half]
        self.hl = [lo, h] if self.hl is None else [min(self.hl[0], lo), max(self.hl[1], h)]
        has = vol is not None and vol > 0
        self.hn = [self.hn[0] + 1, self.hn[1] + has]
        self.sn = [self.sn[0] + 1, self.sn[1] + has]
        if vol is not None and vol > 0:
            k = self._k((h + lo + c) / 3)
            self.sbins[k] = self.sbins.get(k, 0.0) + vol
            self.hbins[k] = self.hbins.get(k, 0.0) + vol
        return out

    def state(self) -> dict[str, Any]:
        return {"hist": list(self.hist), "key": self.key,
                "sb": {str(k): v for k, v in self.sbins.items()},
                "hb": {str(k): v for k, v in self.hbins.items()}, "hl": self.hl,
                "hn": self.hn, "sn": self.sn}  # fmt: skip

    def load(self, st: dict[str, Any]) -> None:
        self.hist = deque(st["hist"], maxlen=self.hist.maxlen)
        self.key = None if st["key"] is None else list(st["key"])
        self.sbins = {int(k): v for k, v in st["sb"].items()}
        self.hbins = {int(k): v for k, v in st["hb"].items()}
        self.hl = None if st["hl"] is None else list(st["hl"])
        self.hn, self.sn = list(st["hn"]), list(st["sn"])


class Bands:
    def __init__(self, length: int = 20, mult: float = 2.0) -> None:
        self.mult = mult
        self.sma, self.sd = pk.Sma(length), pk.Stdev(length)

    def update(self, c: float) -> tuple[float, float, float] | None:
        """(lower, mid, upper), None until full."""
        mid, sd = self.sma.update(c), self.sd.update(c)
        if mid != mid or sd != sd:
            return None
        return mid - self.mult * sd, mid, mid + self.mult * sd

    def state(self) -> dict[str, Any]:
        return {"sma": self.sma.state(), "sd": self.sd.state()}

    def load(self, st: dict[str, Any]) -> None:
        self.sma.load(st["sma"])
        self.sd.load(st["sd"])


class Bb15:
    def __init__(self, length: int, mult: float, hist: int, min_hist: int, pct: float,
                 slope_bars: int, flat_atr: float, touch_bars: int) -> None:  # fmt: skip
        self.bands = Bands(length, mult)
        self.min_hist, self.pct, self.flat_atr = min_hist, pct, flat_atr
        self.bbw: deque[float] = deque(maxlen=hist)
        self.mids: deque[float] = deque(maxlen=slope_bars + 1)
        self.touch: deque[list[bool]] = deque(maxlen=touch_bars)
        self.key: str | None = None
        self.bar: list[float] | None = None  # the bucket's [h, l, c, atr]
        self.state_: str | None = None

    @property
    def mode(self) -> str | None:
        """squeeze | flat | None, after the last finished bucket."""
        return self.state_

    def _close(self) -> None:
        assert self.bar is not None
        h, lo, c, atr = self.bar
        b = self.bands.update(c)
        if b is None:
            return
        low, mid, up = b
        w = (up - low) / mid if mid else NaN
        rank = NaN
        if w == w and len(self.bbw) >= self.min_hist:
            rank = 100 * sum(x < w for x in self.bbw) / len(self.bbw)
        if w == w:
            self.bbw.append(w)
        self.mids.append(mid)
        self.touch.append([h >= up, lo <= low])
        level = (
            len(self.mids) == self.mids.maxlen
            and atr == atr
            and (abs(self.mids[-1] - self.mids[0]) / (len(self.mids) - 1) <= self.flat_atr * atr)
        )
        touched = sum(t[0] for t in self.touch) >= 2 and sum(t[1] for t in self.touch) >= 2
        flat = level and touched
        self.state_ = "squeeze" if rank == rank and rank <= self.pct else "flat" if flat else None

    def update(self, key: str, h: float, lo: float, c: float, atr: float) -> str | None:
        """Feed a chart bar of bucket `key`; returns the state after the last finished bucket."""
        if self.key is not None and key != self.key:
            self._close()
            self.bar = None
        self.key = key
        b = self.bar
        self.bar = [h, lo, c, atr] if b is None else [max(b[0], h), min(b[1], lo), c, atr]
        return self.state_

    def state(self) -> dict[str, Any]:
        return {"bands": self.bands.state(), "bbw": list(self.bbw), "mids": list(self.mids),
                "touch": [list(t) for t in self.touch], "key": self.key,
                "bar": None if self.bar is None else pk.enc(self.bar),
                "st": self.state_}  # fmt: skip

    def load(self, st: dict[str, Any]) -> None:
        self.bands.load(st["bands"])
        self.bbw = deque(st["bbw"], maxlen=self.bbw.maxlen)
        self.mids = deque(st["mids"], maxlen=self.mids.maxlen)
        self.touch = deque((list(t) for t in st["touch"]), maxlen=self.touch.maxlen)
        self.key = st["key"]
        self.bar = None if st["bar"] is None else pk.dec(st["bar"])
        self.state_ = st["st"]

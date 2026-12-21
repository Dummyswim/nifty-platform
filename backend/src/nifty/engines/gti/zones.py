"""GTI zone helpers (A4, B-01, B-02, S-03): golden-line side and magnet distance, cross-timeframe
compression, next level up / down, and a daily + weekly ladder tracker for engines that need the
ladder without running pine.ladder_zones. Pure: plain floats, ISO day strings, no platform
imports. Thresholds are arguments; the engines own their defaults."""

import math
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from typing import Any, Literal

import nifty.engines.pinekit as pk
from nifty.engines.ladder.zones import ZoneAtr, zone_ladder

NaN = math.nan
Zones = dict[str, tuple[float, float]]
BUYZ = ("demand", "demand_target")
SELLZ = ("supply", "supply_target")
GoldenSrc = Literal["week_open", "fut_vwap_week", "vp_poc_week"]


def golden_side(c: float, g: float, eps: float) -> int:
    """B-01: +1 above the golden line by more than eps, -1 below it, else (or unknown) 0."""
    if g != g:
        return 0
    return 1 if c > g + eps else -1 if c < g - eps else 0


def magnet(c: float, g: float, atr_d: float) -> float:
    """B-02: distance from the golden line in daily ATRs (NaN when unknown)."""
    if g != g or atr_d != atr_d or atr_d <= 0:
        return NaN
    return (c - g) / atr_d


@dataclass(frozen=True)
class Overlap:
    buy_tf: str
    buy_zone: str
    sell_tf: str
    sell_zone: str
    bot: float
    top: float


def compression(sets: dict[str, Zones]) -> Overlap | None:
    """S-03: the cross-timeframe (buy zone of one timeframe, sell zone of another) pair with the
    largest overlap; None when no such pair overlaps."""
    best: Overlap | None = None
    for btf, bz in sets.items():
        for stf, sz in sets.items():
            if btf == stf:
                continue
            for b in BUYZ:
                for s in SELLZ:
                    lo, hi = max(bz[b][0], sz[s][0]), min(bz[b][1], sz[s][1])
                    if hi >= lo and (best is None or hi - lo > best.top - best.bot):
                        best = Overlap(btf, b, stf, s, lo, hi)
    return best


def compression_type(
    ov: Overlap, sets: dict[str, Zones], level_r: float = 0.25, zone_r: float = 1.0,
    area_span: float = 2.0, area_count: int = 3,
) -> Literal["level", "zone", "area"]:  # fmt: skip
    """S-05: r = overlap / mean width of the pair; AREA when the zones touching the overlap span
    more than area_span mean widths or number area_count or more; else LEVEL (r < level_r) or
    ZONE (r <= zone_r; wider overlaps also count as ZONE)."""
    b, s = sets[ov.buy_tf][ov.buy_zone], sets[ov.sell_tf][ov.sell_zone]
    w = ((b[1] - b[0]) + (s[1] - s[0])) / 2
    touching = [z for zs in sets.values() for z in zs.values() if z[0] <= ov.top and z[1] >= ov.bot]
    span = max(z[1] for z in touching) - min(z[0] for z in touching)
    if len(touching) >= area_count or (w > 0 and span > area_span * w):
        return "area"
    r = (ov.top - ov.bot) / w if w > 0 else 0.0
    return "level" if r < level_r else "zone"


def accumulation_gap(sets: dict[str, Zones], atr_d: float) -> float:
    """S-04 across timeframes: the smallest positive gap from a buy zone's top up to another
    timeframe's sell zone bottom, in daily ATRs (NaN when there is none or the ATR is unknown)."""
    if atr_d != atr_d or atr_d <= 0:
        return NaN
    gaps = [
        sz[s][0] - bz[b][1]
        for btf, bz in sets.items() for stf, sz in sets.items() if btf != stf
        for b in BUYZ for s in SELLZ if sz[s][0] > bz[b][1]
    ]  # fmt: skip
    return min(gaps) / atr_d if gaps else NaN


class WeekProfile:
    """A week's futures-volume VWAP and volume-profile POC of the index's hlc3 (a proxy)."""

    def __init__(self, bin_pts: float) -> None:
        self.bin = bin_pts
        self.reset()

    def reset(self) -> None:
        self.pv = self.vv = 0.0
        self.bins: dict[str, float] = {}

    def add(self, h: float, lo: float, c: float, vol: float | None) -> None:
        if vol is None or vol <= 0:
            return
        m = (h + lo + c) / 3
        self.pv += m * vol
        self.vv += vol
        k = str(math.floor(m / self.bin))
        self.bins[k] = self.bins.get(k, 0.0) + vol

    def vwap(self) -> float:
        return self.pv / self.vv if self.vv > 0 else NaN

    def poc(self) -> float:
        if not self.bins:
            return NaN
        k = max(sorted(self.bins, key=int), key=lambda x: self.bins[x])  # ties: the lowest bin
        return (int(k) + 0.5) * self.bin

    def state(self) -> dict[str, Any]:
        return {"pv": self.pv, "vv": self.vv, "bins": dict(self.bins)}

    def load(self, st: dict[str, Any]) -> None:
        self.pv, self.vv, self.bins = st["pv"], st["vv"], dict(st["bins"])


def next_up(levels: Iterable[float], px: float) -> float:
    return min((x for x in levels if x > px), default=NaN)


def next_down(levels: Iterable[float], px: float) -> float:
    return max((x for x in levels if x < px), default=NaN)


class ZoneTrack:
    """Daily and weekly ladder zones as pine.ladder_zones builds them (zones of a period from its
    open and the ATR of completed periods), plus the week's golden-line candidates. The first week
    seen may have been entered midway: it has no week open, VWAP or POC and does not feed the
    weekly ATR. VWAP / POC weigh the index's hlc3 by the given (futures) volume: a proxy."""

    def __init__(
        self, d_atr_len: int, d_slope: float, w_atr_len: int, w_slope: float,
        method: Literal["rma", "sma"], vp_bin_pts: float,
    ) -> None:  # fmt: skip
        self.d_slope, self.w_slope = d_slope, w_slope
        self.wp = WeekProfile(vp_bin_pts)
        self.datr = ZoneAtr(d_atr_len, method)
        self.watr = ZoneAtr(w_atr_len, method)
        self.day: str | None = None
        self.wk: list[int] | None = None
        self.whole = False
        self.d = [NaN] * 4  # today's o, h, l, c
        self.w = [NaN] * 4  # this week's o, h, l, c
        self.day_zones: Zones | None = None
        self.week_zones: Zones | None = None

    @property
    def atr_d(self) -> float:
        return float(self.datr.value)

    def step(self, day: str, o: float, h: float, lo: float, c: float, vol: float | None) -> None:
        if day != self.day:
            if self.day is not None:
                self.datr.update(self.d[1], self.d[2], self.d[3])
            self.day, self.d = day, [o, h, lo, c]
            a = self.datr.value
            self.day_zones = None if a != a else zone_ladder(o, a, self.d_slope)
            wk = list(date.fromisoformat(day).isocalendar()[:2])
            if wk != self.wk:
                if self.whole:
                    self.watr.update(self.w[1], self.w[2], self.w[3])
                self.whole = self.wk is not None
                self.wk, self.w = wk, [o, h, lo, c]
                self.wp.reset()
                a = self.watr.value
                self.week_zones = None if a != a else zone_ladder(o, a, self.w_slope)
        for x in (self.d, self.w):
            x[1], x[2], x[3] = max(x[1], h), min(x[2], lo), c
        if self.whole:
            self.wp.add(h, lo, c, vol)

    def golden(self, src: GoldenSrc) -> float:
        if not self.whole:
            return NaN
        if src == "week_open":
            return float(self.w[0])
        return self.wp.vwap() if src == "fut_vwap_week" else self.wp.poc()

    def state(self) -> dict[str, Any]:
        def zs(z: Zones | None) -> dict[str, list[float]] | None:
            return None if z is None else {k: list(v) for k, v in z.items()}

        return {
            "datr": self.datr.state(), "watr": self.watr.state(), "day": self.day, "wk": self.wk,
            "whole": self.whole, "d": pk.enc(self.d), "w": pk.enc(self.w), "wp": self.wp.state(),
            "dz": zs(self.day_zones),
            "wz": zs(self.week_zones),
        }  # fmt: skip

    def load(self, st: dict[str, Any]) -> None:
        self.datr.load(st["datr"])
        self.watr.load(st["watr"])
        self.day, self.wk, self.whole = st["day"], st["wk"], st["whole"]
        self.d, self.w = pk.dec(st["d"]), pk.dec(st["w"])
        self.wp.load(st["wp"])
        self.day_zones = (
            None if st["dz"] is None else {k: (v[0], v[1]) for k, v in st["dz"].items()}
        )
        self.week_zones = (
            None if st["wz"] is None else {k: (v[0], v[1]) for k, v in st["wz"].items()}
        )

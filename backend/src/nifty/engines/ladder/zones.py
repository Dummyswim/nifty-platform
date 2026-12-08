"""Ladder geometry (pure, no I/O). Formula from the open-source "Ghost Zones" script (docs/engines/
ladder-evidence.md): sigma = slope x ATR(n) of completed zone-timeframe bars, centred on the open of
the current zone-timeframe bar."""

import math
from typing import Any, Literal

import nifty.engines.pinekit as pk

PHI = 1.618
ZONES = ("supply_target", "supply", "demand", "demand_target")
LABEL = {
    "supply_target": "Supply Target Zone",
    "supply": "Supply Zone",
    "demand": "Demand Zone",
    "demand_target": "Demand Target Zone",
}


def zone_ladder(open_pts: float, atr_pts: float, slope: float) -> dict[str, tuple[float, float]]:
    """The four zones as (bottom, top) in index points."""
    sigma = slope * atr_pts
    weak_c, weak_w = sigma / (2 * math.sqrt(2)), sigma / (4 * PHI)
    strong_c, strong_w = sigma, sigma / 4
    a = open_pts
    return {
        "supply_target": (a + strong_c - strong_w / 2, a + strong_c + strong_w / 2),
        "supply": (a + weak_c - weak_w / 2, a + weak_c + weak_w / 2),
        "demand": (a - weak_c - weak_w / 2, a - weak_c + weak_w / 2),
        "demand_target": (a - strong_c - strong_w / 2, a - strong_c + strong_w / 2),
    }


def pivot(h: float, low: float, c: float) -> float:
    return (h + low + c) / 3


class ZoneAtr:
    """ATR over completed zone-timeframe bars: Wilder (`rma`, as ta.atr) or a plain SMA of TR."""

    def __init__(self, length: int, method: Literal["rma", "sma"]) -> None:
        self.method = method
        self._tr = pk.Tr()
        self._avg: pk.Rma | pk.Sma = pk.Rma(length) if method == "rma" else pk.Sma(length)
        self.value = pk.NaN
        self.n = 0  # completed bars seen

    def update(self, h: float, low: float, c: float) -> float:
        self.n += 1
        self.value = self._avg.update(self._tr.update(h, low, c))
        return self.value

    def state(self) -> dict[str, Any]:
        return {
            "tr": self._tr.state(),
            "avg": self._avg.state(),
            "v": pk.enc([self.value])[0],
            "n": self.n,
        }

    def load(self, st: dict[str, Any]) -> None:
        self._tr.load(st["tr"])
        self._avg.load(st["avg"])
        self.value = pk.dec([st["v"]])[0]
        self.n = st["n"]

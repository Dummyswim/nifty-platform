"""Ghost Map X-10 helper (brief X-10): is a heavyweight at its own weekly resistance?

Each stock keeps its own `gti.zones.ZoneTrack` (the ladder's daily / weekly zones, Nifty's
settings), fed that stock's bars (no volume). A stock is at weekly resistance when its bar overlaps
its weekly `supply` or `supply_target` zone. Until a stock has a weekly ATR it has no zones: never
at resistance. No stock data for a bar: n/a (None). A stock without a bar on the session's first
chart bar sits that session out (not fed), so its day / week open never comes from a later bar.
"""

from collections.abc import Mapping
from typing import Any, Literal

from nifty.engines.gti.zones import SELLZ, ZoneTrack


class HeavyRes:
    def __init__(self, d_atr_len: int, d_slope: float, w_atr_len: int, w_slope: float,
                 method: Literal["rma", "sma"], vp_bin_pts: float) -> None:  # fmt: skip
        self.args = (d_atr_len, d_slope, w_atr_len, w_slope, method, vp_bin_pts)
        self.trk: dict[str, ZoneTrack] = {}
        self.today: list[str] | None = None  # stocks with a bar at this session's open

    def _track(self, sym: str) -> ZoneTrack:
        if sym not in self.trk:
            self.trk[sym] = ZoneTrack(*self.args)
        return self.trk[sym]

    def step(
        self, day: str, ohlc: Mapping[str, tuple[float, float, float, float]], new_day: bool = False
    ) -> list[str] | None:
        """The stocks at weekly resistance on this bar (sorted); None without any stock bar."""
        if new_day:
            self.today = sorted(ohlc)
        if not ohlc:
            return None
        out = []
        for sym, (o, h, lo, c) in ohlc.items():
            if self.today is not None and sym not in self.today:
                continue
            t = self._track(sym)
            t.step(day, o, h, lo, c, None)
            z = t.week_zones
            if z is not None and any(lo <= z[k][1] and h >= z[k][0] for k in SELLZ):
                out.append(sym)
        return sorted(out)

    def state(self) -> dict[str, Any]:
        return {"trk": {s: t.state() for s, t in self.trk.items()}, "today": self.today}

    def load(self, st: dict[str, Any]) -> None:
        self.trk, self.today = {}, st["today"]
        for s, x in st["trk"].items():
            self._track(s).load(x)

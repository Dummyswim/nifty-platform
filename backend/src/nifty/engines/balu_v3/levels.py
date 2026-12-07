"""Liquidity levels (phase 1: PDH/PDL, ORH/ORL) and their lifecycle.

fresh: not traded through since it appeared (stops still resting) -> swept: a close beyond it ->
reclaimed: price closes back on its original side (the same bar = a sweep-and-reclaim) -> expired at
the end of its session. `above` is the side of the last close. Pure and JSON-safe."""

from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any

FRESH, SWEPT, RECLAIMED, EXPIRED = "fresh", "swept", "reclaimed", "expired"
NAMES = {"PDH": "yesterday's high", "PDL": "yesterday's low",
         "ORH": "opening-range high", "ORL": "opening-range low"}  # fmt: skip


@dataclass
class Level:
    name: str  # PDH PDL ORH ORL
    px: float
    day: str  # session date (ISO)
    t0: datetime
    above: bool  # last close above the level
    state: str = FRESH
    ver: int = 0

    def to_json(self) -> dict[str, Any]:
        return {**asdict(self), "t0": self.t0.isoformat()}

    @staticmethod
    def from_json(d: dict[str, Any]) -> "Level":
        return Level(**{**d, "t0": datetime.fromisoformat(d["t0"])})


def step(lv: Level, high: float, low: float, close: float) -> tuple[bool, bool]:
    """Advance one closed bar. Returns (state changed, fresh sweep-and-reclaim on this bar).
    A fresh level traded through and closed back on its side the same bar is the sweep; a close
    beyond it is a break (swept); a later close back is a reclaim (no sweep signal: the stops went
    on the break)."""
    before = lv.state
    now_above = close > lv.px
    through = low < lv.px if lv.above else high > lv.px
    flipped = now_above != lv.above
    sweep = False
    if lv.state in (FRESH, RECLAIMED):
        if flipped:
            lv.state = SWEPT
        elif through:
            sweep = lv.state == FRESH
            lv.state = RECLAIMED
    elif lv.state == SWEPT and flipped:
        lv.state = RECLAIMED
    lv.above = now_above
    return lv.state != before, sweep

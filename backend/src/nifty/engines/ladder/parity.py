"""Zone-accuracy gate: ladder edges vs box edges measured on dated TradingView screenshots
(pixel-interpolated, about +-3 pts). The strategy test only counts if every gated day is within
GATE_PTS."""

from collections.abc import Mapping, Sequence
from typing import Any

from nifty.engines.ladder.zones import ZoneAtr, zone_ladder

GATE_PTS = 4.0
# (bottom, top); None = edge outside the screenshot (box cut off: measured width 13.5 / 28 pts
# where the formula, and every other day, gives 32-35)
MEASURED: dict[str, dict[str, tuple[float | None, float]]] = {
    "2026-09-22": {"supply": (23490.0, 23511.0), "demand": (23396.6, 23416.7),
                   "demand_target": (23305.6, 23338.3)},
    "2026-09-24": {"supply": (23258.0, 23277.7), "demand": (23164.9, 23184.9),
                   "supply_target": (23335.6, 23368.0), "demand_target": (None, 23107.5)},
    "2026-09-29": {"supply": (22771.7, 22794.8), "demand": (22672.4, 22693.9),
                   "supply_target": (22856.7, 22891.7), "demand_target": (22574.7, 22608.8)},
    "2026-09-30": {"supply": (22704, 22726), "demand": (22604, 22626),
                   "supply_target": (22788, 22823), "demand_target": (None, 22542)},
    "2026-10-01": {"supply": (22581, 22603), "demand": (22479, 22501),
                   "supply_target": (22667, 22702), "demand_target": (22381, 22416)},
    "2026-10-23": {"supply": (22792.6, 22820.6), "demand": (22665.6, 22691.4),
                   "supply_target": (22901.3, 22946.5), "demand_target": (22537.5, 22583.8)},
    "2026-10-28": {"supply": (22729, 22758.5), "demand": (22596.8, 22624.9)},
    "2026-11-03": {"supply": (23631.9, 23662.5), "demand": (23494.4, 23524.4),
                   "demand_target": (23358.8, 23408.8)},
    "2026-11-06": {"supply": (24593.8, 24625.9), "demand": (24449.3, 24481.4),
                   "supply_target": (24715, 24765.6)},
}  # fmt: skip
GATED = tuple(d for d in MEASURED if d != "2026-11-06")  # the brief's 8 days (6 Nov excluded)


def edge_error(
    z: Mapping[str, tuple[float, float]], meas: Mapping[str, tuple[float | None, float]]
) -> float:
    e = 0.0
    for k, (bot, top) in meas.items():
        e = max(e, abs(z[k][1] - top), abs(z[k][0] - bot) if bot is not None else 0.0)
    return e


def zone_accuracy(
    days: Sequence[str], ohlc: Mapping[str, Sequence[float]], length: int = 20,
    slope: float = 0.69, method: str = "rma",
) -> dict[str, Any]:  # fmt: skip
    """Per measured day: anchor (session open), ATR before the day, worst edge error, pass.
    `days` = sessions in order, `ohlc` = session -> (open, high, low, close)."""
    atr = ZoneAtr(length, method)  # type: ignore[arg-type]
    rows = []
    for d in days:
        o, h, lo, c = ohlc[d]
        if d in MEASURED and atr.value == atr.value:
            err = edge_error(zone_ladder(o, atr.value, slope), MEASURED[d])
            rows.append({"day": d, "open": o, "atr": atr.value, "max_err_pts": err,
                         "gated": d in GATED, "ok": err <= GATE_PTS})  # fmt: skip
        atr.update(h, lo, c)
    gated = [r for r in rows if r["gated"]]
    return {
        "tolerance_pts": GATE_PTS,
        "rows": rows,
        "passed": len(gated) == len(GATED) and all(r["ok"] for r in gated),
        "n_ok": sum(r["ok"] for r in gated),
        "n_gated": len(GATED),
    }

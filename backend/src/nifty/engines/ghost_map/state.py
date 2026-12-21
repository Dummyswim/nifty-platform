"""Ghost Map market state (Part B A5, P-03, P-04): pure functions on plain floats.

phase(): CAMCD phase, first true in his order [S phases, G tests]; the caller computes each input.
day_type(): DIRECTIONAL when the day opened in compression or has moved >= k daily ATRs from its
open, else RANGE (most days are sideways) [S base rate, G test].
"""

import math
from collections.abc import Sequence
from typing import Literal

PHASES = ("none", "compression", "manipulation", "accumulation", "distribution", "correction")
PHASE_CODE = {p: i for i, p in enumerate(PHASES)}
DayType = Literal["directional", "range"]


def structure(highs: Sequence[float], lows: Sequence[float]) -> int:
    """A5: +1 when the last two swing highs and lows are a higher high and higher low, -1 for a
    lower low and lower high, else 0 (fewer than two of either: 0)."""
    if len(highs) < 2 or len(lows) < 2:
        return 0
    h1, h2, l1, l2 = highs[-2], highs[-1], lows[-2], lows[-1]
    if h2 > h1 and l2 > l1:
        return 1
    if h2 < h1 and l2 < l1:
        return -1
    return 0


def retrace(a: float, b: float, c: float) -> float:
    """Share of the leg a -> b given back at price c (0 = still at b, 1 = back at a)."""
    return (b - c) / (b - a) if b != a else math.nan


def phase(
    *, compression: bool, manipulation: bool, accumulation: bool, inside_bf: bool,
    distribution: bool, correction: bool,
) -> str:  # fmt: skip
    """P-03 in his order: compression, manipulation, accumulation (price inside the battlefield),
    distribution, correction, else none."""
    if compression:
        return "compression"
    if manipulation:
        return "manipulation"
    if accumulation and inside_bf:
        return "accumulation"
    if distribution:
        return "distribution"
    if correction:
        return "correction"
    return "none"


def day_type(first_phase: str, c: float, day_open: float, atr_d: float, k: float) -> DayType:
    """P-04: first_phase = the phase on the session's first bar (his 09:18)."""
    if first_phase == "compression":
        return "directional"
    if atr_d == atr_d and abs(c - day_open) >= k * atr_d:
        return "directional"
    return "range"


def in_overlap(bot: float, top: float, c: float, atr: float, k: float) -> bool:
    """S-03: price within the cross-timeframe overlap, give or take k ATR (unknown ATR: no)."""
    if atr != atr:
        return False
    return bot - k * atr <= c <= top + k * atr


def sweep_levels(
    sets: dict[str, dict[str, tuple[float, float]]], pd_hl: tuple[float, float]
) -> tuple[list[float], list[float]]:
    """P-03 manipulation levels "a zone or day level": the outer edge of each zone (demand bottoms
    below, supply tops above, every timeframe) and the previous day's low / high. (lows, highs);
    unknown day levels are left out."""
    lows = [z[k][0] for z in sets.values() for k in ("demand", "demand_target")]
    highs = [z[k][1] for z in sets.values() for k in ("supply", "supply_target")]
    if pd_hl[1] == pd_hl[1]:
        lows.append(pd_hl[1])
    if pd_hl[0] == pd_hl[0]:
        highs.append(pd_hl[0])
    return lows, highs


def distinct_sets(
    sets: dict[str, dict[str, tuple[float, float]]],
) -> dict[str, dict[str, tuple[float, float]]]:
    """The zone sets without repeats: a timeframe whose boxes equal an earlier one's is the same
    zones (the first 4H bucket opens with the day, on the daily ATR, so it repeats the daily
    ladder), and counting it twice would stack zones that are one."""
    out: dict[str, dict[str, tuple[float, float]]] = {}
    for tf, z in sets.items():
        if all(z != o for o in out.values()):
            out[tf] = z
    return out

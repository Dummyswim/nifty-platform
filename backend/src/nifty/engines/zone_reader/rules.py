"""Zone reader rules (pure, plain floats): candle colour, candle shape, and the reading of a
candle at a daily ladder zone.

Colour codes and colours are those of pine.flow_candles, but the colour says who was active in
the candle, whichever way it closed: the vendor's own before/after picture colours a falling
candle blue and a rising one black. All thresholds are PROVISIONAL, the vendor's rules are unknown
(docs/engines/zone-reader.md).
"""

from nifty.engines.gti.codes import (
    BUY,
    DOJI,
    DOJIS,
    EXHAUST,
    HAMMER,
    MASTER_DOJI,
    OPERATOR,
    SELL,
    STAR,
    STRONG_DOJI,
)

__all__ = [
    "BUY", "DOJI", "DOJIS", "EXHAUST", "HAMMER", "MASTER_DOJI", "NAMES", "OPERATOR", "SELL",
    "STAR", "STRONG_DOJI", "base_color", "candle_shape", "read",
]  # fmt: skip
NAMES = {BUY: "blue", SELL: "magenta", OPERATOR: "yellow", EXHAUST: "green"}


def base_color(zd: float, zv: float, k: float) -> int:
    """Strong net buying (blue) or selling (magenta) with volume above its recent average, else
    unusually high volume with neither side strongly ahead (yellow); 0 = normal candle.
    zd / zv: z of delta / volume (NaN = unknown)."""
    if zd == zd and zv == zv and zv > 0:
        if zd >= k:
            return BUY
        if zd <= -k:
            return SELL
    return OPERATOR if zv == zv and zv >= k else 0


def candle_shape(
    o: float, h: float, lo: float, c: float, doji_body: float, wick: float, close: float
) -> str | None:
    """Hammer (lower wick at least wick of the range, close at least close of the range above
    the low), shooting star (its mirror), else doji (body at most doji_body of the range)."""
    rng = h - lo
    if rng <= 0:
        return None
    if min(o, c) - lo >= wick * rng and c - lo >= close * rng:
        return HAMMER
    if h - max(o, c) >= wick * rng and h - c >= close * rng:
        return STAR
    return DOJI if abs(c - o) <= doji_body * rng else None


def read(
    code: int, delta: float, zv: float, k: float, shape: str | None, side: str | None, first: bool
) -> tuple[int, str]:
    """(colour code, reading) of one candle; code is its base_color, side the daily zone
    side it overlaps ("demand" / "supply" / None), first whether this is the first visit of that
    zone today. At a zone a doji or wick candle is read by what happened inside it, and that wins
    over the base colour; the other readings are the vendor's stated rule for the colour."""
    heavy = zv == zv and zv >= k
    if side == "demand" and (shape == HAMMER or shape in DOJIS):
        if code == BUY:
            return BUY, f"{shape}: Demand defended"
        if delta < 0 and (heavy or code == SELL):
            return OPERATOR, f"{shape}: selling absorbed"
    if side == "supply" and (shape == STAR or shape in DOJIS):
        if code == SELL:
            return SELL, f"{shape}: Supply defended"
        if delta > 0 and (heavy or code == BUY):
            return EXHAUST, f"{shape}: buying exhausted"
    if code == BUY:
        return BUY, "skip: first touch of Supply" if side == "supply" and first else "break of high"
    if code == SELL:
        return SELL, "skip: first touch of Demand" if side == "demand" and first else "break of low"
    if code == OPERATOR:
        return OPERATOR, "wait for the next colour"
    return 0, ""

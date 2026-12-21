"""GTI confirmation items (A7, used by B-08): which items point the same way as a trade.
OI and Bollinger items (c_oi, c_bb) need data or rules not built yet and are not counted."""

from collections.abc import Sequence

from nifty.engines.gti.codes import BUY, SELL

ITEMS = ("zone", "golden", "structure", "institutional", "pattern")


def confirmations(
    d: int, *, zone: bool, golden: int | None, structure: int, colors: Sequence[int],
    pattern: int,
) -> list[str]:  # fmt: skip
    """Names of the items agreeing with direction d (+1 / -1). golden None = not counted;
    colors = the recent candle colour codes (blue BUY toward +1, magenta SELL toward -1)."""
    inst = (BUY if d > 0 else SELL) in colors
    ok = {
        "zone": zone,
        "golden": golden is not None and golden == d,
        "structure": structure == d,
        "institutional": inst,
        "pattern": pattern == d,
    }
    return [k for k in ITEMS if ok[k]]

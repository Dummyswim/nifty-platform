"""Single candles (Part B A1-A3, C-01, C-03, C-04, C-05). NaN inputs (warm-up) never match."""

from collections.abc import Sequence
from dataclasses import dataclass

from nifty.engines.zone_reader.rules import BUY, DOJI, HAMMER, OPERATOR, SELL, STAR

STRONG_DOJI, MASTER_DOJI, BELAN = "strong doji", "master doji", "belan"
DOJIS = frozenset({DOJI, STRONG_DOJI, MASTER_DOJI})
__all__ = [
    "BELAN", "DOJI", "DOJIS", "HAMMER", "MASTER_DOJI", "STAR", "STRONG_DOJI",
    "Geom", "ShapeParams", "geom", "gti_shape", "proxy_color", "structure_read",
]  # fmt: skip


@dataclass(frozen=True)
class Geom:
    r: float
    body: float
    bf: float  # body / range, 0 without a range
    top: float
    bot: float
    uw: float
    lw: float
    mid: float


def geom(o: float, h: float, lo: float, c: float) -> Geom:
    r, top, bot = h - lo, max(o, c), min(o, c)
    body = top - bot
    return Geom(r, body, body / r if r > 0 else 0.0, top, bot, h - top, bot - lo, (h + lo) / 2)


def structure_read(g: Geom, c_gt_o: int, wick_diff: float = 0.3, money_bf: float = 0.6) -> int:
    """A2: the candle's direction from its wicks and body, not its colour (+1 / -1 / 0) [I]."""
    if g.r <= 0:
        return 0
    if g.lw - g.uw >= wick_diff * g.r:
        return 1
    if g.uw - g.lw >= wick_diff * g.r:
        return -1
    return c_gt_o if g.bf >= money_bf else 0


@dataclass(frozen=True)
class ShapeParams:
    wick_frac: float = 0.5  # hammer: lower wick of range at least
    close_frac: float = 0.6  # hammer: close above the low, of range, at least
    opp_wick_max: float = 0.15  # C-03: the other wick at most [G]
    pin_size: float = 1.5  # C-01: range vs the median range of the last bars [G]
    pin_wick_max: float = 0.85  # C-01: a wick longer than this is rejected [G]
    doji_body: float = 0.1
    strong_atr: float = 1.0  # C-05 strong doji: range in ATR at least [G]
    strong_zv: float = 1.0  # C-05 strong doji: volume z at least [G]
    master_atr: float = 0.5  # C-05 master doji: range in ATR at most [G]
    master_run: int = 3  # C-05 master doji: prior bars in one direction [G]
    belan_diff: float = 0.2  # C-04: |upper - lower wick| of range at most [G]
    belan_min_wick: float = 0.25  # C-04: both wicks of range at least [G]
    belan_bf_max: float = 0.5  # C-04: body of range at most (and above doji_body) [G]


def gti_shape(
    o: float, h: float, lo: float, c: float,
    med_r: float, atr: float, zv: float, prior_dirs: Sequence[int], sp: ShapeParams,
) -> str | None:  # fmt: skip
    """Real hammer / shooting star (with pin size and wick limits), strong / master / plain doji,
    belan, else None. med_r: median range of the bars before; prior_dirs: sign(c - o) of the bars
    before, oldest first."""
    g = geom(o, h, lo, c)
    if g.r <= 0:
        return None
    pin = g.r >= sp.pin_size * med_r
    if (
        pin
        and sp.wick_frac * g.r <= g.lw <= sp.pin_wick_max * g.r
        and g.uw <= sp.opp_wick_max * g.r
        and c - lo >= sp.close_frac * g.r
    ):
        return HAMMER
    if (
        pin
        and sp.wick_frac * g.r <= g.uw <= sp.pin_wick_max * g.r
        and g.lw <= sp.opp_wick_max * g.r
        and h - c >= sp.close_frac * g.r
    ):
        return STAR
    if g.bf <= sp.doji_body:
        if g.r >= sp.strong_atr * atr and zv >= sp.strong_zv:
            return STRONG_DOJI
        run = list(prior_dirs)[-sp.master_run :]
        if (
            g.r <= sp.master_atr * atr
            and len(run) == sp.master_run
            and run[0] != 0
            and all(d == run[0] for d in run)
        ):
            return MASTER_DOJI
        return DOJI
    if (
        abs(g.uw - g.lw) <= sp.belan_diff * g.r
        and min(g.uw, g.lw) >= sp.belan_min_wick * g.r
        and g.bf <= sp.belan_bf_max
    ):
        return BELAN
    return None


def proxy_color(
    o: float, h: float, lo: float, c: float, med_r20: float,
    size: float = 1.5, money_bf: float = 0.6, yellow_size: float = 2.0, yellow_bf: float = 0.3,
) -> int:  # fmt: skip
    """A3 colP: the colour from price alone when there is no futures flow [G]."""
    g = geom(o, h, lo, c)
    if g.r <= 0:
        return 0
    if g.bf >= money_bf and g.r >= size * med_r20:
        return BUY if c > o else SELL if c < o else 0
    return OPERATOR if g.r >= yellow_size * med_r20 and g.bf <= yellow_bf else 0

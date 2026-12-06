"""Option-buy suggestion (pure): per side, the strike whose |delta| is nearest `target`
(preferring the `band`), its premium and a time-decay level. Delta/theta are `computed` (bs.py).

Decay per hour = |theta_day| / `session_hours` (a calendar day's decay is realised in one
session). After `late_from` IST it is multiplied by `late_mult` (heuristic default, not
measured). On expiry day it is at least the option's time value spread over the hours left to
15:30 IST (the actual time remaining). Levels compare that loss to the user's 3-point cost:
ok < `amber_at` <= amber < `red_at` <= red."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, time

from nifty.timeutil import IST

SESSION_HOURS = 6.25  # 09:15-15:30 IST
CLOSE = time(15, 30)


@dataclass(frozen=True)
class Leg:
    strike: float
    option_type: str  # "CE" | "PE"
    ltp: float | None
    delta: float | None
    theta_day: float | None


@dataclass(frozen=True)
class Pick:
    option_type: str
    strike: float
    premium: float
    delta: float
    loss_per_hour_prem: float | None
    level: str  # ok | amber | red | n/a


def pick_strike(
    legs: Sequence[Leg], option_type: str, target: float = 0.55,
    band: tuple[float, float] = (0.50, 0.60),
) -> Leg | None:  # fmt: skip
    """Nearest |delta| to `target`, any leg inside `band` before any outside; ties to the lower
    strike. Legs without a price or a delta are skipped; None when nothing qualifies."""
    ok = [g for g in legs if g.option_type == option_type and g.ltp and g.delta is not None]
    if not ok:
        return None
    lo, hi = band

    def key(g: Leg) -> tuple[bool, float, float]:
        d = abs(g.delta or 0.0)
        return (not (lo <= d <= hi), abs(d - target), g.strike)

    return min(ok, key=key)


def decay_per_hour(
    theta_day: float | None, premium: float, intrinsic: float, now: datetime, expiry: date,
    session_hours: float = SESSION_HOURS, late_from: time = time(14, 0), late_mult: float = 1.25,
) -> float | None:  # fmt: skip
    """Premium points likely lost per trading hour from time passing alone; None without theta."""
    if theta_day is None:
        return None
    local = now.astimezone(IST)
    rate = abs(theta_day) / session_hours
    if local.time() >= late_from:
        rate *= late_mult
    if local.date() == expiry:
        hours_left = (datetime.combine(expiry, CLOSE, tzinfo=IST) - local).total_seconds() / 3600
        if hours_left > 0:
            rate = max(rate, max(0.0, premium - intrinsic) / max(hours_left, 0.25))
    return rate


def decay_level(loss: float | None, amber_at: float = 1.0, red_at: float = 3.0) -> str:
    if loss is None:
        return "n/a"
    return "ok" if loss < amber_at else "amber" if loss < red_at else "red"


def suggest(
    legs: Sequence[Leg], spot: float | None, now: datetime, expiry: date, target: float = 0.55,
    band: tuple[float, float] = (0.50, 0.60), amber_at: float = 1.0, red_at: float = 3.0,
    late_mult: float = 1.25,
) -> dict[str, Pick | None]:  # fmt: skip
    """{"CE": Pick | None, "PE": Pick | None}."""
    out: dict[str, Pick | None] = {}
    for ot in ("CE", "PE"):
        g = pick_strike(legs, ot, target, band)
        if g is None or g.ltp is None or g.delta is None:
            out[ot] = None
            continue
        intrinsic = (
            0.0
            if spot is None
            else max(0.0, (spot - g.strike) if ot == "CE" else (g.strike - spot))
        )
        loss = decay_per_hour(g.theta_day, g.ltp, intrinsic, now, expiry, late_mult=late_mult)
        out[ot] = Pick(ot, g.strike, g.ltp, g.delta, loss, decay_level(loss, amber_at, red_at))
    return out

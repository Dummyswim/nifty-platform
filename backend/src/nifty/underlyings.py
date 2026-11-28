"""Registry of tradable underlyings; replaces hard-coded NIFTY assumptions."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from nifty.contracts import Instrument


@dataclass(frozen=True)
class Underlying:
    name: str
    index_symbol: str
    index_exchange: str
    deriv_exchange: str
    prefs_key: str
    research_experiments: tuple[float, ...]
    research_stop_pts: float
    engine_overrides: Mapping[str, Mapping[str, Any]]


UNDERLYINGS: dict[str, Underlying] = {
    "NIFTY": Underlying("NIFTY", "NIFTY 50", "NSE", "NFO", "indicators", (10, 20), 12, {}),
    "SENSEX": Underlying(
        "SENSEX",
        "SENSEX",
        "BSE",
        "BFO",
        "indicators.SENSEX",
        (30, 60),
        36,
        {"research.distance_entry_v1": {"target_pts": 30, "stop_pts": 36}},
    ),
}
DEFAULT = "NIFTY"


def get(name: str | None) -> Underlying:
    return UNDERLYINGS.get(name or "", UNDERLYINGS[DEFAULT])


def of_instrument(ins: Instrument) -> Underlying:
    if ins.underlying in UNDERLYINGS:
        return UNDERLYINGS[ins.underlying]
    for u in UNDERLYINGS.values():
        if ins.tradingsymbol == u.index_symbol:
            return u
    return UNDERLYINGS[DEFAULT]

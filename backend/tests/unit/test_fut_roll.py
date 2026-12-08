"""Futures roll rules (C21b): nearest month (NVS) vs volume roll (fut_vwap, flow_candles)."""

from datetime import date

import pytest

import nifty.engines.flow  # noqa: F401
import nifty.engines.fut_vwap  # noqa: F401
import nifty.engines.nvs  # noqa: F401
from nifty.db.fut_volume import month_key, pick_contracts, roll_of
from nifty.engines.base import get_engine

NOV, DEC, JAN = "kite:NFO:NIFTY26NOVFUT", "kite:NFO:NIFTY26DECFUT", "kite:NFO:NIFTY27JANFUT"
D = [date(2026, 11, d) for d in (20, 23, 24, 25)]


def test_month_key_orders_across_years() -> None:
    assert month_key(NOV) < month_key(DEC) < month_key(JAN)
    with pytest.raises(ValueError):
        month_key("kite:NFO:NIFTY26DEC25000CE")


def test_volume_roll_uses_the_previous_session_only() -> None:
    daily = {
        D[0]: {NOV: 900.0, DEC: 100.0},
        D[1]: {NOV: 400.0, DEC: 600.0},  # DEC busier today: no switch yet (no lookahead)
        D[2]: {NOV: 100.0, DEC: 900.0},  # switch: DEC was busier yesterday
        D[3]: {DEC: 800.0, JAN: 50.0},  # NOV expired
    }
    assert pick_contracts(daily, "volume") == {D[0]: NOV, D[1]: NOV, D[2]: DEC, D[3]: DEC}
    assert pick_contracts(daily, "nearest") == {D[0]: NOV, D[1]: NOV, D[2]: NOV, D[3]: DEC}


def test_engine_roll_params() -> None:
    def default(eid: str) -> object:
        return get_engine(eid).cls.Params.model_validate({})

    assert roll_of(default("pine.fut_vwap")) == "volume"
    assert roll_of(default("pine.flow_candles")) == "volume"
    assert roll_of(default("pine.nvs_scalper")) == "nearest"  # NVS is pinned
    p = get_engine("pine.fut_vwap").cls.Params.model_validate({"fut_roll": "nearest"})
    assert roll_of(p) == "nearest"
    assert roll_of({"fut_roll": "volume"}) == "volume" and roll_of({}) == "nearest"

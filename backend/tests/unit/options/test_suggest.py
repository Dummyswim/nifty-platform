from datetime import date, datetime

import pytest

from nifty.options.suggest import Leg, decay_level, decay_per_hour, pick_strike, suggest
from nifty.timeutil import IST

EXP = date(2026, 12, 10)
MORNING = datetime(2026, 12, 8, 10, 0, tzinfo=IST)


def chain() -> list[Leg]:
    return [
        Leg(25_400, "CE", 190.0, 0.72, -12.0),
        Leg(25_450, "CE", 150.0, 0.63, -13.0),
        Leg(25_500, "CE", 118.0, 0.54, -14.0),
        Leg(25_550, "CE", 90.0, 0.45, -13.5),
        Leg(25_450, "PE", 80.0, -0.40, -12.0),
        Leg(25_500, "PE", 96.0, -0.47, -13.0),
        Leg(25_550, "PE", 120.0, -0.57, -13.0),
    ]


def test_picks_the_strike_with_delta_nearest_055_on_each_side() -> None:
    assert pick_strike(chain(), "CE").strike == 25_500  # type: ignore[union-attr]
    assert pick_strike(chain(), "PE").strike == 25_550  # type: ignore[union-attr]


def test_band_beats_raw_distance_and_missing_data_is_skipped() -> None:
    legs = [
        Leg(1, "CE", 10.0, 0.61, -1.0),
        Leg(2, "CE", 10.0, 0.505, -1.0),
        Leg(3, "CE", None, 0.55, -1.0),
    ]
    # 0.61 is nearer 0.55 than 0.505 but outside 0.50-0.60; the leg with no price never counts
    assert pick_strike(legs, "CE").strike == 2  # type: ignore[union-attr]
    assert pick_strike([Leg(1, "CE", 10.0, None, None)], "CE") is None


def test_decay_levels_use_the_3_point_cost() -> None:
    assert [decay_level(x) for x in (None, 0.5, 1.0, 2.9, 3.0)] == [
        "n/a",
        "ok",
        "amber",
        "amber",
        "red",
    ]
    assert decay_level(1.5, amber_at=2.0) == "ok"


def test_decay_per_hour_weights_late_day_and_expiry_day() -> None:
    assert decay_per_hour(-6.25, 100, 0, MORNING, EXP) == 1.0
    late = datetime(2026, 12, 8, 14, 30, tzinfo=IST)
    assert decay_per_hour(-6.25, 100, 0, late, EXP) == pytest.approx(1.10)
    # expiry day, 2 h left, 40 of time value: at least 20 points an hour
    exp_day = datetime(2026, 12, 10, 13, 30, tzinfo=IST)
    assert decay_per_hour(-6.25, 50, 10, exp_day, EXP) == 20.0
    assert decay_per_hour(None, 50, 0, MORNING, EXP) is None


def test_suggest_returns_both_sides_with_premium_and_level() -> None:
    s = suggest(chain(), 25_510.0, MORNING, EXP)
    ce, pe = s["CE"], s["PE"]
    assert (
        ce and ce.strike == 25_500 and ce.premium == 118.0 and ce.level == "amber"
    )  # 14/6.25 = 2.24
    assert pe and pe.strike == 25_550 and pe.premium == 120.0
    assert suggest([], 25_510.0, MORNING, EXP) == {"CE": None, "PE": None}

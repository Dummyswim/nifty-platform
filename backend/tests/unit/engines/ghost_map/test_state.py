"""Ghost Map market state: structure, retrace, phase (P-03), day type (P-04), cross-TF compression."""

import math

import pytest

from nifty.engines.ghost_map.state import PHASE_CODE, PHASES, day_type, phase, retrace, structure
from nifty.engines.gti.zones import accumulation_gap, compression
from nifty.engines.ladder.zones import zone_ladder

NO = dict(compression=False, manipulation=False, accumulation=False, inside_bf=False,
          distribution=False, correction=False)  # fmt: skip


def test_structure_needs_two_higher_highs_and_lows() -> None:
    assert structure([100, 110], [90, 95]) == 1
    assert structure([110, 100], [95, 90]) == -1
    assert structure([100, 110], [95, 90]) == 0  # wider: neither
    assert structure([100], [90, 95]) == 0  # one high only


def test_retrace_of_the_last_leg() -> None:
    assert retrace(100, 200, 150) == pytest.approx(0.5)
    assert retrace(200, 100, 130) == pytest.approx(0.3)  # down leg: 30 of 100 back up
    assert math.isnan(retrace(100, 100, 100))


def test_phase_takes_the_first_true_in_his_order() -> None:
    assert phase(**NO) == "none"
    assert phase(**(NO | {"compression": True, "manipulation": True})) == "compression"
    assert phase(**(NO | {"manipulation": True, "accumulation": True, "inside_bf": True})) == (
        "manipulation"
    )
    assert phase(**(NO | {"accumulation": True})) == "none"  # accumulation needs price inside BF
    assert phase(**(NO | {"accumulation": True, "inside_bf": True})) == "accumulation"
    assert phase(**(NO | {"distribution": True, "correction": True})) == "distribution"
    assert phase(**(NO | {"correction": True})) == "correction"
    assert [PHASE_CODE[p] for p in PHASES] == list(range(len(PHASES)))


def test_day_type_directional_on_compression_or_a_big_move() -> None:
    assert day_type("compression", 100, 100, 200, 0.6) == "directional"
    assert day_type("none", 221, 100, 200, 0.6) == "directional"  # 121 >= 0.6 x 200
    assert day_type("none", 150, 100, 200, 0.6) == "range"
    assert day_type("none", 150, 100, math.nan, 0.6) == "range"


def test_single_timeframe_battlefield_is_about_0_38_daily_atr() -> None:
    a = 200.0
    z = zone_ladder(25000.0, a, 0.69)
    width = z["supply"][0] - z["demand"][1]
    assert width / a == pytest.approx(0.38, abs=0.01)
    assert compression({"D": z}) is None  # one timeframe never compresses


def test_cross_timeframe_compression_when_daily_demand_sits_on_weekly_supply() -> None:
    w = zone_ladder(25000.0, 600.0, 0.68)
    s_mid = sum(w["supply"]) / 2
    d_open = s_mid + 200 * 0.69 / (2 * math.sqrt(2))  # daily demand centred on weekly supply
    d = zone_ladder(d_open, 200.0, 0.69)
    ov = compression({"D": d, "W": w})
    assert ov is not None and (ov.buy_tf, ov.sell_tf, ov.sell_zone) == ("D", "W", "supply")
    normal = zone_ladder(25000.0, 200.0, 0.69)  # same open as the week: zones nest, no overlap
    assert compression({"D": normal, "W": w}) is None
    assert accumulation_gap({"D": normal, "W": w}, 200.0) > 0


def test_sweep_levels_are_the_outer_zone_edges_and_day_levels() -> None:
    from nifty.engines.ghost_map.state import sweep_levels

    d = zone_ladder(25000.0, 200.0, 0.69)
    lows, highs = sweep_levels({"D": d}, (25300.0, 24700.0))
    assert sorted(lows) == sorted([d["demand"][0], d["demand_target"][0], 24700.0])
    assert sorted(highs) == sorted([d["supply"][1], d["supply_target"][1], 25300.0])
    assert sweep_levels({}, (math.nan, math.nan)) == ([], [])


def test_identical_timeframe_zones_count_once() -> None:
    from nifty.engines.ghost_map.state import distinct_sets
    from nifty.engines.gti.zones import compression_type

    w = zone_ladder(25000.0, 600.0, 0.68)
    d_open = sum(w["supply"]) / 2 + 200 * 0.69 / (2 * math.sqrt(2))
    d = zone_ladder(d_open, 200.0, 0.69)
    sets = {"D": d, "W": w, "4H": dict(d)}  # the first 4H bucket repeats the day's zones
    assert list(distinct_sets(sets)) == ["D", "W"]
    ov = compression(distinct_sets(sets))
    assert ov is not None
    assert compression_type(ov, distinct_sets(sets)) != "area"
    assert compression_type(ov, sets) == "area"  # the duplicate stacks a third zone

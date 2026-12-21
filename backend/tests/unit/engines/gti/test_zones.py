"""gti.zones (golden line, magnet, cross-timeframe compression, ladder tracker) and gti.score."""

import json
import math

import pytest

from nifty.engines.gti.codes import BUY, SELL
from nifty.engines.gti.score import ITEMS, confirmations
from nifty.engines.gti.zones import (
    WeekProfile,
    ZoneTrack,
    accumulation_gap,
    compression,
    compression_type,
    golden_side,
    magnet,
    next_down,
    next_up,
)
from nifty.engines.ladder.zones import zone_ladder

NaN = math.nan


def test_golden_side() -> None:
    assert golden_side(101, 100, 0.5) == 1
    assert golden_side(99, 100, 0.5) == -1
    assert golden_side(100.4, 100, 0.5) == 0
    assert golden_side(101, NaN, 0.5) == 0


def test_magnet() -> None:
    assert magnet(130, 100, 20) == 1.5
    assert math.isnan(magnet(130, NaN, 20))
    assert math.isnan(magnet(130, 100, NaN))
    assert math.isnan(magnet(130, 100, 0))


Z = dict[str, tuple[float, float]]


def zones(dt: tuple[float, float], d: tuple[float, float], s: tuple[float, float],
          st: tuple[float, float]) -> Z:  # fmt: skip
    return {"demand_target": dt, "demand": d, "supply": s, "supply_target": st}


def test_compression_is_cross_timeframe_only() -> None:
    day = zones((80, 85), (90, 95), (105, 110), (115, 120))
    week = zones((60, 65), (70, 75), (93, 99), (140, 150))  # weekly supply over daily demand
    ov = compression({"1d": day, "1w": week})
    assert ov is not None
    assert (ov.buy_tf, ov.buy_zone, ov.sell_tf, ov.sell_zone) == ("1d", "demand", "1w", "supply")
    assert (ov.bot, ov.top) == (93, 95)
    same = zones((80, 85), (90, 100), (95, 110), (115, 120))  # overlaps within one timeframe only
    assert compression({"1d": same}) is None
    apart = zones((10, 15), (20, 25), (300, 310), (400, 410))
    assert compression({"1d": day, "1w": apart}) is None


def test_next_up_and_down() -> None:
    lv = [90.0, 100.0, 110.0]
    assert next_up(lv, 100) == 110 and next_down(lv, 100) == 90
    assert math.isnan(next_up(lv, 110)) and math.isnan(next_down(lv, 90))


Row = tuple[str, float, float, float, float, float | None]


def run(zt: ZoneTrack, rows: list[Row]) -> None:
    for day, o, h, lo, c, v in rows:
        zt.step(day, o, h, lo, c, v)


ROWS: list[Row] = [
    ("2026-10-01", 100, 110, 90, 105, None),  # Thursday: a week entered midway
    ("2026-10-02", 105, 120, 100, 115, None),  # Friday
    ("2026-10-05", 116, 125, 110, 120, 100.0),  # Monday: a whole week starts
    ("2026-10-05", 120, 131, 119, 130, 300.0),
    ("2026-10-06", 130, 135, 125, 128, None),
]


def track() -> ZoneTrack:
    return ZoneTrack(d_atr_len=2, d_slope=0.69, w_atr_len=1, w_slope=0.68, method="sma",
                     vp_bin_pts=5.0)  # fmt: skip


def test_daily_zones_after_the_atr_warms_up_and_week_open_only_for_whole_weeks() -> None:
    zt = track()
    run(zt, ROWS[:2])
    assert zt.day_zones is None and math.isnan(zt.atr_d)  # one completed session < 2
    assert math.isnan(zt.golden("week_open"))  # the first week seen is partial
    run(zt, ROWS[2:3])
    assert zt.atr_d == 20  # TR of Thu (20) and Fri (max(20, 15, 5))
    assert zt.day_zones == zone_ladder(116, 20, 0.69)
    assert zt.golden("week_open") == 116
    assert zt.week_zones is None  # the partial week does not feed the weekly ATR


def test_weekly_zones_from_completed_whole_weeks() -> None:
    zt = track()
    run(zt, [*ROWS, ("2026-10-12", 140, 141, 139, 140, None)])
    assert zt.week_zones == zone_ladder(140, 25, 0.68)  # week of Oct 5: 135 - 110
    assert zt.golden("week_open") == 140


def test_week_vwap_and_poc_from_futures_volume() -> None:
    zt = track()
    run(zt, ROWS[:4])
    m1, m2 = (125 + 110 + 120) / 3, (131 + 119 + 130) / 3  # 118.33 (bin 115-120), 126.67 (125-130)
    assert zt.golden("fut_vwap_week") == pytest.approx((m1 * 100 + m2 * 300) / 400)
    assert zt.golden("vp_poc_week") == 127.5  # centre of the heavier bin
    assert math.isnan(track().golden("fut_vwap_week"))


def test_state_round_trip_mid_week_equals_an_uninterrupted_run() -> None:
    full = track()
    run(full, ROWS)
    part = track()
    run(part, ROWS[:3])
    again = track()
    again.load(json.loads(json.dumps(part.state(), allow_nan=False)))
    run(again, ROWS[3:])
    assert again.state() == full.state()
    assert again.golden("fut_vwap_week") == full.golden("fut_vwap_week")


def test_confirmations_count_items_toward_the_trade() -> None:
    assert ITEMS == ("zone", "golden", "structure", "institutional", "pattern")
    got = confirmations(1, zone=True, golden=1, structure=1, colors=[0, BUY], pattern=1)
    assert got == list(ITEMS)
    assert confirmations(-1, zone=True, golden=None, structure=1, colors=[BUY], pattern=0) == [
        "zone"
    ]
    assert confirmations(-1, zone=False, golden=-1, structure=-1, colors=[SELL], pattern=-1) == [
        "golden", "structure", "institutional", "pattern",
    ]  # fmt: skip


def test_week_profile_vwap_poc_reset_and_state() -> None:
    wp = WeekProfile(5.0)
    assert math.isnan(wp.vwap()) and math.isnan(wp.poc())
    wp.add(125, 110, 120, 100.0)  # hlc3 118.33
    wp.add(131, 119, 130, 300.0)  # hlc3 126.67
    wp.add(131, 119, 130, None)  # no volume: ignored
    assert wp.vwap() == pytest.approx((355 / 3 * 100 + 380 / 3 * 300) / 400)
    assert wp.poc() == 127.5
    again = WeekProfile(5.0)
    again.load(json.loads(json.dumps(wp.state())))
    assert again.state() == wp.state()
    wp.reset()
    assert math.isnan(wp.vwap())


def test_compression_type_level_zone_area() -> None:
    day = zones((80, 85), (90, 100), (130, 140), (150, 160))
    level = zones((0, 5), (10, 15), (99, 109), (200, 210))  # overlap 1 of mean width 10
    ov = compression({"1d": day, "1w": level})
    assert ov is not None and compression_type(ov, {"1d": day, "1w": level}) == "level"
    zone = zones((0, 5), (10, 15), (95, 105), (200, 210))  # overlap 5 of 10
    ov = compression({"1d": day, "1w": zone})
    assert ov is not None and compression_type(ov, {"1d": day, "1w": zone}) == "zone"
    h4 = zones((0, 5), (93, 97), (300, 310), (400, 410))  # a third zone over the overlap
    sets = {"1d": day, "1w": zone, "4h": h4}
    ov = compression(sets)
    assert ov is not None and compression_type(ov, sets) == "area"


def test_accumulation_gap_across_timeframes_in_daily_atrs() -> None:
    day = zones((80, 85), (90, 100), (130, 140), (150, 160))
    week = zones((0, 5), (10, 20), (300, 310), (400, 410))
    # cross pairs with sell above buy: W sell 300 - D demand top 100 = 200; D sell 130 - W top 20
    assert accumulation_gap({"1d": day, "1w": week}, 50.0) == pytest.approx(110 / 50)
    assert math.isnan(accumulation_gap({"1d": day}, 50.0))
    assert math.isnan(accumulation_gap({"1d": day, "1w": week}, math.nan))


@pytest.mark.parametrize("mod", ["nifty.engines.gti.zones", "nifty.engines.scalp_map.core"])
def test_imports_first_without_a_cycle(mod: str) -> None:
    import subprocess
    import sys

    r = subprocess.run([sys.executable, "-c", f"import {mod}"], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-400:]

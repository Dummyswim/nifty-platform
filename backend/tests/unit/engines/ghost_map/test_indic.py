"""Ghost Map Phase 2 indicators: value area, session / half-session volume profile (S-06, S-09),
Bollinger bands on chart bars and on 15m buckets (S-08, c_bb)."""

from typing import Any

from nifty.engines.ghost_map.indic import Bands, Bb15, Profile, value_area


def test_value_area_grows_from_the_poc_to_seventy_percent() -> None:
    bins = {10: 5.0, 11: 10.0, 12: 40.0, 13: 20.0, 14: 15.0, 15: 10.0}
    assert value_area(bins) == (12, 12, 14)  # 40, + 20 (larger neighbour), + 15 -> 75 >= 70
    assert value_area({}) is None
    assert value_area({3: 1.0}) == (3, 3, 3)


def feed(p: Profile, day: str, half: int, rows: list[tuple[float, float]]) -> list[dict[str, Any]]:
    out = []
    for px, vol in rows:
        o = p.add(day, half, px + 1, px - 1, px, vol, atr_d=100.0)
        out += [x for x in (o.seg, o.sess) if x is not None]
    return out


def test_profile_closes_segments_and_sessions_with_facts() -> None:
    p = Profile(bin_pts=5.0, hist=60, min_sessions=2)
    feed(p, "d1", 0, [(100.0, 10.0), (120.0, 1.0)])  # POC low in the range: b
    got = feed(p, "d1", 1, [(100.0, 1.0), (120.0, 12.0)])
    assert got[0]["shape"] == "b"
    got = feed(p, "d2", 0, [(100.0, 1.0)])
    seg, sess = got[0], got[1]
    assert seg["shape"] == "P"
    assert sess["poc"] == 122.5 and sess["tight"] is None  # too few sessions for a percentile
    assert abs(sess["q"] - (sess["vah"] - sess["val"]) / 100.0) < 1e-9


def test_profile_without_volume_is_na() -> None:
    p = Profile(bin_pts=5.0, hist=60, min_sessions=2)
    feed(p, "d1", 0, [(100.0, 0.0)])
    got = feed(p, "d2", 0, [(100.0, 0.0)])
    assert [x for x in got if "poc" in x] == [] and [x["shape"] for x in got] == [None]


def test_profile_tightness_against_its_history() -> None:
    p = Profile(bin_pts=1.0, hist=60, min_sessions=3)
    for i, width in enumerate([10, 12, 14, 3]):
        rows = [(100.0 + k, 1.0) for k in range(width)]
        feed(p, f"d{i}", 0, rows)
    sess = feed(p, "d9", 0, [(100.0, 1.0)])[-1]
    assert sess["tight"] is True


def test_chart_bands() -> None:
    b = Bands(3, 2.0)
    assert b.update(1.0) is None and b.update(2.0) is None
    lo, mid, up = b.update(3.0) or (0.0, 0.0, 0.0)
    assert (
        mid == 2.0
        and abs((up - mid) - 2 * (2 / 3) ** 0.5) < 1e-9
        and abs(mid - lo - (up - mid)) < 1e-9
    )


def test_bb15_squeeze_after_wide_then_narrow_buckets() -> None:
    b = Bb15(length=5, mult=2.0, hist=20, min_hist=5, pct=20.0, slope_bars=3, flat_atr=0.05,
             touch_bars=10)  # fmt: skip
    px = 100.0
    state = None
    for i in range(40):  # 40 buckets of one bar each: swinging, then quiet
        amp = 10.0 if i < 25 else 0.5
        px = 100.0 + (amp if i % 2 else -amp)
        state = b.update(f"d:{i}", px + 0.1, px - 0.1, px, atr=5.0)
    b.update("d:99", 100.1, 99.9, 100.0, atr=5.0)  # closes bucket 39
    assert b.mode == "squeeze" and state in (None, "squeeze", "flat")


def test_bb15_flat_when_the_mid_is_level_and_both_bands_are_touched() -> None:
    b = Bb15(length=5, mult=1.0, hist=200, min_hist=200, pct=20.0, slope_bars=3, flat_atr=0.05,
             touch_bars=10)  # fmt: skip
    for i in range(30):
        px = 100.0 + (3.0 if i % 2 else -3.0)
        b.update(f"d:{i}", px + 2.0, px - 2.0, px, atr=10.0)
    assert b.mode == "flat"


def test_state_round_trips() -> None:
    p = Profile(bin_pts=5.0, hist=60, min_sessions=2)
    feed(p, "d1", 0, [(100.0, 10.0)])
    q = Profile(bin_pts=5.0, hist=60, min_sessions=2)
    q.load(p.state())
    assert feed(q, "d2", 0, [(100.0, 1.0)]) == feed(p, "d2", 0, [(100.0, 1.0)])
    b = Bb15(5, 2.0, 20, 5, 20.0, 3, 0.05, 10)
    for i in range(12):
        b.update(f"d:{i}", 101.0 + i, 99.0, 100.0 + i % 3, atr=5.0)
    c = Bb15(5, 2.0, 20, 5, 20.0, 3, 0.05, 10)
    c.load(b.state())
    assert c.update("d:50", 1, 1, 1, 5.0) == b.update("d:50", 1, 1, 1, 5.0)


def test_profile_with_partial_volume_is_na() -> None:
    """Review fix: a half / session with volume on too few of its bars gives no shape and no value
    area (a part-day profile would read too tight), and adds nothing to the history."""
    p = Profile(bin_pts=5.0, hist=60, min_sessions=2, min_cover=0.9)
    feed(p, "d1", 0, [(100.0, 5.0), (110.0, 0.0), (120.0, 0.0)])  # 1 of 3 bars has volume
    got = feed(p, "d2", 0, [(100.0, 1.0)])
    assert [x for x in got if "poc" in x] == [] and [x["shape"] for x in got] == [None]
    assert list(p.hist) == []

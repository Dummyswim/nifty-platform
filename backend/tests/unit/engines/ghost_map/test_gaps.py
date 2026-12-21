"""Ghost Map gaps and trendlines (G-01..G-05, G-07)."""

from datetime import UTC, datetime, timedelta
from typing import Any

from nifty.engines.ghost_map.gaps import GapHit, Gaps

T0 = datetime(2026, 11, 2, 3, 45, tzinfo=UTC)


class Feed:
    """Bars in order; the leg extremes are the running max high / min low (a plain trend)."""

    def __init__(self, g: Gaps) -> None:
        self.g, self.n, self.prev = g, 0, (100.0, 99.0)
        self.hi, self.lo = 100.0, 99.0

    def bar(self, o: float, h: float, lo: float, c: float, atr: float = 20) -> list[GapHit]:
        out = self.g.step(self.n, T0 + timedelta(minutes=3 * self.n), o, h, lo, c, *self.prev,
                          self.hi, self.lo, atr)  # fmt: skip
        self.n += 1
        self.prev = (h, lo)
        self.hi, self.lo = max(self.hi, h), min(self.lo, lo)
        return out


def kinds(hits: list[GapHit]) -> list[tuple[str, Any]]:
    return [(h.kind, h.extra.get("cnt", h.extra.get("n"))) for h in hits]


def test_two_up_gaps_draw_a_line_through_the_gap_bars_lows() -> None:
    f = Feed(Gaps(touch_atr=0.15, valid_pts=300))
    assert kinds(f.bar(102, 104, 101, 103)) == [("gap", 1)]  # low 101 > prior high 100
    f.bar(103, 105, 102, 104)
    hits = f.bar(108, 110, 106, 109)  # low 106 > 105, high 110 > leg high 105
    assert kinds(hits) == [("gap", 2), ("line", None)]
    line = hits[1]
    assert (line.extra["n1"], line.extra["p1"], line.extra["n2"], line.extra["p2"]) == (
        0,
        101,
        2,
        106,
    )
    assert line.d == 1


def test_a_gap_inside_the_leg_is_not_counted_and_an_opposite_gap_restarts() -> None:
    g = Feed(Gaps(touch_atr=0.15, valid_pts=300))
    g.hi = 200.0  # leg high far above
    assert g.bar(102, 104, 101, 103) == []  # gapped, but not beyond the leg's high
    h = Feed(Gaps(touch_atr=0.15, valid_pts=300))
    h.bar(102, 104, 101, 103)  # up gap 1
    assert kinds(h.bar(97, 98, 95, 96)) == [("gap", 1)]  # down gap: count restarts at 1
    assert kinds(h.bar(92, 93, 90, 91)) == [("gap", 2), ("line", None)]


def _line(f: Feed) -> None:
    f.bar(102, 104, 101, 103)
    f.bar(103, 105, 102, 104)
    f.bar(108, 110, 106, 109)  # line: 101 at bar 0, 106 at bar 2, +2.5 a bar


def test_touch_visits_are_counted_and_the_fourth_arms_the_break() -> None:
    f = Feed(Gaps(touch_atr=0.15, valid_pts=300))
    _line(f)
    assert kinds(f.bar(115, 120, 114, 118)) == [("gap", 3)]  # line 108.5: away (gap 3)
    t1 = f.bar(113, 116, 111.5, 114)  # line 111, low 111.5 within 3, close above
    assert kinds(t1) == [("touch", 1)]
    assert f.bar(114, 116, 113.8, 115) == []  # line 113.5, still touching: same visit
    f.bar(125, 130, 124, 128)
    assert kinds(f.bar(121, 123, 118.6, 122)) == [("touch", 2)]  # line 118.5
    f.bar(130, 135, 129, 133)
    assert kinds(f.bar(126, 128, 123.6, 127)) == [("touch", 3)]  # line 123.5
    f.bar(135, 140, 134, 138)
    t4 = f.bar(131, 133, 128.6, 132)  # line 128.5
    assert kinds(t4) == [("touch", 4)] and t4[0].extra["arm"] is True


def test_a_close_through_the_line_breaks_it_and_far_away_invalidates_it() -> None:
    f = Feed(Gaps(touch_atr=0.15, valid_pts=300))
    _line(f)
    hits = f.bar(110, 111, 104, 105)  # line 108.5: close below
    assert kinds(hits) == [("broken", None)]
    assert f.bar(110, 111, 104, 105) == []  # no line any more
    g = Feed(Gaps(touch_atr=0.15, valid_pts=30))
    _line(g)
    assert kinds(g.bar(111, 140, 109, 137)) == [("invalid", None)]  # |137 - 106| >= 30


def test_the_fourth_gap_is_reported_for_g07() -> None:
    f = Feed(Gaps(touch_atr=0.15, valid_pts=300))
    _line(f)
    f.bar(111, 116, 110, 115)
    got = f.bar(118, 121, 117, 120)  # gap 3: the line stays (drawn at count 2 only)
    assert ("gap", 3) in kinds(got)
    assert ("gap", 4) in kinds(f.bar(123, 126, 122, 125))


def test_state_round_trip_mid_line() -> None:
    a = Feed(Gaps(touch_atr=0.15, valid_pts=300))
    _line(a)
    b = Feed(Gaps(touch_atr=0.15, valid_pts=300))
    b.g.load(a.g.state())
    b.n, b.prev, b.hi, b.lo = a.n, a.prev, a.hi, a.lo
    for x in (a, b):
        x.bar(115, 120, 114, 118)
    assert (
        kinds(a.bar(113, 116, 111.5, 114)) == kinds(b.bar(113, 116, 111.5, 114)) == [("touch", 1)]
    )

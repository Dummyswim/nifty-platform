"""Ghost Map Phase 3 moon calendar (K-01..K-04, computed, our definitions): lunations on known
dates, IST dates near midnight, Lahiri ayanamsa, and the bias rules."""

import json
from datetime import UTC, date, datetime, time, timedelta

from nifty.engines.ghost_map.moon import CalBias, ayanamsa, elongation, lunar_event, moon_sid
from nifty.timeutil import IST


def ang(a: float, b: float) -> float:
    return abs((a - b + 180) % 360 - 180)


def test_known_lunations() -> None:
    for t, kind, want in (
        (datetime(2024, 1, 11, 11, 57, tzinfo=UTC), "amavasya", 0.0),
        (datetime(2025, 1, 29, 12, 36, tzinfo=UTC), "amavasya", 0.0),
        (datetime(2024, 1, 25, 17, 54, tzinfo=UTC), "purnima", 180.0),
    ):
        assert ang(elongation(t), want) < 1.0
        assert lunar_event(t.astimezone(IST).date()) == kind


def test_event_near_ist_midnight_uses_ist_date() -> None:
    # full moon 2025-01-13 22:27 UTC = 2025-01-14 03:57 IST
    assert lunar_event(date(2025, 1, 14)) == "purnima"
    assert lunar_event(date(2025, 1, 13)) is None


def test_ayanamsa_2024() -> None:
    assert 24.1 <= ayanamsa(datetime(2024, 6, 1, tzinfo=UTC)) <= 24.25


def _open(d: date) -> datetime:
    return datetime.combine(d, time(9, 15), tzinfo=IST)


def _panchak_day(lo: date, want: bool) -> date:
    d = lo
    while (300.0 <= moon_sid(_open(d)) < 360.0) != want:
        d += timedelta(days=1)
    return d


def test_k01_needs_panchak_and_not_a_bottom() -> None:
    p = _panchak_day(date(2025, 1, 1), True)
    bias, note = CalBias().begin(p, c=110.0, low20=100.0)
    assert bias == -1 and note is not None and "K-01" in note
    assert CalBias().begin(p, c=100.5, low20=100.0)[0] == 0  # within 1 % of the 20-session low
    q = _panchak_day(p, False)
    assert CalBias().begin(q, c=110.0, low20=100.0)[0] == 0


def test_k04_higher_high_after_purnima() -> None:
    cb = CalBias()
    p = date(2024, 1, 25)  # Purnima
    days = [p, p + timedelta(days=1), p + timedelta(days=4)]
    cb.begin(days[0], c=100.0, low20=100.0)
    cb.end(days[0], high=100.0)
    cb.begin(days[1], c=100.0, low20=100.0)
    cb.end(days[1], high=105.0)  # a higher high within 3 sessions of Purnima
    bias, note = cb.begin(days[2], c=100.0, low20=100.0)
    assert bias == -1 and note is not None and "K-04" in note


def test_state_round_trips() -> None:
    cb = CalBias()
    p = date(2024, 1, 25)
    cb.begin(p, c=100.0, low20=100.0)
    cb.end(p, high=100.0)
    cb2 = CalBias()
    cb2.load(json.loads(json.dumps(cb.state(), allow_nan=False)))
    d = p + timedelta(days=1)
    assert cb2.begin(d, c=100.0, low20=100.0) == cb.begin(d, c=100.0, low20=100.0)


def test_purnima_on_a_weekend_still_counts() -> None:
    """Review fix: a lunation on a non-session day belongs to the next session."""
    p = date(2025, 1, 1)
    while not (lunar_event(p) == "purnima" and p.weekday() == 6):  # a Sunday Purnima
        p += timedelta(days=1)
    fri, mon, tue = p - timedelta(days=2), p + timedelta(days=1), p + timedelta(days=2)
    cb = CalBias()
    cb.begin(fri, c=100.0, low20=100.0)
    cb.end(fri, high=100.0)
    cb.begin(mon, c=100.0, low20=100.0)
    cb.end(mon, high=105.0)  # higher high on the first session after the Purnima
    bias, note = cb.begin(tue, c=100.0, low20=100.0)
    assert bias == -1 and note is not None and "K-04" in note

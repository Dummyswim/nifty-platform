"""Ghost Map Phase 3 moon calendar (brief P-07, K-01..K-04). Computed, no data and no dependency:
the Moon's longitude from the main terms of Meeus, *Astronomical Algorithms* ch. 47 (about 0.05°),
the Sun's from ch. 25 (low precision), sidereal by the Lahiri ayanamsa (linear: 23.853° at J2000 +
50.29" a year). Accuracy needed: the day. Panchak = Moon sidereal longitude in [300°, 360°) at 09:15
IST (our definition). The bias is only ever a tie-break (P-07), never a trigger or a score item.
"""

import math
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from nifty.timeutil import IST

NaN = float("nan")
# (D, M, M', F multipliers, coefficient in 1e-6 degrees); terms with M carry E = 1 - 0.002516 T
_MOON = (
    (0, 0, 1, 0, 6288774), (2, 0, -1, 0, 1274027), (2, 0, 0, 0, 658314), (0, 0, 2, 0, 213618),
    (0, 1, 0, 0, -185116), (0, 0, 0, 2, -114332), (2, 0, -2, 0, 58793), (2, -1, -1, 0, 57066),
    (2, 0, 1, 0, 53322), (2, -1, 0, 0, 45758), (0, 1, -1, 0, -40923), (1, 0, 0, 0, -34720),
    (0, 1, 1, 0, -30383), (2, 0, 0, -2, 15327), (0, 0, 1, 2, -12528), (0, 0, 1, -2, 10980),
    (4, 0, -1, 0, 10675), (0, 0, 3, 0, 10034), (4, 0, -2, 0, 8548), (2, 1, -1, 0, -7888),
    (2, 1, 0, 0, -6766), (1, 0, -1, 0, -5163), (1, 1, 0, 0, 4987), (2, -1, 1, 0, 4036),
)  # fmt: skip


def _t(t: datetime) -> float:
    """Julian centuries from J2000."""
    return (t.timestamp() / 86400 + 2440587.5 - 2451545.0) / 36525


def moon_lon(t: datetime) -> float:
    """The Moon's tropical longitude, degrees."""
    T = _t(t)
    lp = 218.3164477 + 481267.88123421 * T
    d = math.radians(297.8501921 + 445267.1114034 * T)
    m = math.radians(357.5291092 + 35999.0502909 * T)
    mp = math.radians(134.9633964 + 477198.8675055 * T)
    f = math.radians(93.2720950 + 483202.0175233 * T)
    e = 1 - 0.002516 * T
    s = sum(c * e ** abs(km) * math.sin(kd * d + km * m + kmp * mp + kf * f)
            for kd, km, kmp, kf, c in _MOON)  # fmt: skip
    return (lp + s / 1e6) % 360


def sun_lon(t: datetime) -> float:
    """The Sun's tropical longitude, degrees."""
    T = _t(t)
    l0 = 280.46646 + 36000.76983 * T + 0.0003032 * T * T
    m = math.radians(357.52911 + 35999.05029 * T - 0.0001537 * T * T)
    c = ((1.914602 - 0.004817 * T - 0.000014 * T * T) * math.sin(m)
         + (0.019993 - 0.000101 * T) * math.sin(2 * m) + 0.000289 * math.sin(3 * m))  # fmt: skip
    return (l0 + c) % 360


def ayanamsa(t: datetime) -> float:
    years = (t.timestamp() / 86400 + 2440587.5 - 2451545.0) / 365.25
    return 23.853 + years * 50.29 / 3600


def moon_sid(t: datetime) -> float:
    return (moon_lon(t) - ayanamsa(t)) % 360


def elongation(t: datetime) -> float:
    """Moon minus Sun longitude, degrees: 0 new moon (Amavasya), 180 full moon (Purnima)."""
    return (moon_lon(t) - sun_lon(t)) % 360


def lunar_event(d: date) -> str | None:
    """ "amavasya" / "purnima" when the new / full moon instant falls on IST date `d`."""
    a = datetime.combine(d, time(0), tzinfo=IST).astimezone(UTC)
    e0 = elongation(a)
    e1 = e0 + (elongation(a + timedelta(days=1)) - e0) % 360
    for k in (0.0, 180.0, 360.0, 540.0):
        if e0 <= k < e1:
            return "amavasya" if k % 360 == 0 else "purnima"
    return None


def panchak(d: date) -> bool:
    return 300.0 <= moon_sid(datetime.combine(d, time(9, 15), tzinfo=IST)) < 360.0


class CalBias:
    """Per session: `begin` at the session's first bar close (bias for the session, note), `end`
    when the session is over (its high and close, for K-02 / K-04). Every rule is bearish."""

    def __init__(self) -> None:
        self.prev_high: float | None = None
        self.purnima: date | None = None
        self.since_p = 0  # sessions since the last Purnima
        self.k04_next = False
        self.amavasya: date | None = None
        self.in_win = False
        self.win: list[float] = [NaN, NaN]  # Panchak window's first and last session close
        self.k02_until: date | None = None
        self.k02_armed = False
        self.k03 = False
        self.last_d: date | None = None  # the previous session

    def begin(self, d: date, c: float, low20: float) -> tuple[int, str | None]:
        # lunations since the previous session: one on a weekend or holiday counts for this one
        gap = 1 if self.last_d is None else max(1, (d - self.last_d).days)
        evs = {lunar_event(d - timedelta(days=k)): d - timedelta(days=k) for k in range(gap)}
        self.last_d = d
        if "amavasya" in evs:
            self.amavasya = evs["amavasya"]
        if "purnima" in evs:
            self.purnima = evs["purnima"]
            self.since_p = 0 if evs["purnima"] == d else 1
        elif self.purnima is not None:
            self.since_p += 1
        pk = panchak(d)
        if pk and not self.in_win:
            self.in_win, self.win = True, [NaN, NaN]
            self.k03 = self.amavasya is not None and 0 < (d - self.amavasya).days <= 10
        elif not pk and self.in_win:
            self.in_win, self.k03 = False, False
            self.k02_armed = self.win[0] == self.win[0] and self.win[1] >= self.win[0]
        why = []
        if pk and low20 == low20 and c > 1.01 * low20:
            why.append("K-01 Panchak")
        if self.k02_armed:
            near = [d + timedelta(days=k) for k in (-1, 0, 1)]
            amav = next((x for x in near if lunar_event(x) == "amavasya"), None)
            if amav is not None:
                self.k02_until, self.k02_armed = amav + timedelta(days=1), False
        if self.k02_until is not None:
            if d <= self.k02_until:
                why.append("K-02 failed Panchak, Amavasya")
            else:
                self.k02_until = None
        if self.k04_next:
            why.append("K-04 higher high after Purnima")
            self.k04_next = False
        notes = [*why, *(["K-03 confusing day"] if self.in_win and self.k03 else [])]
        return (-1 if why else 0), ("; ".join(notes) or None)

    def end(self, d: date, high: float, close: float | None = None) -> None:
        if self.in_win and close is not None:
            if self.win[0] != self.win[0]:
                self.win[0] = close
            self.win[1] = close
        if (self.purnima is not None and 1 <= self.since_p <= 3 and self.prev_high is not None
                and high > self.prev_high):  # fmt: skip
            self.k04_next = True
        self.prev_high = high

    def state(self) -> dict[str, Any]:
        def iso(x: date | None) -> str | None:
            return None if x is None else x.isoformat()

        return {"ph": self.prev_high, "p": iso(self.purnima), "sp": self.since_p,
                "k04": self.k04_next, "a": iso(self.amavasya), "in": self.in_win,
                "win": [None if x != x else x for x in self.win], "k02u": iso(self.k02_until),
                "k02a": self.k02_armed, "k03": self.k03, "last": iso(self.last_d)}  # fmt: skip

    def load(self, st: dict[str, Any]) -> None:
        def dt(x: str | None) -> date | None:
            return None if x is None else date.fromisoformat(x)

        self.prev_high, self.purnima, self.since_p = st["ph"], dt(st["p"]), st["sp"]
        self.k04_next, self.amavasya, self.in_win = st["k04"], dt(st["a"]), st["in"]
        self.win = [NaN if x is None else x for x in st["win"]]
        self.k02_until, self.k02_armed, self.k03 = dt(st["k02u"]), st["k02a"], st["k03"]
        self.last_d = dt(st["last"])

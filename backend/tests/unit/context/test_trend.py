"""C23 price-first state: checks, trend, leans, state table, hold, watch text, no lookahead."""

from collections.abc import Callable
from datetime import UTC, datetime, time, timedelta

import pytest

from nifty.context.params import ContextParams
from nifty.context.trend import (
    TrendInputs,
    build_trend,
    buildup,
    lean,
    price_trend,
    raw_state,
    side,
)
from nifty.timeutil import IST

T0 = datetime(2026, 11, 24, 9, 15, tzinfo=IST).astimezone(UTC)
P = ContextParams()


def day(spot: Callable[[int], float], n: int = 120, prev_close: float | None = 26_100.0,
        vol: bool = True, fut: Callable[[int], tuple[float, float]] | None = None) -> TrendInputs:  # fmt: skip
    """n minutes from 09:15, flat bars at spot(i) (+-1 pt high/low), futures volume 1 per minute."""
    ms = [T0 + timedelta(minutes=i) for i in range(n)]
    ohlc = {m: (spot(i), spot(i) + 1, spot(i) - 1, spot(i)) for i, m in enumerate(ms)}
    fc = {m: fut(i)[0] for i, m in enumerate(ms)} if fut else {}
    fo = {m: fut(i)[1] for i, m in enumerate(ms)} if fut else {}
    return TrendInputs(minutes=ms, ohlc=ohlc, fut_vol={m: 1.0 for m in ms} if vol else {},
                       prev_close=prev_close, fut_close=fc, fut_oi=fo)  # fmt: skip


def idx(hh: int, mm: int) -> int:
    return (hh - 9) * 60 + mm - 15


def falling(
    i: int,
) -> float:  # 26050 at the open, 1 pt a minute lower: below range, VWAP, prev close
    return 26_050.0 - i


def scores_of(f: Callable[[int], float | None], n: int = 120) -> dict[int, float | None]:
    return {int((T0 + timedelta(minutes=i)).timestamp()): f(i) for i in range(n)}


def test_side_and_price_trend() -> None:
    assert side(10.0, 0.0, 5.0) == 1 and side(-10.0, 0.0, 5.0) == -1 and side(4.0, 0.0, 5.0) == 0
    assert price_trend([1, 1, 0]) == "UP" and price_trend([-1, -1, -1]) == "DOWN"
    assert price_trend([1, 1, -1]) == "MIXED"  # two up, one against: no direction
    assert price_trend([1, None, 1]) == "UP" and price_trend([1, None, 0]) == "MIXED"
    assert price_trend([1, None, None]) == "n/a"


def test_lean_hysteresis() -> None:
    assert lean(0.6, 0.5) == 1 and lean(-0.6, 0.5) == -1 and lean(0.4, 0.5) == 0
    assert lean(0.4, 0.5, 0.3, held=1) == 1  # held above the exit threshold
    assert lean(0.2, 0.5, 0.3, held=1) == 0 and lean(-0.4, 0.5, 0.3, held=1) == 0
    assert lean(None, 0.5, 0.3, held=1) == 0


def test_state_table() -> None:
    assert raw_state("MIXED", {"iv": 1}) == ("NO_CLEAR_DIRECTION", [])
    assert raw_state("n/a", {"iv": -1}) == ("NO_CLEAR_DIRECTION", [])
    assert raw_state("UP", {"iv": 1, "oi": 0}) == ("BULLISH", [])
    assert raw_state("DOWN", {"iv": 0, "oi": 0}) == ("BEARISH", [])
    assert raw_state("DOWN", {"iv": 1, "oi": -1}) == ("CONFLICT", ["iv"])
    assert raw_state("UP", {"iv": -1, "oi": -1}) == ("CONFLICT", ["iv", "oi"])


def test_buildup_names() -> None:
    assert buildup(-20.0, 5_000.0, 100_000.0) == "short buildup"
    assert buildup(20.0, 5_000.0, 100_000.0) == "long buildup"
    assert buildup(20.0, -5_000.0, 100_000.0) == "short covering"
    assert buildup(-20.0, -5_000.0, 100_000.0) == "long unwinding"
    assert buildup(5.0, 5_000.0, 100_000.0) == "flat" and buildup(None, 1.0, 1.0) is None


def test_bearish_day_checks_range_and_hold() -> None:
    s = build_trend(day(falling), {}, {}, {}, P)
    early = [
        x for x in s if datetime.fromtimestamp(x["t"], UTC).astimezone(IST).time() < time(9, 30)
    ]
    assert len(early) == 15 and all(x["raw_state"] == "NO_CLEAR_DIRECTION" for x in early)
    assert all(x["range_high"] is None and x["checks"]["range"] == 0 for x in early)
    x = s[idx(9, 30)]
    assert x["range_high"] == 26_051.0 and x["range_low"] == 26_035.0  # 09:15-09:29 hi/lo
    # 26035 sits on the range low (inside); a minute later it is below
    assert x["checks"] == {"prev_close": -1, "range": 0, "vwap": -1} and x["price_trend"] == "DOWN"
    assert s[idx(9, 31)]["checks"]["range"] == -1
    assert x["raw_state"] == "BEARISH" and x["state"] == "NO_CLEAR_DIRECTION"
    # confirmed only once the raw state held state_hold (10) minutes: 09:30..09:39
    assert s[idx(9, 38)]["state"] == "NO_CLEAR_DIRECTION"
    y = s[idx(9, 39)]
    assert y["state"] == "BEARISH" and y["state_since"] == x["t"] and y["raw_since"] == x["t"]
    # one line: when it confirms and the nearest price move that stops it (VWAP ~8 pts away)
    assert len(x["watch"]) == 1
    assert x["watch"] == ["BEARISH confirms at 09:40 unless price gets back above VWAP 26,042"]


def test_short_runs_never_confirm() -> None:
    # price pokes above VWAP for 5 minutes at a time: the raw state changes, the shown one waits
    def poke(i: int) -> float:
        return 26_100.0 if 30 <= i < 35 or 60 <= i < 65 else falling(i)

    s = build_trend(day(poke), {}, {}, {}, P)
    assert {x["raw_state"] for x in s[30:35]} != {"BEARISH"}
    assert all(x["state"] in ("NO_CLEAR_DIRECTION", "BEARISH") for x in s)
    changes = sum(1 for a, b in zip(s, s[1:], strict=False) if a["state"] != b["state"])
    assert changes == 1  # NO_CLEAR -> BEARISH once; the pokes never hold 10 minutes


def test_conflict_and_options_never_override_price() -> None:
    up_sellers = scores_of(lambda i: 0.8)  # sellers lean UP all day
    s = build_trend(day(falling), {"iv": up_sellers}, {}, {"iv": 0.5}, P, {"iv": 0.3})
    x = s[idx(9, 45)]
    assert (
        x["raw_state"] == "CONFLICT" and x["conflict_rules"] == ["iv"] and x["leans"] == {"iv": 1}
    )
    assert x["watch"] == ["BEARISH if OI+IV score falls below +0.50 (now +0.80)"]
    flat = build_trend(day(lambda i: 26_000.0), {"iv": up_sellers}, {}, {"iv": 0.5}, P)
    assert all(y["raw_state"] == "NO_CLEAR_DIRECTION" for y in flat)  # a lean alone: no direction


def test_watch_is_one_line_per_state() -> None:
    s = build_trend(day(falling), {"oi": scores_of(lambda i: -0.1)}, {}, {"oi": 0.25}, P)
    x = s[idx(10, 0)]
    assert x["state"] == "BEARISH" and x["raw_state"] == "BEARISH"
    # spot 26,005, below all three: crossing VWAP (~26,028) alone leaves only one check DOWN
    (w,) = x["watch"]
    assert w.startswith("NO CLEAR DIRECTION if price gets above VWAP 26,02")
    assert w.endswith(" · CONFLICT if sellers turn UP") and "prev close" not in w
    # spot on VWAP and inside the range, below prev close: one level per side, nearer side first
    (mixed,) = build_trend(day(lambda i: 26_000.0), {}, {}, {}, P)[idx(10, 0)]["watch"]
    assert mixed == (
        "BEARISH if price drops below VWAP 26,000 · BULLISH if price gets above prev close 26,100"
    )
    up = scores_of(lambda i: 0.8)
    (lean,) = build_trend(day(lambda i: 26_000.0), {"iv": up}, {}, {"iv": 0.5}, P)[idx(10, 0)][
        "watch"
    ]
    assert lean.endswith(" · sellers lean UP, so BEARISH would show CONFLICT")


def test_watch_before_0930_names_the_time_not_met_checks() -> None:
    x = build_trend(day(lambda i: 26_050.0 - 20 * i), {}, {}, {}, P)[idx(9, 20)]
    assert x["price_trend"] == "DOWN" and x["raw_state"] == "NO_CLEAR_DIRECTION"
    assert x["watch"] == ["No direction before 09:30 (opening range) · price now leans DOWN"]
    flat = build_trend(day(lambda i: 26_000.0), {}, {}, {}, P)[idx(9, 20)]["watch"]
    assert flat == ["No direction before 09:30 (opening range)"]


def test_vwap_na_without_futures_volume() -> None:
    s = build_trend(day(falling, vol=False), {}, {}, {}, P)
    x = s[idx(10, 0)]
    assert x["vwap"] is None and x["checks"]["vwap"] is None and x["price_trend"] == "DOWN"
    s = build_trend(day(falling, vol=False, prev_close=None), {}, {}, {}, P)
    assert s[idx(10, 0)]["price_trend"] == "n/a"
    assert "Price checks n/a" in s[idx(10, 0)]["watch"][0]


def test_futures_buildup_since_open() -> None:
    s = build_trend(day(falling, fut=lambda i: (26_100.0 - i, 100_000.0 + 100 * i)), {}, {}, {}, P)
    assert s[0]["fut_build"] == "flat" and s[idx(10, 0)]["fut_build"] == "short buildup"
    assert s[idx(10, 0)]["fut_px_chg_pts"] == pytest.approx(-45.0)


def test_no_lookahead() -> None:
    inp = day(falling)
    sc = {"iv": scores_of(lambda i: 0.8 if i % 20 < 10 else -0.2)}
    full = build_trend(inp, sc, {}, {"iv": 0.5}, P, {"iv": 0.3})
    for k in (20, 47, 90):
        part = TrendInputs(minutes=inp.minutes[:k], ohlc=inp.ohlc, fut_vol=inp.fut_vol,
                           prev_close=inp.prev_close, fut_close={}, fut_oi={})  # fmt: skip
        assert build_trend(part, sc, {}, {"iv": 0.5}, P, {"iv": 0.3}) == full[:k]

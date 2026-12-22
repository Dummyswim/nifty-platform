"""X-10 helper: each heavyweight's own weekly ladder zones (as Nifty's); a stock is at weekly resistance
when its bar overlaps its weekly supply or supply-target zone; no zones before warm-up; no data: n/a."""

import json
from datetime import date, timedelta

from nifty.engines.ghost_map.x10 import HeavyRes

OHLC = tuple[float, float, float, float]


def make() -> HeavyRes:
    return HeavyRes(d_atr_len=20, d_slope=0.69, w_atr_len=5, w_slope=0.68, method="rma",
                    vp_bin_pts=5.0)  # fmt: skip


def days(n: int, start: date = date(2024, 1, 3)) -> list[str]:
    """n weekdays from a Wednesday (the first week is partial)."""
    out: list[str] = []
    d = start
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += timedelta(days=1)
    return out


def quiet(px: float) -> OHLC:
    return (px, px + 10, px - 10, px)


def warm(hr: HeavyRes, n: int, px: dict[str, float]) -> list[list[str] | None]:
    return [hr.step(d, {s: quiet(p) for s, p in px.items()}) for d in days(n)]


def test_no_zones_before_warmup() -> None:
    hr = make()
    got = warm(hr, 27, {"TCS": 4000.0})  # partial week + 5 whole weeks: still no weekly ATR value
    assert all(g == [] for g in got)


def test_at_res_when_bar_touches_weekly_supply() -> None:
    hr = make()
    ds = days(60)
    for d in ds[:-1]:
        hr.step(d, {"TCS": quiet(4000.0)})
    z = hr.trk["TCS"].week_zones
    assert z is not None
    lo, hi = z["supply"]
    nxt = (date.fromisoformat(ds[-1]) + timedelta(days=1)).isoformat()  # same week, a new day
    assert hr.step(nxt, {"TCS": (lo - 1, (lo + hi) / 2, lo - 1, lo)}) == ["TCS"]
    assert hr.step(nxt, {"TCS": (3990.0, 3995.0, 3985.0, 3990.0)}) == []


def test_each_stock_has_its_own_zones() -> None:
    hr = make()
    ds = days(60)
    for d in ds:
        hr.step(d, {"TCS": quiet(4000.0), "INFY": quiet(1500.0)})
    zt, zi = hr.trk["TCS"].week_zones, hr.trk["INFY"].week_zones
    assert zt is not None and zi is not None
    top = zt["supply_target"][1]
    below = (1490.0, 1492.0, 1488.0, 1490.0)  # under INFY's own supply zones
    assert hr.step(ds[-1], {"TCS": (top, top, top - 1, top), "INFY": below}) == ["TCS"]


def test_empty_input_is_na() -> None:
    assert make().step("2024-01-03", {}) is None


def test_state_round_trips() -> None:
    hr = make()
    warm(hr, 40, {"TCS": 4000.0, "INFY": 1500.0})
    st = json.loads(json.dumps(hr.state(), allow_nan=False))
    hr2 = make()
    hr2.load(st)
    more = days(60)[40:]
    a = [hr.step(d, {"TCS": quiet(4050.0), "INFY": quiet(1490.0)}) for d in more]
    b = [hr2.step(d, {"TCS": quiet(4050.0), "INFY": quiet(1490.0)}) for d in more]
    assert a == b


def test_stock_missing_the_sessions_first_bar_sits_out_that_session() -> None:
    """Minor fix: a stock without a bar on the session's first chart bar is not fed that session, so
    its day / week open never comes from a later bar."""
    hr = make()
    ds = days(60)
    for d in ds:
        hr.step(d, {"TCS": quiet(4000.0), "INFY": quiet(1500.0)}, new_day=True)
    z = hr.trk["TCS"].week_zones
    assert z is not None
    nxt = (date.fromisoformat(ds[-1]) + timedelta(days=3)).isoformat()  # next Monday
    hr.step(nxt, {"INFY": quiet(1500.0)}, new_day=True)  # TCS has no bar at the open
    lo, hi = z["supply"]
    assert "TCS" not in (hr.step(nxt, {"TCS": (lo, hi, lo, lo), "INFY": quiet(1500.0)}) or [])
    assert hr.trk["TCS"].day == ds[-1]  # TCS was not fed on the session it missed the open of
    later = (date.fromisoformat(nxt) + timedelta(days=1)).isoformat()
    hr.step(later, {"TCS": quiet(4000.0)}, new_day=True)
    assert hr.trk["TCS"].day == later  # back the next session it opens with

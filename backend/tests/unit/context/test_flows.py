from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta

from nifty.context.flows import AGAINST, QUIET, WITH, FlowParams, build_flows
from nifty.context.params import ContextParams
from nifty.context.series import DayInputs, OptSeries
from nifty.timeutil import IST

DAY = date(2026, 11, 24)
EXP = date(2026, 11, 26)
STRIKES = [25700.0 + 50 * j for j in range(13)]  # 25700 .. 26300
T0 = datetime(2026, 11, 24, 9, 15, tzinfo=IST).astimezone(UTC)
P = ContextParams()  # strikes = 3: reach is 4 steps = 200 points
BASE = 100_000.0
Oi = Callable[[int], float | None]


def flat(i: int) -> float | None:
    return BASE


def falling(i: int) -> float:  # 30 points lower after the 30-minute window
    return 26000.0 - i


def make_day(
    *,
    spot: Callable[[int], float | None] = lambda i: 26000.0,
    oi: dict[tuple[float, bool], Oi] | None = None,
    n: int = 45,
    prev_oi: float | None = BASE,
    expiries: tuple[date, ...] = (EXP,),
) -> DayInputs:
    """n minutes from 09:15 IST. oi[(strike, is_call)](i) is that leg's OI at minute i (None =
    no tick); every other leg sits flat at BASE. Closes are empty: flows read OI and spot only."""
    oi = oi or {}
    minutes = [T0 + timedelta(minutes=i) for i in range(n)]
    options = []
    for k in STRIKES:
        for is_call in (True, False):
            fn = oi.get((k, is_call), flat)
            series = {m: v for i, m in enumerate(minutes) if (v := fn(i)) is not None}
            options.append(OptSeries(k, is_call, EXP, {}, series, None, prev_oi))
    return DayInputs(
        day=DAY, minutes=minutes,
        spot={m: s for i, m in enumerate(minutes) if (s := spot(i)) is not None},
        prev_spot_close=None, prev_session_close_at=None, vix={}, vix_prior_closes=[],
        own_iv={}, rv=None, r=None, max_stale_s=60.0, expiries=list(expiries), options=options,
        window_steps=5,
    )  # fmt: skip


def test_put_oi_added_and_call_oi_removed_lean_up() -> None:
    inp = make_day(oi={
        (26000.0, False): lambda i: BASE + 2000 * i,
        (26000.0, True): lambda i: BASE - 1000 * i,
    })  # fmt: skip
    expiry, st = build_flows(inp, P)
    f = st[10]["recent"]
    assert expiry == EXP and st[10]["na_reason"] is None
    assert (f["put_added"], f["call_removed"]) == (20_000.0, 10_000.0)
    assert (f["put_removed"], f["call_added"]) == (0.0, 0.0)
    assert f["score"] == 1.0 and f["size_pct"] is not None and f["size_pct"] > 3.0
    assert f["lean"] == 1 and st[10]["day"]["lean"] == 1


def test_call_oi_added_leans_down() -> None:
    st = build_flows(make_day(oi={(26000.0, True): lambda i: BASE + 3000 * i}), P)[1]
    assert st[10]["recent"]["score"] == -1.0 and st[10]["recent"]["lean"] == -1


def test_step_from_yesterdays_last_oi_is_not_todays_flow() -> None:
    """Yesterday's last OI was half of today's first: the legs have not moved today."""
    st = build_flows(make_day(prev_oi=BASE / 2), P)[1]
    assert st[20]["day"]["score"] is None and st[20]["day"]["lean"] == 0
    assert st[20]["day"]["size_pct"] == 0.0
    assert all(x["ce_day"] == 0.0 and x["pe_day"] == 0.0 for x in st[20]["levels"])


def test_day_flow_does_not_jump_when_the_atm_strike_changes() -> None:
    """Puts are written at 26000 in the first minutes; later spot drifts from 26020 to 26030, so
    the ATM strike becomes 26050. Nothing traded then, so the day's flow must not move."""
    inp = make_day(
        spot=lambda i: 26020.0 if i < 20 else 26030.0,
        oi={(26000.0, False): lambda i: BASE + 4000 * min(i, 5)},
    )
    st = build_flows(inp, P)[1]
    before, after = st[19]["day"], st[21]["day"]
    assert before["put_added"] == after["put_added"] > 0
    assert before["score"] == after["score"] == 1.0
    assert before["size_pct"] is not None and after["size_pct"] is not None
    assert abs(before["size_pct"] - after["size_pct"]) < 0.1


def test_one_sided_but_small_flow_shows_no_lean() -> None:
    st = build_flows(make_day(oi={(26000.0, False): lambda i: BASE + 50 * min(i, 10)}), P)[1]
    f = st[15]["recent"]
    assert f["score"] == 1.0 and f["size_pct"] is not None and f["size_pct"] < 3.0
    assert f["lean"] == 0


def test_weight_falls_with_distance_from_spot() -> None:
    def added(strike: float) -> float:
        st = build_flows(make_day(oi={(strike, False): lambda i: BASE + 10_000 * min(i, 1)}), P)[1]
        return st[5]["day"]["put_added"]

    assert added(26000.0) == 10_000.0  # at spot
    assert added(25850.0) == 2_500.0  # 150 points away, reach 200
    assert added(25800.0) == 0.0  # at the edge of reach


def test_flow_against_a_price_move_is_flagged_and_timed() -> None:
    up: dict[tuple[float, bool], Oi] = {
        (26000.0, False): lambda i: BASE + 2000 * i,
        (26000.0, True): lambda i: BASE - 1000 * i,
    }
    st = build_flows(make_day(spot=falling, oi=up), P)[1]
    assert st[29]["vs_price"] is None and st[29]["price_move_pts"] is None  # no reference yet
    assert (st[9]["recent_min"], st[29]["recent_min"], st[44]["recent_min"]) == (10, 30, 30)
    assert st[30]["price_move_pts"] == -30.0
    assert (st[30]["vs_price"], st[30]["against_min"]) == (AGAINST, 1)
    assert (st[33]["vs_price"], st[33]["against_min"]) == (AGAINST, 4)

    down: dict[tuple[float, bool], Oi] = {(26000.0, True): lambda i: BASE + 3000 * i}
    assert build_flows(make_day(spot=falling, oi=down), P)[1][30]["vs_price"] == WITH
    quiet = build_flows(make_day(spot=falling), P)[1][30]
    assert (quiet["vs_price"], quiet["against_min"]) == (QUIET, 0)
    level = build_flows(make_day(oi=up), P)[1][30]
    assert level["vs_price"] is None and level["price_move_pts"] == 0.0  # price inside the band


def test_state_at_a_minute_uses_no_later_data() -> None:
    oi: dict[tuple[float, bool], Oi] = {
        (26000.0, False): lambda i: BASE + 2000 * i,
        (26050.0, True): lambda i: BASE + 900 * i,
    }

    def wobble(i: int) -> float:
        return 26000.0 + (i % 7) * 4.0

    full = build_flows(make_day(spot=wobble, oi=oi, n=45), P)[1]
    cut = build_flows(make_day(spot=wobble, oi=oi, n=31), P)[1]
    assert cut == full[:31]


def test_levels_and_the_strikes_being_built() -> None:
    inp = make_day(
        spot=lambda i: 26010.0,
        oi={
            (26100.0, True): lambda i: BASE + 30_000 * min(i, 1),
            (26050.0, True): lambda i: BASE + 10_000 * min(i, 1),
            (25950.0, True): lambda i: BASE + 50_000 * min(i, 1),  # in the money: not resistance
            (25950.0, False): lambda i: BASE + 25_000 * min(i, 1),
            (25900.0, False): lambda i: BASE + 5_000 * min(i, 1),
            (26050.0, False): lambda i: BASE + 60_000 * min(i, 1),  # in the money: not support
        },
    )
    s = build_flows(inp, P)[1][10]
    assert s["resistance"] == {"strike": 26100.0, "added": 30_000.0}
    assert s["support"] == {"strike": 25950.0, "added": 25_000.0} and not s["edge"]
    assert [x["strike"] for x in s["levels"]] == [25850.0 + 50 * j for j in range(8)]
    lvl = {x["strike"]: x for x in s["levels"]}
    assert (lvl[26100.0]["ce_day"], lvl[26100.0]["ce_recent"]) == (30_000.0, 30_000.0)
    assert lvl[26100.0]["pe_day"] == 0.0
    late = build_flows(inp, P, FlowParams(window=5))[1][10]  # the add is older than 5 minutes
    assert {x["strike"]: x["ce_recent"] for x in late["levels"]}[26100.0] == 0.0
    assert build_flows(make_day(spot=lambda i: 26250.0), P)[1][5]["edge"]  # reach to 26450 > 26300


def test_stale_leg_is_counted_when_it_returns_and_missing_inputs_are_named() -> None:
    gap = make_day(oi={(26000.0, False): lambda i: None if 5 <= i < 10 else BASE + 2000 * i})
    st = build_flows(gap, P)[1]
    assert st[9]["day"]["put_added"] == 8_000.0  # nothing new while the leg is stale
    assert st[10]["day"]["put_added"] == 20_000.0  # the whole change on its return
    none, st = build_flows(make_day(expiries=()), P)
    assert none is None and st[3]["na_reason"] == "no recorded option expiry for this day"
    # spot is carried for max_stale_s (one minute), then the minute has no reading
    no_spot = build_flows(make_day(spot=lambda i: None if 4 <= i < 7 else 26000.0), P)[1]
    assert no_spot[4]["na_reason"] is None
    assert (no_spot[6]["na_reason"], no_spot[6]["levels"]) == ("no spot data", [])
    assert no_spot[7]["na_reason"] is None

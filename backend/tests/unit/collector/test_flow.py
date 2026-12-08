"""Buy/sell classification of futures ticks (C21): quote rule, tick rule, resets."""

from datetime import UTC, datetime, timedelta

from nifty.marketdata.flow import FlowClassifier, FlowTick, classify, sign_trade

T0 = datetime(2026, 12, 1, 4, 0, tzinfo=UTC)  # 09:30 IST


def tk(
    sec: int, px: float, vol: float, bid: float | None = None, ask: float | None = None
) -> FlowTick:
    return FlowTick(T0 + timedelta(seconds=sec), px, vol, bid, ask)


def test_quote_rule_uses_the_prior_quote() -> None:
    assert sign_trade(100.5, 100.0, 100.0, 100.5, 0) == 1  # at the ask: buy
    assert sign_trade(100.0, 100.5, 100.0, 100.5, 0) == -1  # at the bid: sell
    assert sign_trade(101.0, 101.0, 100.0, 100.5, -1) == 1  # through the ask, even if unchanged


def test_inside_the_spread_falls_back_to_the_tick_rule() -> None:
    assert sign_trade(100.25, 100.2, 100.0, 100.5, -1) == 1
    assert sign_trade(100.25, 100.3, 100.0, 100.5, 1) == -1
    assert sign_trade(100.25, 100.25, 100.0, 100.5, -1) == -1  # zero tick: last direction


def test_tick_rule_without_depth() -> None:
    assert sign_trade(10.0, 9.0, None, None, 0) == 1
    assert sign_trade(9.0, 10.0, None, 9.5, 0) == -1  # one side missing: no quote rule
    assert sign_trade(9.0, 9.0, None, None, 0) == 0


def test_volume_is_the_rise_of_cumulative_volume_and_the_first_tick_is_a_baseline() -> None:
    got = classify([
        tk(0, 100.0, 5000, 99.95, 100.0),  # baseline (pre-open volume)
        tk(1, 100.0, 5010, 99.95, 100.0),  # at prior ask: buy 10
        tk(2, 99.95, 5030, 99.95, 100.0),  # at prior bid: sell 20
        tk(3, 99.95, 5030, 99.95, 100.0),  # no trade
        tk(61, 99.97, 5034),  # next minute, inside the prior spread, uptick: buy 4
    ])  # fmt: skip
    assert got == {T0: (10.0, 20.0), T0 + timedelta(minutes=1): (4.0, 0.0)}


def test_unsigned_volume_is_split_and_a_new_day_resets() -> None:
    fc = FlowClassifier()
    for t in [tk(0, 50.0, 100), tk(1, 50.0, 110)]:  # no quote, no tick, no direction yet
        fc.add(t)
    assert fc.minutes[T0] == [5.0, 5.0]
    nxt = FlowTick(T0 + timedelta(days=1), 60.0, 20.0)  # cumulative volume restarts
    fc.add(nxt)
    fc.add(FlowTick(T0 + timedelta(days=1, seconds=1), 61.0, 25.0))
    assert fc.minutes[T0 + timedelta(days=1)] == [5.0, 0.0]


def test_missing_volume_is_ignored() -> None:
    assert classify([tk(0, 1.0, 10), FlowTick(T0 + timedelta(seconds=1), 2.0, None)]) == {}

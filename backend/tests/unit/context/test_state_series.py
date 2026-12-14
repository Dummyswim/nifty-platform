"""The state series the API serves: the price state with the writer flows beside it."""

from nifty.api.context_routes import state_series
from nifty.context.flows import AGAINST, FlowParams
from nifty.context.params import ContextParams
from nifty.context.trend import build_trend
from tests.unit.context.test_flows import BASE, EXP, make_day
from tests.unit.context.test_trend import day, falling, idx

P = ContextParams()


def test_writers_against_price_are_reported_and_never_change_the_state() -> None:
    """Price falls a point a minute while puts are written at the money: the state is BEARISH
    (it used to become CONFLICT), and the flows say writers lean UP against the move."""
    n = 60
    opt = make_day(spot=falling, n=n, oi={(26000.0, False): lambda i: BASE + 3000 * i})
    tin = day(falling, n=n)
    expiry, series = state_series(opt, tin, P, FlowParams())
    assert expiry == EXP
    assert [s.state for s in series] == [s["state"] for s in build_trend(tin, P)]
    x = series[idx(10, 0)]
    assert x.state == "BEARISH" and x.writers is not None
    assert x.writers.recent.lean == 1 and x.writers.vs_price == AGAINST
    assert x.writers.against_min == 16  # since 09:45, the first minute with a 30-minute move

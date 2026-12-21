"""`research.ghost_map` step 1b on the engine: trades, day rules, events, restart, map unchanged."""

from collections import defaultdict
from datetime import date
from typing import Any

import pytest

from nifty.contracts import Bar
from nifty.engines.ghost_map.params import GhostParams
from nifty.engines.runner import RunResult, run_with_restart
from nifty.timeutil import IST
from tests.helpers import CAL
from tests.unit.engines.ghost_map.test_engine import EID, INDEX, Flow, market, run

SETUPS_OFF = {k: False for k in GhostParams.model_fields if k.startswith("use_")}
# a random walk rarely gives GTI's three confirmations: the tests lower the bar to see trades
LOW: dict[str, Any] = {"min_conf": 1}
LOOSE: dict[str, Any] = LOW | {"one_side": False, "max_trades": 99}


@pytest.fixture(scope="module")
def mkt() -> tuple[list[Bar], Flow]:
    return market(45, seed=5, flow_days=3)


@pytest.fixture(scope="module")
def dflt(mkt: tuple[list[Bar], Flow]) -> RunResult:
    return run(mkt[0], mkt[1], **LOW)


def ev(r: RunResult, kind: str | None = None) -> list[tuple[Any, ...]]:
    """Events without their run identity (ids, hashes, source)."""
    return [(e.event_type, e.bar_start_utc, e.payload) for e in r.events
            if kind is None or e.event_type == kind]  # fmt: skip


def per_day(r: RunResult) -> dict[date, list[Any]]:
    out: dict[date, list[Any]] = defaultdict(list)
    for t in r.trades:
        out[CAL.session_date(t.entry_time)].append(t)
    return out


def test_defaults_on_a_random_walk_find_no_three_confirmations(
    mkt: tuple[list[Bar], Flow],
) -> None:
    r = run(mkt[0], mkt[1])
    assert not r.trades
    no = [e.payload for e in r.events if e.event_type == "no_trade"]
    assert any(x.startswith("N-03") for n in no for x in n["reasons"])


def test_trades_keep_the_gti_day_rules(dflt: RunResult) -> None:
    assert dflt.trades
    for _, ts in per_day(dflt).items():
        assert len(ts) <= 2
        assert len({t.side for t in ts}) == 1
        for t in ts:
            m = t.entry_time.astimezone(IST)
            assert (9, 15) <= (m.hour, m.minute) < (11, 15)
    for t in dflt.trades:
        assert t.engine_id == EID and t.bars_held >= 1
        assert any(f.startswith("setup=") for f in t.flags)
        assert any(f.startswith("proxy=") for f in t.flags)


def test_looser_day_rules_allow_more(mkt: tuple[list[Bar], Flow], dflt: RunResult) -> None:
    loose = run(mkt[0], mkt[1], **LOOSE)
    assert len(loose.trades) > len(dflt.trades)
    assert any(len(ts) > 2 or len({t.side for t in ts}) > 1 for ts in per_day(loose).values())


def test_signal_and_no_trade_events(dflt: RunResult) -> None:
    sig = [e.payload for e in dflt.events if e.event_type == "signal"]
    no = [e.payload for e in dflt.events if e.event_type == "no_trade"]
    assert sig and no
    keys = {"setup", "side", "trigger", "stop", "target", "score", "items", "proxy", "kind"}
    assert all(keys <= set(s) for s in sig)
    assert all(n["reasons"] and n["setup"] for n in no)
    assert any(p["score"] is not None for _, p in dflt.plots)


def test_setups_off_leave_the_1a_map_unchanged(mkt: tuple[list[Bar], Flow],
                                               dflt: RunResult) -> None:  # fmt: skip
    off = run(mkt[0], mkt[1], **(LOW | SETUPS_OFF))
    assert not off.trades
    keep = [o for o in dflt.overlays if not o.id.startswith(("gm:sig:", "gm:tr:"))]
    assert keep == off.overlays
    assert ev(dflt, "state") == ev(off, "state")
    strip = [{k: v for k, v in p.items() if k != "score"} for _, p in dflt.plots]
    assert strip == [{k: v for k, v in p.items() if k != "score"} for _, p in off.plots]


def test_restart_inside_a_trade_matches_batch(mkt: tuple[list[Bar], Flow],
                                              dflt: RunResult) -> None:  # fmt: skip
    bars, ff = mkt
    t = dflt.trades[len(dflt.trades) // 2]
    cut = next(i for i, b in enumerate(bars) if b.bar_start_utc >= t.entry_time) + 4
    rs = run_with_restart(EID, LOW, bars, "3m", cut=cut, instrument=INDEX, calendar=CAL,
                          fut_flow_1m=ff)  # fmt: skip
    assert rs.trades == dflt.trades
    assert ev(rs) == ev(dflt) and rs.panel == dflt.panel


def test_one_minute_chart_trades_without_sub_bars() -> None:
    bars, _ = market(25, seed=5)
    r = run(bars, None, "1m", **LOOSE)
    assert r.panel is not None and not any("error" in x["label"].lower() for x in r.panel["rows"])


def test_panel_shows_the_day_and_the_last_signal(dflt: RunResult) -> None:
    assert dflt.panel is not None
    rows = {r["label"]: r["value"] for r in dflt.panel["rows"]}
    assert "Today" in rows and "/ 2 trades" in rows["Today"]
    assert "Last signal" in rows and "Position" in rows
    assert "trades come in step 1b" not in str(rows)

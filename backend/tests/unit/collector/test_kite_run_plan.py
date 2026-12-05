from datetime import UTC, date, datetime
from itertools import count

from nifty.collector.kite_run import enabled_engines, plan_feeds
from nifty.contracts import Instrument
from nifty.underlyings import UNDERLYINGS, get

NOW = datetime(2026, 11, 26, 5, 0, tzinfo=UTC)  # Thu 10:30 IST
NIFTY_PREFS = {
    "indicators": {
        "pine.nvs_scalper": {"enabled": True, "params": {"len": 9}},
        "research.distance_entry_v1": {"enabled": True, "params": {"target_pts": 10}},
        "balu.v1": {"enabled": False},
    }
}
_TOKENS = count(1000)  # deterministic, unique option tokens


def _idx(sym: str, exchange: str, token: int | None = 1) -> Instrument:
    return Instrument(
        instrument_id=f"kite:{exchange}:{sym}",
        provider="kite",
        provider_token=token,
        exchange=exchange,
        segment="INDICES",
        instrument_type="INDEX",
        tradingsymbol=sym,
    )


def _fut(u: str, exchange: str, expiry: date) -> Instrument:
    return Instrument(
        instrument_id=f"kite:{exchange}:{u}FUT",
        provider="kite",
        provider_token=50,
        exchange=exchange,
        instrument_type="FUT",
        tradingsymbol=f"{u}FUT",
        underlying=u,
        expiry=expiry,
    )


def _opts(u: str, exchange: str, base: float, step: float, expiry: date) -> list[Instrument]:
    out = []
    for k in range(-6, 7):
        strike = base + k * step
        for t in ("CE", "PE"):
            out.append(
                Instrument(
                    instrument_id=f"kite:{exchange}:{u}{strike:g}{t}",
                    provider="kite",
                    provider_token=next(_TOKENS),
                    exchange=exchange,
                    instrument_type=t,
                    tradingsymbol=f"{u}{strike:g}{t}",
                    underlying=u,
                    expiry=expiry,
                    strike=strike,
                    option_type=t,
                )
            )
    return out


def test_enabled_engines_nifty_unchanged() -> None:
    assert enabled_engines(NIFTY_PREFS, get("NIFTY")) == {
        "pine.nvs_scalper": {"len": 9},
        "research.distance_entry_v1": {"target_pts": 10},
    }
    assert enabled_engines({}, get("NIFTY")) == {"pine.nvs_scalper": {}}


def test_enabled_engines_sensex_defaults_to_nvs() -> None:
    assert enabled_engines(NIFTY_PREFS, get("SENSEX")) == {"pine.nvs_scalper": {}}


def test_enabled_engines_sensex_research_overrides() -> None:
    prefs = {"indicators.SENSEX": {"research.distance_entry_v1": {"enabled": True}}}
    got = enabled_engines(prefs, get("SENSEX"))
    assert got["research.distance_entry_v1"] == {"target_pts": 30, "stop_pts": 36}
    saved = {
        "indicators.SENSEX": {
            "research.distance_entry_v1": {"enabled": True, "params": {"stop_pts": 40}}
        }
    }
    got = enabled_engines(saved, get("SENSEX"))
    assert got["research.distance_entry_v1"] == {"target_pts": 30, "stop_pts": 40}
    # the frozen registry is never mutated
    assert UNDERLYINGS["SENSEX"].engine_overrides["research.distance_entry_v1"] == {
        "target_pts": 30,
        "stop_pts": 36,
    }


EXP = date(2026, 12, 1)
NIFTY_OPTS = _opts("NIFTY", "NFO", 26000, 50, EXP)
SENSEX_OPTS = _opts("SENSEX", "BFO", 85000, 100, date(2026, 12, 3))


def test_plan_skips_missing_underlying() -> None:
    ins = [_idx("NIFTY 50", "NSE", 1), _fut("NIFTY", "NFO", date(2026, 12, 29))]
    plans = plan_feeds(ins, NIFTY_OPTS + SENSEX_OPTS, NIFTY_PREFS, NOW)
    assert [p.u.name for p in plans] == ["NIFTY"]
    p = plans[0]
    assert p.index.instrument_id == "kite:NSE:NIFTY 50"
    assert p.future is not None and p.future.underlying == "NIFTY"
    assert p.engines == enabled_engines(NIFTY_PREFS, get("NIFTY"))
    assert p.planner is not None
    assert {o.underlying for o in p.planner.options} == {"NIFTY"}


def test_plan_skips_index_without_token() -> None:
    ins = [_idx("NIFTY 50", "NSE", 1), _idx("SENSEX", "BSE", None)]
    assert [p.u.name for p in plan_feeds(ins, [], {}, NOW)] == ["NIFTY"]


def test_plan_both_underlyings_isolated() -> None:
    ins = [
        _idx("NIFTY 50", "NSE", 1),
        _idx("SENSEX", "BSE", 2),
        _fut("SENSEX", "BFO", date(2026, 12, 24)),
    ]
    plans = plan_feeds(ins, NIFTY_OPTS + SENSEX_OPTS, {}, NOW)
    by = {p.u.name: p for p in plans}
    assert list(by) == ["NIFTY", "SENSEX"]
    assert by["NIFTY"].future is None
    assert by["SENSEX"].future is not None and by["SENSEX"].future.underlying == "SENSEX"
    for name, p in by.items():
        assert p.planner is not None
        assert {o.underlying for o in p.planner.options} == {name}
    np, sp = by["NIFTY"].planner, by["SENSEX"].planner
    assert np is not None and sp is not None
    assert np.expiries == [EXP]
    assert sp.expiries == [date(2026, 12, 3)]
    add, _ = sp.update(85010) or ([], [])
    assert add and {o.underlying for o in add} == {"SENSEX"}


def test_plan_record_off_has_no_planner() -> None:
    ins = [_idx("NIFTY 50", "NSE", 1), _idx("SENSEX", "BSE", 2)]
    plans = plan_feeds(ins, NIFTY_OPTS + SENSEX_OPTS, {"options.record": False}, NOW)
    assert [p.planner for p in plans] == [None, None]


def test_no_underlying_no_plans() -> None:
    assert plan_feeds([_idx("INDIA VIX", "NSE", 9)], NIFTY_OPTS, {}, NOW) == []


def test_plan_records_next_month_nifty_future_only() -> None:
    ins = [
        _idx("NIFTY 50", "NSE", 1),
        _idx("SENSEX", "BSE", 2),
        _fut("NIFTY", "NFO", date(2027, 1, 26)),
        _fut("NIFTY", "NFO", date(2026, 12, 29)),
        _fut("NIFTY", "NFO", date(2027, 2, 23)),
        _fut("SENSEX", "BFO", date(2026, 12, 24)),
        _fut("SENSEX", "BFO", date(2027, 1, 28)),
    ]
    by = {p.u.name: p for p in plan_feeds(ins, NIFTY_OPTS + SENSEX_OPTS, {}, NOW)}
    n = by["NIFTY"]
    assert n.future is not None and n.future.expiry == date(2026, 12, 29)
    assert n.next_future is not None and n.next_future.expiry == date(2027, 1, 26)
    assert by["SENSEX"].next_future is None

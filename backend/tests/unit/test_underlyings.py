from nifty import underlyings as u
from nifty.contracts import Instrument


def _ins(sym: str, **kw: object) -> Instrument:
    return Instrument(instrument_id=sym, provider="kite", tradingsymbol=sym, **kw)  # type: ignore[arg-type]


def test_get_known_and_fallback() -> None:
    assert u.get("SENSEX").deriv_exchange == "BFO"
    assert u.get("NIFTY").deriv_exchange == "NFO"
    assert u.get(None).name == "NIFTY"
    assert u.get("X").name == "NIFTY"


def test_registry_values() -> None:
    assert list(u.UNDERLYINGS) == ["NIFTY", "SENSEX"]
    n, s = u.UNDERLYINGS["NIFTY"], u.UNDERLYINGS["SENSEX"]
    assert (n.index_symbol, n.index_exchange, n.prefs_key) == ("NIFTY 50", "NSE", "indicators")
    assert (n.research_experiments, n.research_stop_pts, dict(n.engine_overrides)) == (
        (10, 20),
        12,
        {},
    )
    assert (s.index_symbol, s.index_exchange, s.prefs_key) == ("SENSEX", "BSE", "indicators.SENSEX")
    assert (s.research_experiments, s.research_stop_pts) == ((30, 60), 36)
    assert s.engine_overrides == {"research.distance_entry_v1": {"target_pts": 30, "stop_pts": 36}}


def test_of_instrument() -> None:
    opt = _ins("SENSEX25DEC85000CE", instrument_type="CE", underlying="SENSEX")
    assert u.of_instrument(opt).name == "SENSEX"
    assert u.of_instrument(_ins("SENSEX", instrument_type="INDEX")).name == "SENSEX"
    assert u.of_instrument(_ins("NIFTY 50")).name == "NIFTY"
    assert u.of_instrument(_ins("OTHER")).name == "NIFTY"

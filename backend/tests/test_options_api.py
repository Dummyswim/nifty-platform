"""Options API on a seeded nifty_test with the SYNTHETIC fixture, and the paper backtest."""

import importlib.util
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from nifty.contracts import Bar, Instrument
from nifty.db.bars import upsert_bars
from nifty.db.instruments import upsert_instrument
from tests.conftest import ORIGIN
from tests.helpers import ORACLE

pytestmark = pytest.mark.db
H = {"Origin": ORIGIN}
FIX = Path(__file__).resolve().parents[2] / "fixtures" / "options_demo" / "build.py"


def demo() -> Any:
    spec = importlib.util.spec_from_file_location("options_demo_build", FIX)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def seeded(api: tuple[TestClient, Engine]) -> tuple[TestClient, Engine, dict[str, object]]:
    c, eng = api
    with eng.begin() as conn:
        info = demo().seed(conn)
    return c, eng, info


def test_expiries_kinds_come_from_the_listed_contracts(seeded: Any) -> None:
    c, _, info = seeded
    r = c.get("/api/v1/options/expiries").json()
    exps = [date.fromisoformat(x) for x in r["expiries"]]
    assert exps == info["expiries"] and r["step"] == 50.0
    assert (
        r["kinds"]["current weekly"] == exps[0].isoformat()
        and r["kinds"]["next weekly"] == exps[1].isoformat()
    )
    assert r["kinds"]["monthly"] is not None
    assert c.get("/api/v1/options/expiries", params={"underlying": "BANKNIFTY"}).status_code == 404
    assert c.get("/api/v1/options/expiries", params={"underlying": "SENSEX"}).json()["kinds"] == {
        "current weekly": None,
        "next weekly": None,
        "monthly": None,
    }  # a kind that is not listed is unavailable, never guessed


def test_chain_shows_atm_neighbours_recorded_quotes_and_honest_greeks_states(seeded: Any) -> None:
    c, _, info = seeded
    e0, e2 = info["expiries"][0].isoformat(), info["expiries"][2].isoformat()
    ch = c.get("/api/v1/options/chain", params={"expiry": e0, "width": 3}).json()
    assert (
        ch["spot"] == 25_020.0
        and ch["atm"] == 25_000.0
        and ch["step"] == 50.0
        and ch["r_set"] is False
    )
    assert [r["strike"] for r in ch["rows"]] == [
        24_850.0 + 50 * i for i in range(7)
    ]  # ATM +- 3 steps
    assert [r["strike"] for r in ch["rows"] if r["atm"]] == [25_000.0]
    row = next(r for r in ch["rows"] if r["atm"])
    ce = row["ce"]
    assert (
        ce["recorded"]
        and ce["last"]
        and ce["bid"] == pytest.approx(ce["last"] - 0.5)
        and ce["ask"] == pytest.approx(ce["last"] + 0.5)
    )
    assert ce["oi"] == 1_020.0 and 0 <= ce["age_s"] < 30  # the last tick, 5 s old when seeded
    assert (
        ce["greeks"] == "n/a" and ce["greeks_note"] == "Greeks n/a: set r in Settings"
    )  # r has no default
    assert (
        ch["picks"]["ITM"] == {"CE": 24_900.0, "PE": 25_100.0}
        and ch["picks"]["Deep OTM"]["CE"] == 25_250.0
    )
    far = c.get(
        "/api/v1/options/chain", params={"expiry": e2, "width": 1}
    ).json()  # listed, never recorded
    assert (
        far["rows"][0]["ce"]["recorded"] is False
        and far["rows"][0]["ce"]["greeks_note"] == "not recorded"
    )
    assert c.get("/api/v1/options/chain", params={"expiry": "2030-01-01"}).status_code == 404
    # with r set the Greeks are computed and labelled so; IV round-trips through the model
    assert c.put("/api/v1/prefs/options.r", json={"value": 0.065}, headers=H).status_code == 200
    ch2 = c.get("/api/v1/options/chain", params={"expiry": e0, "width": 3}).json()
    ce2 = next(r for r in ch2["rows"] if r["atm"])["ce"]
    assert ch2["r_set"] and ce2["greeks"] == "computed" and 0 < ce2["delta"] < 1 and ce2["iv"] > 0
    assert "computed" in ce2["greeks_note"] and ce2["theta_day"] < 0 and ce2["gamma"] > 0


def test_suggest_picks_a_recorded_strike_per_side_once_r_is_set(seeded: Any) -> None:
    c, _, info = seeded
    s0 = c.get("/api/v1/options/suggest").json()
    assert s0["ce"] is None and s0["pe"] is None and s0["note"] == "set r in Settings"
    assert c.put("/api/v1/prefs/options.r", json={"value": 0.065}, headers=H).status_code == 200
    e0 = info["expiries"][0].isoformat()
    ch = c.get("/api/v1/options/chain", params={"expiry": e0, "width": 3}).json()
    s = c.get("/api/v1/options/suggest").json()
    assert s["expiry"] == e0 and s["note"] is None
    for ot in ("CE", "PE"):
        pick = s[ot.lower()]
        want = ch["suggest"][ot]
        assert (pick["strike"], pick["premium"]) == (want["strike"], want["premium"])
        assert pick["level"] in ("ok", "amber", "red") and pick["loss_per_hour_prem"] > 0
        row = next(r for r in ch["rows"] if r["strike"] == pick["strike"])
        assert row[ot.lower()]["last"] == pick["premium"]
    assert c.get("/api/v1/options/suggest", params={"underlying": "NOPE"}).status_code == 404


def test_contract_bars_have_volume_oi_and_coverage_flags(seeded: Any) -> None:
    c, _, info = seeded
    e0 = f"{info['expiries'][0]:%y%m%d}"
    cid = f"kite:NFO:NIFTYDEMO{e0}25000CE"
    r = c.get("/api/v1/options/contract-bars", params={"contract_id": cid}).json()
    cov = r[
        "coverage"
    ]  # intermittent failure seen twice in full runs: keep the values in the message
    assert cov["recorded"] and cov["n_bars"] == 3 and cov["n_ticks"] == 3, cov
    assert len(r["bars"]["t"]) == 3 and r["bars"]["v"] == [100.0, 200.0, 300.0]
    assert len(r["oi"]["t"]) == 3 and r["oi"]["v"][-1] == 1_020.0
    none = c.get(
        "/api/v1/options/contract-bars", params={"contract_id": f"kite:NFO:NIFTYDEMO{e0}25300PE"}
    ).json()
    assert (
        none["bars"] is None
        and none["coverage"]["recorded"] is True
        and none["coverage"]["n_bars"] == 0
    )  # ticks only
    unseen = f"kite:NFO:NIFTYDEMO{info['expiries'][3]:%y%m%d}25000CE"
    u = c.get("/api/v1/options/contract-bars", params={"contract_id": unseen}).json()
    assert (
        u["coverage"]["recorded"] is False and u["bars"] is None and u["oi"] == {"t": [], "v": []}
    )
    assert c.get("/api/v1/options/contract-bars", params={"contract_id": "nope"}).status_code == 404


def test_option_routes_need_login(client: TestClient) -> None:
    for p in ("/expiries", "/chain?expiry=2030-01-01", "/contract-bars?contract_id=x", "/suggest"):
        assert client.get("/api/v1/options" + p).status_code == 401


def test_backtest_option_policy_maps_recorded_quotes_and_counts_no_quote(seeded: Any) -> None:
    """The NVS trades of the oracle run have no recorded option quotes (the fixture is 'now'): every
    one is skipped as no_quote (D12: nothing is reconstructed), and the index result is untouched."""
    from nifty.contracts import Instrument
    from nifty.db.backtests import run_backtest
    from nifty.db.bars import upsert_bars
    from nifty.db.instruments import upsert_instrument
    from nifty.marketdata.importer import parse_csv
    from nifty.marketdata.validation import validate_bars
    from tests.helpers import CAL

    _, eng, _ = seeded
    ins = Instrument(
        instrument_id="csv:NIFTY 50", provider="csv", tradingsymbol="NIFTY 50", tick_size=0.05
    )
    with eng.begin() as conn:
        upsert_instrument(conn, ins)
        upsert_bars(conn, validate_bars(parse_csv(ORACLE, instrument_id=ins.instrument_id), CAL)[0])
        bt = {
            "engine_id": "pine.nvs_scalper",
            "symbol": "csv:NIFTY 50",
            "timeframe": "5m",
            "mode": "tv",
        }
        plain = run_backtest(conn, bt)
        opt = run_backtest(
            conn,
            {
                **bt,
                "option_policy": {"strike_type": "ATM", "expiry_kind": "current weekly", "lots": 1},
            },
        )
        assert plain != opt  # the policy is part of the identity
        rows = conn.execute(text("select backtest_id, summary from backtests")).all()
    summ = {r[0]: r[1] for r in rows}
    assert summ[plain]["option"] is None and summ[plain]["n_trades"] == 15
    o = summ[opt]["option"]
    assert (
        summ[opt]["n_trades"] == 15 and summ[opt]["total_pnl_pts"] == summ[plain]["total_pnl_pts"]
    )
    assert (
        o["n_mapped"] == 0 and o["no_quote"] + o["no_contract"] == 15 and o["total_pnl_inr"] == 0.0
    )
    assert o["policy"]["strike_type"] == "ATM"
    _ = (UTC, datetime)


def test_chain_is_isolated_per_underlying(seeded: Any) -> None:
    c, eng, info = seeded
    exp = info["expiries"][0]
    now = datetime.now(UTC)
    minute = now.replace(second=0, microsecond=0) - timedelta(minutes=1)
    idx = "kite:BSE:SENSEX"
    ids = [f"kite:BFO:SENSEX{k}{t}" for k in (82000, 82100) for t in ("CE", "PE")]
    with eng.begin() as conn:
        upsert_instrument(conn, Instrument(
            instrument_id=idx, provider="kite", provider_token=999001, exchange="BSE",
            segment="INDICES", instrument_type="INDEX", tradingsymbol="SENSEX", tick_size=0.05,
            metadata_version="test",
        ))  # fmt: skip
        upsert_bars(conn, [Bar(
            instrument_id=idx, provider="kite", timeframe="1m", bar_start_utc=minute,
            bar_end_utc=minute + timedelta(minutes=1), open=82000, high=82000, low=82000,
            close=82000, volume=0.0, volume_kind="absent", received_at_utc=now,
        )])  # fmt: skip
        for n, cid in enumerate(ids):
            upsert_instrument(conn, Instrument(
                instrument_id=cid, provider="kite", provider_token=999100 + n, exchange="BFO",
                segment="BFO-OPT", instrument_type=cid[-2:], tradingsymbol=cid.split(":")[2],  # type: ignore[arg-type]
                underlying="SENSEX", expiry=exp, strike=float(cid[len("kite:BFO:SENSEX") :][:5]),
                option_type=cid[-2:], tick_size=0.05, lot_size=20, metadata_version="test",  # type: ignore[arg-type]
            ))  # fmt: skip
    s = c.get(
        "/api/v1/options/chain", params={"underlying": "SENSEX", "expiry": exp.isoformat()}
    ).json()
    assert s["spot"] == 82_000.0
    got = {x["contract_id"] for r in s["rows"] for x in (r["ce"], r["pe"]) if x}
    assert got == set(ids)
    n = c.get("/api/v1/options/chain", params={"expiry": exp.isoformat(), "width": 3}).json()
    assert n["spot"] == 25_020.0 and all(
        "NFO" in x["contract_id"] for r in n["rows"] for x in (r["ce"], r["pe"]) if x
    )
    assert c.get("/api/v1/options/expiries", params={"underlying": "NOPE"}).status_code == 404


def test_sensex_backtest_option_policy_never_maps_to_nifty_contracts(
    seeded: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A SENSEX run looks up SENSEX contracts only: with none listed every trade is no_contract,
    never a NIFTY (NFO) contract from the seeded fixture."""
    import nifty.db.instruments as instruments_mod
    from nifty.db.backtests import run_backtest
    from nifty.marketdata.importer import parse_csv
    from nifty.marketdata.validation import validate_bars
    from tests.helpers import CAL

    asked: list[str] = []
    real = instruments_mod.option_instruments

    def spy(conn: Any, underlying: str = "NIFTY") -> list[Instrument]:
        asked.append(underlying)
        return real(conn, underlying)

    monkeypatch.setattr(instruments_mod, "option_instruments", spy)
    _, eng, _ = seeded
    ins = Instrument(
        instrument_id="csv:SENSEX", provider="csv", tradingsymbol="SENSEX", tick_size=0.05
    )
    with eng.begin() as conn:
        upsert_instrument(conn, ins)
        upsert_bars(conn, validate_bars(parse_csv(ORACLE, instrument_id=ins.instrument_id), CAL)[0])
        bid = run_backtest(conn, {
            "engine_id": "pine.nvs_scalper", "symbol": "csv:SENSEX", "timeframe": "5m", "mode": "tv",
            "option_policy": {"strike_type": "ATM", "expiry_kind": "current weekly", "lots": 1},
        })  # fmt: skip
        summ = conn.execute(
            text("select summary from backtests where backtest_id = :b"), {"b": bid}
        ).scalar_one()
    assert asked == ["SENSEX"]
    o = summ["option"]
    assert o["n_mapped"] == 0 and o["no_contract"] == summ["n_trades"] == 15

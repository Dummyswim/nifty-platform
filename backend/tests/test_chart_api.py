"""Chart routes: instruments, columnar bars with cursor paging, prefs, drawings."""

import time
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from nifty.timeutil import IST
from tests.conftest import ORIGIN
from tests.helpers import ORACLE

pytestmark = pytest.mark.db
SYM = "NIFTY 50"
H = {"Origin": ORIGIN}


@pytest.fixture
def loaded(api: tuple[TestClient, Engine]) -> TestClient:
    c, _ = api
    r = c.post(f"/api/v1/datasets/import?symbol={SYM}&tick_size=0.05", content=ORACLE.read_bytes(),
               headers={**H, "Content-Type": "text/csv"})  # fmt: skip
    assert r.status_code == 200
    return c


def test_instruments_and_bars_columnar(loaded: TestClient) -> None:
    ins = loaded.get("/api/v1/instruments").json()
    assert [i["tradingsymbol"] for i in ins] == [SYM] and ins[0]["tick_size"] == 0.05
    b = loaded.get("/api/v1/bars", params={"symbol": SYM, "tf": "1m", "limit": 100}).json()
    assert len(b["t"]) == 100 and b["volume_kind"] == "absent"
    assert all(len(b[k]) == 100 for k in "ohlcv") and b["t"] == sorted(b["t"])
    assert b["next_cursor"] == b["t"][0]
    assert loaded.get("/api/v1/bars", params={"symbol": "NOPE"}).status_code == 404
    assert loaded.get("/api/v1/bars", params={"symbol": SYM, "tf": "7m"}).status_code == 422


def test_cursor_paging_has_no_gaps_or_duplicates(loaded: TestClient) -> None:
    seen: list[int] = []
    cur = None
    while True:
        p = {"symbol": SYM, "tf": "5m", "limit": 400} | ({"cursor": cur} if cur else {})
        page = loaded.get("/api/v1/bars", params=p).json()
        assert not seen or page["t"][-1] < seen[0]  # strictly older than what we have
        seen = page["t"] + seen
        cur = page["next_cursor"]
        if cur is None:
            break
    assert (
        seen == sorted(set(seen)) and len(seen) == 1200
    )  # 1199 final + the partial last bucket, once each


def test_higher_timeframes_resample(loaded: TestClient) -> None:
    for tf, n in (("15m", 400), ("1h", 100), ("1d", 17)):
        b = loaded.get("/api/v1/bars", params={"symbol": SYM, "tf": tf, "limit": 5000}).json()
        assert len(b["t"]) >= n - 1, tf
    d = loaded.get("/api/v1/bars", params={"symbol": SYM, "tf": "1d"}).json()
    assert len(d["t"]) == 17 and d["next_cursor"] is None


def test_resample_cost_is_reported(loaded: TestClient, capsys: pytest.CaptureFixture[str]) -> None:
    out = []
    for tf in ("1m", "5m", "1h", "1d"):
        t0 = time.perf_counter()
        loaded.get("/api/v1/bars", params={"symbol": SYM, "tf": tf, "limit": 5000})
        out.append(f"{tf} {1000 * (time.perf_counter() - t0):.0f}ms")
    with capsys.disabled():
        print("\nbars limit=5000 on the oracle:", ", ".join(out))


def test_prefs_roundtrip(loaded: TestClient) -> None:
    assert (
        loaded.put(
            "/api/v1/prefs/chart", json={"value": {"symbol": SYM, "tf": "5m"}}, headers=H
        ).status_code
        == 200
    )
    loaded.put("/api/v1/prefs/chart", json={"value": {"symbol": SYM, "tf": "15m"}}, headers=H)
    assert loaded.get("/api/v1/prefs").json()["chart"] == {"symbol": SYM, "tf": "15m"}


def test_drawings_crud_and_origin(loaded: TestClient) -> None:
    body = {"symbol": SYM, "kind": "trendline",
            "data": {"points": [{"t": 1_700_000_000, "p": 100.5}, {"t": 1_700_000_600, "p": 101}], "color": "#fff"}}  # fmt: skip
    assert (
        loaded.post(
            "/api/v1/drawings", json=body, headers={"Origin": "http://evil.example"}
        ).status_code
        == 403
    )
    d = loaded.post("/api/v1/drawings", json=body, headers=H).json()
    assert d["id"].startswith("drw_") and d["kind"] == "trendline"
    got = loaded.get("/api/v1/drawings", params={"symbol": SYM}).json()
    assert got == [d]
    moved = {"points": [{"t": 1_700_000_100, "p": 90.0}, {"t": 1_700_000_700, "p": 91}]}
    assert loaded.put(f"/api/v1/drawings/{d['id']}", json=moved, headers=H).status_code == 200
    assert (
        loaded.get("/api/v1/drawings", params={"symbol": SYM}).json()[0]["data"]["points"][0]["p"]
        == 90.0
    )
    assert (
        loaded.post(
            "/api/v1/drawings", json={**body, "data": {"points": []}}, headers=H
        ).status_code
        == 422
    )
    assert loaded.delete(f"/api/v1/drawings/{d['id']}", headers=H).status_code == 200
    assert loaded.delete(f"/api/v1/drawings/{d['id']}", headers=H).status_code == 404
    assert loaded.get("/api/v1/drawings", params={"symbol": SYM}).json() == []


def test_underlyings_listing(loaded: TestClient) -> None:
    r = loaded.get("/api/v1/underlyings").json()
    assert [u["name"] for u in r] == ["NIFTY", "SENSEX"]
    assert r[1]["index_symbol"] == "SENSEX" and r[1]["prefs_key"] == "indicators.SENSEX"
    assert r[1]["engine_overrides"] == {
        "research.distance_entry_v1": {"target_pts": 30, "stop_pts": 36}
    }


def test_chart_routes_need_login(client: TestClient) -> None:
    for p in ("/underlyings", "/instruments", "/bars?symbol=X", "/prefs", "/drawings?symbol=X"):
        assert client.get("/api/v1" + p).status_code == 401


def test_instruments_carry_the_underlying(api: tuple[TestClient, Engine]) -> None:
    """Derivatives carry their underlying (a SENSEX future resolves to SENSEX); indices carry none."""
    from datetime import UTC, datetime, timedelta

    from nifty.contracts import Bar, Instrument
    from nifty.db.bars import upsert_bars
    from nifty.db.instruments import upsert_instrument

    c, eng = api
    now = datetime.now(UTC).replace(second=0, microsecond=0) - timedelta(minutes=1)
    rows = [
        ("kite:BSE:SENSEX", "SENSEX", "INDEX", None),
        ("kite:BFO:SENSEX26DECFUT", "SENSEX26DECFUT", "FUT", "SENSEX"),
    ]
    with eng.begin() as conn:
        for n, (iid, ts, typ, und) in enumerate(rows):
            upsert_instrument(conn, Instrument(
                instrument_id=iid, provider="kite", provider_token=998000 + n, exchange=iid.split(":")[1],
                instrument_type=typ, tradingsymbol=ts, underlying=und, tick_size=0.05, metadata_version="test",  # type: ignore[arg-type]
            ))  # fmt: skip
            upsert_bars(conn, [Bar(
                instrument_id=iid, provider="kite", timeframe="1m", bar_start_utc=now,
                bar_end_utc=now + timedelta(minutes=1), open=1, high=1, low=1, close=1,
                volume=0.0, volume_kind="absent", received_at_utc=now,
            )])  # fmt: skip
    got = {i["tradingsymbol"]: i["underlying"] for i in c.get("/api/v1/instruments").json()}
    assert got == {"SENSEX": None, "SENSEX26DECFUT": "SENSEX"}


def test_four_hour_bars_follow_the_session(loaded: TestClient) -> None:
    b = loaded.get("/api/v1/bars", params={"symbol": SYM, "tf": "4h", "limit": 50}).json()
    starts = {datetime.fromtimestamp(t, UTC).astimezone(IST).strftime("%H:%M") for t in b["t"]}
    assert starts == {"09:15", "13:15"}  # two per session: 09:15-13:15, then 13:15-15:30

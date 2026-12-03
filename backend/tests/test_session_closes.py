"""Official session closes: stored from Kite day candles, preferred over the last 1m bar."""

from datetime import UTC, date, datetime, time, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from nifty.collector import kite_run
from nifty.contracts import Instrument
from nifty.db.bars import read_bars, upsert_bars
from nifty.db.context import load_day
from nifty.db.instruments import upsert_instrument
from nifty.db.session_closes import official_closes, upsert_closes
from nifty.timeutil import IST, Calendar
from tests.test_context_api import DAY, PRIOR, SPOT_ID, VIX_ID, _bar, _minutes, seeded  # noqa: F401

pytestmark = pytest.mark.db
TODAY = date(2026, 11, 30)  # Monday


class FakeKite:
    def __init__(self) -> None:
        self.calls: list[tuple[int, str]] = []

    def historical(
        self, token: int, interval: str, start: datetime, end: datetime
    ) -> list[list[Any]]:
        self.calls.append((token, interval))
        return [
            ["2026-11-26T00:00:00+0530", 1, 1, 1, 25884.5, 0],
            ["2026-11-27T00:00:00+0530", 1, 1, 1, 25607.2, 0],
            ["2026-11-30T00:00:00+0530", 1, 1, 1, 26150.55, 0],  # today: forming until the close
        ]


def _at(hh: int, mm: int) -> datetime:
    return datetime.combine(TODAY, time(hh, mm), tzinfo=IST).astimezone(UTC)


def _store(eng: Engine, monkeypatch: pytest.MonkeyPatch, now: datetime) -> dict[date, float]:
    ins = Instrument(
        instrument_id=SPOT_ID, provider="kite", tradingsymbol="NIFTY 50", provider_token=256265
    )
    with eng.begin() as c:
        upsert_instrument(c, ins)
    monkeypatch.setattr(kite_run, "utcnow", lambda: now)
    fake = FakeKite()
    kite_run.store_session_closes(eng, fake, ins, Calendar.load(), 60)  # type: ignore[arg-type]
    assert fake.calls == [(256265, "day")]
    with eng.connect() as c:
        return official_closes(c, SPOT_ID, date(2026, 11, 1), TODAY)


def test_today_is_stored_only_after_the_close(
    api: tuple[TestClient, Engine], monkeypatch: pytest.MonkeyPatch
) -> None:
    _, eng = api
    assert _store(eng, monkeypatch, _at(11, 0)) == {
        date(2026, 11, 26): 25884.5,
        date(2026, 11, 27): 25607.2,
    }
    assert _store(eng, monkeypatch, _at(15, 35))[TODAY] == 26150.55


def test_context_prefers_the_official_close(seeded: Any) -> None:  # noqa: F811
    _, eng = seeded
    now = datetime.combine(DAY, time(15, 30), tzinfo=IST).astimezone(UTC)
    with eng.connect() as c:
        before = load_day(c, "NIFTY", DAY, now)
    with eng.begin() as c:
        upsert_closes(c, SPOT_ID, "kite", [(PRIOR[0], 26_200.0)])
        upsert_closes(c, VIX_ID, "kite", [(PRIOR[0], 99.0)])
    with eng.connect() as c:
        after = load_day(c, "NIFTY", DAY, now)
    assert before.prev_close is None and after.prev_close == 26_200.0
    # the IV baseline keeps the last 1m bar: it is timed like the options' last trades
    assert after.prev_spot_close == before.prev_spot_close != 26_200.0
    assert after.vix_prior_closes[-1] == 99.0  # oldest first: the newest prior session is last
    assert after.vix_prior_closes[:-1] == before.vix_prior_closes[:-1]


def test_bars_carry_official_closes_near_the_page(api: tuple[TestClient, Engine]) -> None:
    c, eng = api
    with eng.begin() as conn:
        upsert_instrument(
            conn, Instrument(instrument_id=SPOT_ID, provider="kite", tradingsymbol="NIFTY 50")
        )
        upsert_bars(conn, [_bar(SPOT_ID, m, 26_000.0) for m in _minutes(DAY, 5)])
        upsert_closes(
            conn, SPOT_ID, "kite", [(PRIOR[0], 26_150.55), (DAY - timedelta(days=40), 1.0)]
        )
    b = c.get("/api/v1/bars", params={"symbol": SPOT_ID, "tf": "1m"}).json()
    assert b["closes"] == {PRIOR[0].isoformat(): 26_150.55}  # the 40-day-old close is out of range


def test_previous_session_skips_weekends() -> None:
    cal = Calendar.load()
    assert kite_run.previous_session(cal, TODAY) == date(2026, 11, 27)  # Monday -> Friday
    assert kite_run.previous_session(cal, date(2026, 11, 27)) == date(2026, 11, 26)


class FakeMinutes:
    """Kite minute history for Fri 2026-11-27 15:28-15:29: corrected overnight."""

    def historical(
        self, token: int, interval: str, start: datetime, end: datetime
    ) -> list[list[Any]]:
        assert interval == "minute"
        return [
            ["2026-11-27T15:28:00+0530", 25600.0, 25610.0, 25595.0, 25605.0, 0],
            ["2026-11-27T15:29:00+0530", 25605.0, 25612.0, 25600.0, 25607.2, 0],
        ]


def test_reconcile_a_past_day_replaces_frozen_bars(
    api: tuple[TestClient, Engine], monkeypatch: pytest.MonkeyPatch
) -> None:
    _, eng = api
    ins = Instrument(instrument_id=SPOT_ID, provider="kite", tradingsymbol="NIFTY 50",
                     instrument_type="INDEX", provider_token=256265)  # fmt: skip
    frozen = [_bar(SPOT_ID, m, 25_593.85) for m in _minutes(date(2026, 11, 27), 2, time(15, 28))]
    with eng.begin() as c:
        upsert_instrument(c, ins)
        upsert_bars(c, frozen)
    monkeypatch.setattr(kite_run, "utcnow", lambda: _at(8, 30))

    class Pipe:
        db = eng
        feeds: dict[str, Any] = {}

        def rebuild_for(self, instrument_id: str) -> None:
            pass

    cal = Calendar.load()
    n = kite_run.reconcile_day(Pipe(), FakeMinutes(), ins, cal, date(2026, 11, 27))  # type: ignore[arg-type]
    assert n == 2
    with eng.connect() as c:
        got = read_bars(c, SPOT_ID, "1m", *cal.session_bounds(date(2026, 11, 27)))
    assert [b.close for b in got] == [25605.0, 25607.2]
    assert all("reconciled" in b.quality_flags for b in got)


def test_backfill_leaves_out_the_forming_minute(
    api: tuple[TestClient, Engine], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A reconnect at 10:00:41 fetches up to 10:00:00: Kite's half-built 10:00 candle would be
    stored as final, and the live bar of the same minute would then overwrite it."""
    _, eng = api
    ins = Instrument(instrument_id=SPOT_ID, provider="kite", tradingsymbol="NIFTY 50",
                     instrument_type="INDEX", provider_token=256265)  # fmt: skip
    with eng.begin() as c:
        upsert_instrument(c, ins)
    day = date(2026, 11, 27)
    now = datetime.combine(day, time(10, 0, 41), IST).astimezone(UTC)
    monkeypatch.setattr(kite_run, "utcnow", lambda: now)
    ends: list[datetime] = []

    class Client:
        def historical(self, token: int, interval: str, start: datetime, end: datetime) -> list:  # type: ignore[type-arg]
            ends.append(end)
            return []

    class Pipe:
        db = eng
        feeds: dict[str, Any] = {}

    kite_run.backfill_gap(Pipe(), Client(), ins, Calendar.load())  # type: ignore[arg-type]
    assert ends and max(ends) <= datetime.combine(day, time(10, 0), IST)


def test_daily_closes_endpoint(api: tuple[TestClient, Engine]) -> None:
    c, eng = api
    today = Calendar.session_date(datetime.now(UTC))
    with eng.begin() as conn:
        upsert_instrument(
            conn, Instrument(instrument_id=SPOT_ID, provider="kite", tradingsymbol="NIFTY 50")
        )
        upsert_closes(
            conn,
            SPOT_ID,
            "kite",
            [
                (today - timedelta(days=2), 26_000.0),
                (today - timedelta(days=1), 26_100.0),
                (today - timedelta(days=300), 1.0),
            ],
        )
    r = c.get("/api/v1/daily-closes", params={"symbol": SPOT_ID, "days": 30}).json()
    assert r["closes"] == [26_000.0, 26_100.0] and r["dates"] == sorted(r["dates"])

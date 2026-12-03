"""Chart routes (spec/05): instruments, bars, prefs, drawings. Typed for the OpenAPI client."""

from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from nifty.api.auth import check_origin, require_user
from nifty.db import chart
from nifty.db.instruments import find_instrument
from nifty.db.session import get_engine
from nifty.db.session_closes import official_closes
from nifty.timeutil import Calendar

router = APIRouter(dependencies=[Depends(require_user)])
Tf = Literal["1m", "3m", "5m", "10m", "15m", "30m", "1h", "1d"]


class InstrumentOut(BaseModel):
    instrument_id: str
    tradingsymbol: str
    instrument_type: str | None = None
    tick_size: float | None = None
    lot_size: int | None = None
    underlying: str | None = None  # derivatives' underlying name; null for indices


class BarsOut(BaseModel):
    """Columnar bars; `t` = bar start, UTC epoch seconds."""

    t: list[int]
    o: list[float]
    h: list[float]
    l: list[float]  # noqa: E741
    c: list[float]
    v: list[float]
    flags: list[list[str]]
    volume_kind: str
    next_cursor: int | None = Field(None, description="pass as `cursor` to load older bars")
    closes: dict[str, float] = Field(
        default_factory=dict,
        description="official session closes (IST date -> close) from the week before the page's "
        "first bar to its last; empty when none are stored",
    )


class DailyOut(BaseModel):
    """Official session closes, oldest first (IST dates)."""

    dates: list[str]
    closes: list[float]


class Point(BaseModel):
    t: int  # UTC epoch seconds
    p: float


class DrawingData(BaseModel):
    points: list[Point] = Field(min_length=1, max_length=2)
    text: str | None = None
    color: str | None = None


class DrawingIn(BaseModel):
    symbol: str
    kind: Literal["trendline", "hline", "rect", "text"]
    data: DrawingData


class DrawingOut(BaseModel):
    id: str
    kind: Literal["trendline", "hline", "rect", "text"]
    data: DrawingData


class PrefIn(BaseModel):
    value: Any


def _instrument_id(symbol: str) -> str:
    with get_engine().connect() as c:
        ins = find_instrument(c, symbol)
    if ins is None:
        raise HTTPException(404, f"unknown symbol {symbol!r}")
    return ins.instrument_id


@router.get("/instruments", response_model=list[InstrumentOut])
def instruments() -> list[dict[str, Any]]:
    with get_engine().connect() as c:
        return chart.list_instruments(c)


@router.get("/bars", response_model=BarsOut)
def bars(
    symbol: str,
    tf: Tf = "1m",
    from_: datetime | None = Query(None, alias="from"),
    to: datetime | None = None,
    limit: int = Query(5000, ge=1, le=chart.MAX_LIMIT),
    cursor: int | None = Query(None, description="exclusive upper bound, epoch seconds"),
) -> BarsOut:
    iid = _instrument_id(symbol)
    cur = datetime.fromtimestamp(cursor, tz=UTC) if cursor is not None else None
    with get_engine().connect() as c:
        page = chart.bars_page(c, iid, tf, from_, to, limit, cur, Calendar.load())
        closes = {}
        if page.t:
            first, last = (
                Calendar.session_date(datetime.fromtimestamp(x, UTC))
                for x in (page.t[0], page.t[-1])
            )
            got = official_closes(c, iid, first - timedelta(days=10), last)
            closes = {d.isoformat(): v for d, v in got.items()}
    return BarsOut(**page.__dict__, closes=closes)


@router.get("/daily-closes", response_model=DailyOut)
def daily_closes(symbol: str, days: int = Query(120, ge=1, le=800)) -> DailyOut:
    """The instrument's stored official closes for the last `days` calendar days (empty if none)."""
    iid = _instrument_id(symbol)
    today = Calendar.session_date(datetime.now(UTC))
    with get_engine().connect() as c:
        got = official_closes(c, iid, today - timedelta(days=days), today)
    ds = sorted(got)
    return DailyOut(dates=[d.isoformat() for d in ds], closes=[got[d] for d in ds])


@router.get("/prefs")
def get_prefs() -> dict[str, Any]:
    with get_engine().connect() as c:
        return chart.get_prefs(c)


@router.put("/prefs/{key}", dependencies=[Depends(check_origin)])
def put_pref(key: str, body: PrefIn) -> dict[str, bool]:
    with get_engine().begin() as c:
        chart.set_pref(c, key, body.value)
    return {"ok": True}


@router.get("/drawings", response_model=list[DrawingOut])
def drawings(symbol: str) -> list[dict[str, Any]]:
    iid = _instrument_id(symbol)
    with get_engine().connect() as c:
        return chart.list_drawings(c, iid)


@router.post("/drawings", response_model=DrawingOut, dependencies=[Depends(check_origin)])
def create_drawing(body: DrawingIn) -> dict[str, Any]:
    iid = _instrument_id(body.symbol)
    data = body.data.model_dump(exclude_none=True)
    with get_engine().begin() as c:
        did = chart.create_drawing(c, iid, body.kind, data)
    return {"id": did, "kind": body.kind, "data": data}


@router.put("/drawings/{did}", dependencies=[Depends(check_origin)])
def update_drawing(did: str, body: DrawingData) -> dict[str, bool]:
    with get_engine().begin() as c:
        if not chart.update_drawing(c, did, body.model_dump(exclude_none=True)):
            raise HTTPException(404, "drawing not found")
    return {"ok": True}


@router.delete("/drawings/{did}", dependencies=[Depends(check_origin)])
def delete_drawing(did: str) -> dict[str, bool]:
    with get_engine().begin() as c:
        if not chart.delete_drawing(c, did):
            raise HTTPException(404, "drawing not found")
    return {"ok": True}


class CollectorStatusOut(BaseModel):
    state: Literal["live", "stale", "disconnected", "auth_expired", "down"]
    connected: bool
    stale: bool
    auth_expired: bool
    detail: str = ""
    provider: str | None = None
    instruments: list[str] = Field(default_factory=list)
    ticks: int = 0
    reconnects: int = 0
    redis: bool = False
    last_tick_age_s: float | None = None
    updated_age_s: float | None = None


@router.get("/collector/status", response_model=CollectorStatusOut)
def collector_status() -> dict[str, Any]:
    from nifty.db.live import read_status, status_summary

    with get_engine().connect() as c:
        return status_summary(read_status(c))

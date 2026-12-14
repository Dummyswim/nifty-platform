"""Market context: per-minute VIX rank, CE/PE premium verdicts, option writing and bias."""

import dataclasses
import json
import threading
from datetime import UTC, date, datetime
from datetime import date as Day  # `date` is also a ContextOut field
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ValidationError

from nifty.api.auth import require_user
from nifty.context.flows import FlowParams, build_flows
from nifty.context.params import ContextParams, Writing
from nifty.context.series import DayInputs, build_series
from nifty.context.trend import TrendInputs, build_trend
from nifty.db import chart
from nifty.db.context import last_closed_minute, load_day, load_trend, session_for
from nifty.db.session import get_engine
from nifty.timeutil import Calendar

router = APIRouter(dependencies=[Depends(require_user)])

_CACHE_MAX = 16
_CACHE: dict[tuple[str, date, str, int | None, str], "ContextOut"] = {}
_CACHE_LOCK = threading.Lock()  # sync routes run in the threadpool
_OPTION_PREFS = ("options.r", "options.max_stale_s", "options.window_steps")


class SideOut(BaseModel):
    iv: float | None = None
    verdict: str | None = None
    own_iv: float | None = None
    note: str | None = None


class WallOut(BaseModel):
    strike: float
    oi: float
    edge: bool


class StateOut(BaseModel):
    t: int
    vix: float | None = None
    vix_rank: float | None = None
    vix_high: bool | None = None
    ce: SideOut
    pe: SideOut
    rv: float | None = None
    straddle_prem: float | None = None
    fair_straddle_prem: float | None = None
    w_day: float | None = None
    w_roll: float | None = None
    oi_ce: float | None = None
    oi_pe: float | None = None
    one_sided: int | None = None
    candidate: str
    bias: str
    bias_since: int | None = None
    exp_move_pts: float | None = None
    day_move_pts: float | None = None
    gap_pts: float | None = None
    intraday_move_pts: float | None = None
    room_left_pts: float | None = None
    used_pct: float | None = None
    late: bool | None = None
    call_wall: WallOut | None = None
    put_wall: WallOut | None = None
    na_reason: str | None = None
    no_bias_reason: str | None = None
    flags: list[str]
    writing: str


class ContextOut(BaseModel):
    underlying: str
    writing: str
    date: Day | None = None
    expiry: Day | None = None
    params: dict[str, Any]
    series: list[StateOut]
    notes: list[str]


def clear_cache() -> None:
    with _CACHE_LOCK:
        _CACHE.clear()
        _STATE_CACHE.clear()


@router.get("/context", response_model=ContextOut)
def context(
    underlying: str = "NIFTY", day: date | None = Query(None, alias="date"),
    writing: Writing = "iv",
) -> ContextOut:  # fmt: skip
    if underlying != "NIFTY":
        raise HTTPException(404, f"no context for {underlying}")
    now = datetime.now(UTC)
    with get_engine().connect() as c:
        prefs = chart.get_prefs(c)
        try:
            shared, own = prefs.get("context") or {}, prefs.get(f"context.{writing}") or {}
            p = ContextParams(**{**shared, **own, "writing": writing})
        except (TypeError, ValidationError) as e:
            raise HTTPException(422, f"invalid context prefs: {e}") from e
        params = p.model_dump()
        sess = session_for(c, Calendar.load(), day, now)
        if sess is None:
            shown = day or Calendar.session_date(now)
            return ContextOut(underlying=underlying, writing=writing, date=day, params=params,
                              series=[], notes=[f"no session data for {shown}"])  # fmt: skip
        last = last_closed_minute(c, sess, now)
        cfg = {"params": params, **{k: prefs.get(k) for k in _OPTION_PREFS}}
        key = (underlying, sess, writing, None if last is None else int(last.timestamp()),
               json.dumps(cfg, sort_keys=True))  # fmt: skip
        with _CACHE_LOCK:
            hit = _CACHE.get(key)
        if hit is not None:
            return hit
        inp = load_day(c, underlying, sess, now, prefs)
    expiry, series, notes = build_series(inp, p)
    out = ContextOut(underlying=underlying, writing=writing, date=sess, expiry=expiry,
                     params=params, series=[StateOut.model_validate(s) for s in series],
                     notes=notes)  # fmt: skip
    with _CACHE_LOCK:
        while len(_CACHE) >= _CACHE_MAX:
            _CACHE.pop(next(iter(_CACHE)), None)  # oldest insertion
        _CACHE[key] = out
    return out


# ---- C23: price-first state with the writer flows beside it (display only) --------------------
_STATE_CACHE: dict[tuple[str, date, int | None, str], "StateSeriesOut"] = {}


class ChecksOut(BaseModel):
    prev_close: int | None = None
    range: int | None = None
    vwap: int | None = None


class FlowOut(BaseModel):
    score: float | None = None
    size_pct: float | None = None
    put_added: float
    put_removed: float
    call_added: float
    call_removed: float
    lean: int


class LevelOut(BaseModel):
    strike: float
    ce_day: float | None = None
    pe_day: float | None = None
    ce_recent: float | None = None
    pe_recent: float | None = None


class BuiltOut(BaseModel):
    strike: float
    added: float


class WritersOut(BaseModel):
    day: FlowOut
    recent: FlowOut
    recent_min: int
    price_move_pts: float | None = None
    vs_price: str | None = None
    against_min: int
    levels: list[LevelOut]
    resistance: BuiltOut | None = None
    support: BuiltOut | None = None
    edge: bool
    na_reason: str | None = None


class TrendStateOut(BaseModel):
    t: int
    spot: float
    prev_close: float | None = None
    range_high: float | None = None
    range_low: float | None = None
    vwap: float | None = None
    checks: ChecksOut
    price_trend: str
    raw_state: str
    raw_since: int
    state: str
    state_since: int
    fut_px_chg_pts: float | None = None
    fut_oi_chg: float | None = None
    fut_build: str | None = None
    watch: list[str]
    writers: WritersOut | None = None


class StateSeriesOut(BaseModel):
    underlying: str
    date: Day | None = None
    expiry: Day | None = None
    state_hold: int
    flow: dict[str, float]
    series: list[TrendStateOut]
    notes: list[str]


def state_series(
    inp: DayInputs, tin: TrendInputs, p: ContextParams, fp: FlowParams
) -> tuple[date | None, list[TrendStateOut]]:
    """(expiry the flows use, the price state per minute with that minute's writer flows)."""
    expiry, flows = build_flows(inp, p, fp)
    by_t = {f["t"]: f for f in flows}
    return expiry, [
        TrendStateOut.model_validate({**s, "writers": by_t.get(s["t"])})
        for s in build_trend(tin, p)
    ]


@router.get("/context/state", response_model=StateSeriesOut)
def context_state(
    underlying: str = "NIFTY", day: date | None = Query(None, alias="date")
) -> StateSeriesOut:
    """Per minute: price checks, raw and confirmed state (BULLISH / BEARISH / NO_CLEAR_DIRECTION),
    futures buildup, "watch for", and the writer flows (never part of the state)."""
    if underlying != "NIFTY":
        raise HTTPException(404, f"no context for {underlying}")
    now = datetime.now(UTC)
    fp = FlowParams()
    flow = {k: float(v) for k, v in dataclasses.asdict(fp).items()}
    with get_engine().connect() as c:
        prefs = chart.get_prefs(c)
        try:
            p = ContextParams(**(prefs.get("context") or {}))
        except (TypeError, ValidationError) as e:
            raise HTTPException(422, f"invalid context prefs: {e}") from e
        sess = session_for(c, Calendar.load(), day, now)
        if sess is None:
            shown = day or Calendar.session_date(now)
            return StateSeriesOut(
                underlying=underlying,
                date=day,
                state_hold=p.state_hold,
                flow=flow,
                series=[],
                notes=[f"no session data for {shown}"],
            )
        last = last_closed_minute(c, sess, now)
        cfg = {"params": p.model_dump(), "flow": flow, **{k: prefs.get(k) for k in _OPTION_PREFS}}
        key = (
            underlying,
            sess,
            None if last is None else int(last.timestamp()),
            json.dumps(cfg, sort_keys=True),
        )
        with _CACHE_LOCK:
            hit = _STATE_CACHE.get(key)
        if hit is not None:
            return hit
        inp = load_day(c, underlying, sess, now, prefs)
        tin = load_trend(
            c, sess, now, inp.prev_close if inp.prev_close is not None else inp.prev_spot_close
        )
    expiry, series = state_series(inp, tin, p, fp)
    out = StateSeriesOut(
        underlying=underlying,
        date=sess,
        expiry=expiry,
        state_hold=p.state_hold,
        flow=flow,
        series=series,
        notes=[],
    )
    with _CACHE_LOCK:
        while len(_STATE_CACHE) >= _CACHE_MAX:
            _STATE_CACHE.pop(next(iter(_STATE_CACHE)), None)
        _STATE_CACHE[key] = out
    return out

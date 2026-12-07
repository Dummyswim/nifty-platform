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
from nifty.context.params import ContextParams, Writing
from nifty.context.series import build_series
from nifty.context.trend import build_trend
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


# ---- C23: price-first state (display only) -------------------------------------------------------
_STATE_CACHE: dict[tuple[str, date, int | None, str], "StateSeriesOut"] = {}
_RULES = ("iv", "oi")


class ChecksOut(BaseModel):
    prev_close: int | None = None
    range: int | None = None
    vwap: int | None = None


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
    scores: dict[str, float | None]
    leans: dict[str, int]
    conflict_rules: list[str]
    w_open: dict[str, float | None]
    fut_px_chg_pts: float | None = None
    fut_oi_chg: float | None = None
    fut_build: str | None = None
    watch: list[str]


class StateSeriesOut(BaseModel):
    underlying: str
    date: Day | None = None
    rules: list[str]
    state_hold: int
    w_min: dict[str, float]
    series: list[TrendStateOut]
    notes: list[str]


def _rule_params(prefs: dict[str, Any], rule: str) -> ContextParams:
    shared, own = prefs.get("context") or {}, prefs.get(f"context.{rule}") or {}
    return ContextParams(**{**shared, **own, "writing": rule})


@router.get("/context/state", response_model=StateSeriesOut)
def context_state(
    underlying: str = "NIFTY",
    day: date | None = Query(None, alias="date"),
    rules: str = Query("iv,oi", description="writing rules that can make a CONFLICT"),
) -> StateSeriesOut:
    """Per minute: price checks, raw and confirmed state (BULLISH / BEARISH / CONFLICT /
    NO_CLEAR_DIRECTION), the rules' leans, 09:15-baseline scores, futures buildup, "watch for"."""
    if underlying != "NIFTY":
        raise HTTPException(404, f"no context for {underlying}")
    use = [r for r in _RULES if r in rules.split(",")]
    now = datetime.now(UTC)
    with get_engine().connect() as c:
        prefs = chart.get_prefs(c)
        try:
            ps = {r: _rule_params(prefs, r) for r in _RULES}
        except (TypeError, ValidationError) as e:
            raise HTTPException(422, f"invalid context prefs: {e}") from e
        p = ps["iv"]  # trend settings come from the shared `context` pref (+ defaults)
        sess = session_for(c, Calendar.load(), day, now)
        if sess is None:
            shown = day or Calendar.session_date(now)
            return StateSeriesOut(
                underlying=underlying,
                date=day,
                rules=use,
                state_hold=p.state_hold,
                w_min={r: ps[r].w_min for r in use},
                series=[],
                notes=[f"no session data for {shown}"],
            )
        last = last_closed_minute(c, sess, now)
        cfg = {
            "params": {r: ps[r].model_dump() for r in _RULES},
            "rules": use,
            **{k: prefs.get(k) for k in _OPTION_PREFS},
        }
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
    opened = dataclasses.replace(
        inp, options=[dataclasses.replace(o, prev_oi=None, prev_close=None) for o in inp.options]
    )  # today's selling only: every leg measured from its first tick

    def by_t(states: list[Any]) -> dict[int, float | None]:
        return {s["t"]: (None if s["na_reason"] else s["w_day"]) for s in states}

    scores = {r: by_t(build_series(inp, ps[r])[1]) for r in use}
    # Raw OI only: OI+IV against a first-tick IV passes few strikes and jumps between +-1
    w_open = {"oi": by_t(build_series(opened, ps["oi"])[1])}
    series = build_trend(
        tin, scores, w_open, {r: ps[r].w_min for r in use}, p, {r: ps[r].w_exit for r in use}
    )
    out = StateSeriesOut(
        underlying=underlying,
        date=sess,
        rules=use,
        state_hold=p.state_hold,
        w_min={r: ps[r].w_min for r in use},
        series=[TrendStateOut.model_validate(s) for s in series],
        notes=[],
    )
    with _CACHE_LOCK:
        while len(_STATE_CACHE) >= _CACHE_MAX:
            _STATE_CACHE.pop(next(iter(_STATE_CACHE)), None)
        _STATE_CACHE[key] = out
    return out

"""Writer flows for the market-context box: what option open interest did near spot, per minute.

A flow is the change in one leg's OI between two minutes. Three choices set it apart from the
writing scores:

* it is weighted by how near the strike was to spot when it happened (1 at spot, 0 at reach
  points away), so nothing jumps when the ATM strike changes;
* it is counted from the leg's first OI of the day, so the step between yesterday's last tick
  and today's first is never read as today's activity;
* added and removed OI are kept apart per side, and a lean needs size as well as one-sidedness.

Sign convention (as writing.score_oi): put OI added or call OI removed leans UP (+), call OI
added or put OI removed leans DOWN (-). OI cannot say who started a trade, so "added" means
"written" only by that convention. Thresholds are PROVISIONAL: nothing here has a tested edge.
State at minute m uses only data keyed <= m.
"""

from collections import deque
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import TypedDict

from nifty.context.params import ContextParams
from nifty.context.series import DayInputs, OptSeries, _no_expiry_reason, _Track, choose_expiry
from nifty.options.chain import strike_step

WITH, AGAINST, QUIET = "with", "against", "quiet"


@dataclass(frozen=True)
class FlowParams:
    window: int = 30  # minutes in the recent flow
    lean: float = 0.5  # |score| from which a flow counts as one-sided
    min_pct: float = 3.0  # and its size, % of the weighted OI in reach, below which it is noise
    price_pts: float = 20.0  # spot change over window that counts as a price move


class Flow(TypedDict):
    score: float | None  # (P - C) / (|P| + |C|) on weighted net OI change; None with no flow
    size_pct: float | None  # |P - C| as % of the weighted OI in reach
    put_added: float  # weighted contracts
    put_removed: float
    call_added: float
    call_removed: float
    lean: int  # -1 / 0 / +1: one-sided and large enough


class Level(TypedDict):
    strike: float
    ce_day: float | None  # OI change since the leg's first OI today (contracts, unweighted)
    pe_day: float | None
    ce_recent: float | None  # the same over the recent window
    pe_recent: float | None


class Built(TypedDict):
    strike: float
    added: float  # OI added since the leg's first OI today (contracts, unweighted)


class FlowState(TypedDict):
    t: int
    day: Flow
    recent: Flow
    recent_min: int  # minutes of today inside the recent window (under window early on)
    price_move_pts: float | None  # spot change over the recent window
    vs_price: str | None  # WITH / AGAINST / QUIET; None while price is inside the band
    against_min: int  # minutes in a row the recent flow has leaned against the price move
    levels: list[Level]  # strikes within reach of spot, low to high
    resistance: Built | None  # strike above spot with the most call OI added today
    support: Built | None  # strike below spot with the most put OI added today
    edge: bool  # reach runs past the recorded strikes: flows beyond them are not seen
    na_reason: str | None


@dataclass
class _Sums:
    put_added: float = 0.0
    put_removed: float = 0.0
    call_added: float = 0.0
    call_removed: float = 0.0

    def count(self, is_call: bool, d_oi: float, weight: float) -> None:
        q = abs(d_oi) * weight
        if is_call and d_oi > 0:
            self.call_added += q
        elif is_call:
            self.call_removed += q
        elif d_oi > 0:
            self.put_added += q
        else:
            self.put_removed += q

    def plus(self, o: "_Sums") -> None:
        self.put_added += o.put_added
        self.put_removed += o.put_removed
        self.call_added += o.call_added
        self.call_removed += o.call_removed


@dataclass
class _Minute:
    sums: _Sums = field(default_factory=_Sums)
    moved: dict[int, float] = field(default_factory=dict)  # leg index -> OI change this minute


def _flow(s: _Sums, oi_weighted: float, fp: FlowParams) -> Flow:
    puts, calls = s.put_added - s.put_removed, s.call_added - s.call_removed
    total = abs(puts) + abs(calls)
    score = (puts - calls) / total if total else None
    size = abs(puts - calls) / oi_weighted * 100.0 if oi_weighted else None
    lean = 0
    if score is not None and size is not None and abs(score) >= fp.lean and size >= fp.min_pct:
        lean = 1 if score > 0 else -1
    return Flow(
        score=score, size_pct=size, put_added=s.put_added, put_removed=s.put_removed,
        call_added=s.call_added, call_removed=s.call_removed, lean=lean,
    )  # fmt: skip


def _since_open(i: int | None, first: dict[int, float], last: dict[int, float]) -> float | None:
    return last[i] - first[i] if i is not None and i in first else None


def _built(
    legs: list[tuple[OptSeries, _Track]], first: dict[int, float], last: dict[int, float],
    spot: float, is_call: bool,
) -> Built | None:  # fmt: skip
    """OTM strike of one side (calls above spot, puts below) with the most OI added today; ties
    go to the strike nearer spot."""
    best: tuple[float, float, float] | None = None
    for i, (o, _) in enumerate(legs):
        added = _since_open(i, first, last)
        otm = o.strike > spot if is_call else o.strike < spot
        if o.is_call != is_call or not otm or added is None or added <= 0:
            continue
        key = (added, -abs(o.strike - spot), o.strike)
        best = key if best is None or key > best else best
    return Built(strike=best[2], added=best[0]) if best else None


def build_flows(
    inp: DayInputs, p: ContextParams, fp: FlowParams | None = None
) -> tuple[date | None, list[FlowState]]:
    """(expiry used, one FlowState per minute). Reach is p.strikes + 1 strike steps, so the
    strikes that carry weight are the same ATM +/- p.strikes the writing scores use."""
    fp = fp or FlowParams()
    expiry = choose_expiry(inp.day, inp.expiries)
    legs = [(o, _Track(o.oi)) for o in inp.options if o.expiry == expiry]
    strikes = sorted({o.strike for o, _ in legs})
    step = strike_step(strikes)
    reach = (p.strikes + 1) * step if step else None
    leg_at = {(o.strike, o.is_call): i for i, (o, _) in enumerate(legs)}
    spot_tr = _Track(inp.spot)
    first: dict[int, float] = {}  # leg index -> its first OI of the day
    last: dict[int, float] = {}  # leg index -> the last OI seen
    day = _Sums()
    recent: deque[_Minute] = deque(maxlen=fp.window)
    against = 0
    out: list[FlowState] = []
    for m in inp.minutes:
        spot = spot_tr.at(m, inp.max_stale_s)
        now = _Minute()
        live = False  # some leg has OI at m
        oi_weighted = 0.0
        if spot is not None and reach:
            for i, (o, tr) in enumerate(legs):
                oi = tr.at(m, inp.max_stale_s)
                if oi is None:
                    continue  # a stale leg's change is counted on the minute it returns
                live = True
                weight = max(0.0, 1.0 - abs(o.strike - spot) / reach)
                oi_weighted += weight * oi
                seen = last.get(i)
                last[i] = oi
                if seen is None:
                    first[i] = oi
                elif oi != seen:
                    now.moved[i] = oi - seen
                    now.sums.count(o.is_call, oi - seen, weight)
        day.plus(now.sums)
        recent.append(now)
        window = _Sums()
        moved: dict[int, float] = {}
        for x in recent:
            window.plus(x.sums)
            for i, d in x.moved.items():
                moved[i] = moved.get(i, 0.0) + d

        if expiry is None:
            na: str | None = _no_expiry_reason(inp.day, inp.expiries)
        elif spot is None:
            na = "no spot data"
        elif not live:
            na = "no option data"
        else:
            na = None

        rec = _flow(window, oi_weighted, fp)
        then = spot_tr.at(m - timedelta(minutes=fp.window), inp.max_stale_s)
        move = spot - then if spot is not None and then is not None else None
        vs = None
        if move is not None and abs(move) >= fp.price_pts:
            vs = QUIET if rec["lean"] == 0 else WITH if rec["lean"] * move > 0 else AGAINST
        against = against + 1 if vs == AGAINST else 0

        levels: list[Level] = []
        if spot is not None and reach:
            for k in strikes:
                if abs(k - spot) > reach:
                    continue
                c, q = leg_at.get((k, True)), leg_at.get((k, False))
                levels.append(Level(
                    strike=k, ce_day=_since_open(c, first, last),
                    pe_day=_since_open(q, first, last),
                    ce_recent=moved.get(c, 0.0) if c in first else None,
                    pe_recent=moved.get(q, 0.0) if q in first else None,
                ))  # fmt: skip
        out.append(FlowState(
            t=int(m.timestamp()), day=_flow(day, oi_weighted, fp), recent=rec,
            recent_min=len(recent), price_move_pts=move, vs_price=vs, against_min=against,
            levels=levels,
            resistance=_built(legs, first, last, spot, True) if spot is not None else None,
            support=_built(legs, first, last, spot, False) if spot is not None else None,
            edge=bool(spot is not None and reach and strikes
                      and (spot - reach < strikes[0] or spot + reach > strikes[-1])),
            na_reason=na,
        ))  # fmt: skip
    return expiry, out

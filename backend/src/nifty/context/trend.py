"""Price-first market state (C23, display only: never a trade signal).

Per closed NIFTY 1m bar, three price checks (-1/0/+1, None = n/a): spot vs the official previous
close, spot vs the 09:15-09:29 range, spot vs the session VWAP (index hlc3 weighted by the NIFTY
future's 1m volume, the `pine.fut_vwap` line; n/a without futures volume). Raw price trend:
checks UP minus checks DOWN >= 2 -> UP, <= -2 -> DOWN, else MIXED; fewer than two checks -> n/a.
State: no direction -> NO_CLEAR_DIRECTION; a writing rule leaning against price -> CONFLICT (option
data never sets a direction); else BULLISH / BEARISH; no direction before 09:30 (the opening range
and the box's own bias start then). The shown state changes only after the raw state held
`state_hold` consecutive minutes. Minute m uses only data keyed <= m."""

from bisect import bisect_right
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from typing import TypedDict

from nifty.context.params import ContextParams
from nifty.engines.pinekit import SessionVwap
from nifty.timeutil import to_ist

RANGE_END = time(9, 30)  # the opening range is 09:15-09:29; it counts from 09:30
FUT_PX_BAND_PTS = 10.0  # futures buildup since 09:15: price change beyond this counts
FUT_OI_FRAC = 0.005  # and OI change beyond 0.5 % of the first OI (display wording only)
RULE_LABEL = {"iv": "OI+IV", "oi": "Raw OI"}
STATE_LABEL = {
    "BULLISH": "BULLISH",
    "BEARISH": "BEARISH",
    "CONFLICT": "CONFLICT",
    "NO_CLEAR_DIRECTION": "NO CLEAR DIRECTION",
}


@dataclass(frozen=True)
class TrendInputs:
    minutes: list[datetime]  # session 1m bar starts (UTC), closed only
    ohlc: dict[datetime, tuple[float, float, float, float]]  # NIFTY 50 1m
    fut_vol: dict[datetime, float]  # weighting future's 1m volume (volume roll)
    prev_close: float | None  # official previous close (last 1m bar when none stored)
    fut_close: dict[datetime, float]
    fut_oi: dict[datetime, float]  # last OI seen in that minute's ticks


class Checks(TypedDict):
    prev_close: int | None
    range: int | None
    vwap: int | None


class TrendState(TypedDict):
    t: int
    spot: float
    prev_close: float | None
    range_high: float | None  # None before 09:30
    range_low: float | None
    vwap: float | None  # None while no minute has futures volume
    checks: Checks
    price_trend: str  # UP / DOWN / MIXED / n/a
    raw_state: str
    raw_since: int
    state: str  # confirmed
    state_since: int
    scores: dict[str, float | None]  # each rule's day score (None: n/a minute)
    leans: dict[str, int]  # -1 / 0 / +1 at the rule's cut-off
    conflict_rules: list[str]
    w_open: dict[str, float | None]  # score from a 09:15 baseline, per rule given (shown only)
    fut_px_chg_pts: float | None  # since the first futures minute with OI
    fut_oi_chg: float | None
    fut_build: str | None  # long buildup / short buildup / short covering / long unwinding / flat
    watch: list[str]


def side(x: float, ref: float, band: float) -> int:
    return 1 if x > ref + band else -1 if x < ref - band else 0


def price_trend(checks: Sequence[int | None]) -> str:
    vals = [c for c in checks if c is not None]
    if len(vals) < 2:
        return "n/a"
    s = sum(vals)
    return "UP" if s >= 2 else "DOWN" if s <= -2 else "MIXED"


def lean(score: float | None, w_min: float, w_exit: float | None = None, held: int = 0) -> int:
    """-1/0/+1 at the cut-off; a lean already held stays while |score| >= w_exit on its side
    (the box's own bias hysteresis), so a score hovering at the cut-off does not flicker."""
    if score is None:
        return 0
    if held and w_exit is not None and score * held >= w_exit:
        return held
    if abs(score) < w_min:
        return 0
    return 1 if score > 0 else -1


def raw_state(trend: str, leans: Mapping[str, int]) -> tuple[str, list[str]]:
    """(state, rules leaning against price)."""
    if trend not in ("UP", "DOWN"):
        return "NO_CLEAR_DIRECTION", []
    d = 1 if trend == "UP" else -1
    against = [r for r, v in leans.items() if v == -d]
    if against:
        return "CONFLICT", against
    return ("BULLISH" if d > 0 else "BEARISH"), []


def buildup(px_chg: float | None, oi_chg: float | None, oi_base: float | None) -> str | None:
    if px_chg is None or oi_chg is None or not oi_base:
        return None
    p = side(px_chg, 0.0, FUT_PX_BAND_PTS)
    o = side(oi_chg, 0.0, FUT_OI_FRAC * oi_base)
    names = {
        (1, 1): "long buildup",
        (-1, 1): "short buildup",
        (1, -1): "short covering",
        (-1, -1): "long unwinding",
    }
    return names.get((p, o), "flat")


def _lvl(x: float) -> str:
    return f"{x:,.0f}"


def _break_moves(st: TrendState, d: int) -> list[str]:
    """Each single check move that takes the trend in direction d to MIXED (exact rule)."""
    c = st["checks"]
    vals: dict[str, int] = {
        k: v
        for k, v in (("prev_close", c["prev_close"]), ("range", c["range"]), ("vwap", c["vwap"]))
        if v is not None
    }
    s_d = sum(v * d for v in vals.values())
    up = d > 0
    out: list[str] = []
    for k, v in vals.items():
        for target in (0, -d):
            if target == v or s_d - v * d + target * d >= 2:
                continue
            if k == "prev_close" and st["prev_close"] is not None:
                ref = _lvl(st["prev_close"])
                out.append(
                    f"falls back to prev close {ref}"
                    if target == 0 and up
                    else f"rises back to prev close {ref}"
                    if target == 0
                    else f"goes {'below' if up else 'above'} prev close {ref}"
                )
            elif k == "range" and st["range_high"] is not None and st["range_low"] is not None:
                hi, lo = _lvl(st["range_high"]), _lvl(st["range_low"])
                out.append(
                    f"returns inside the opening range {lo}–{hi}"
                    if target == 0
                    else f"breaks the range {'low ' + lo if up else 'high ' + hi}"
                )
            elif k == "vwap" and st["vwap"] is not None:
                out.append(
                    f"comes back to VWAP {_lvl(st['vwap'])}"
                    if target == 0
                    else f"goes {'below' if up else 'above'} VWAP {_lvl(st['vwap'])}"
                )
            break  # the smallest move of this check is enough
    if s_d == 3:  # all three that way: two checks coming back level also ends it
        level = []
        if st["vwap"] is not None:
            level.append(f"VWAP {_lvl(st['vwap'])}")
        if st["range_high"] is not None and st["range_low"] is not None:
            level.append(f"inside the range {_lvl(st['range_low'])}–{_lvl(st['range_high'])}")
        if st["prev_close"] is not None:
            level.append(f"prev close {_lvl(st['prev_close'])}")
        out.append("comes back to two of: " + " · ".join(level))
    return out


def _needs(st: TrendState, d: int) -> str:
    """What a direction needs from price: at least 2 checks that way and none against."""
    w = "above" if d > 0 else "below"
    parts = []
    if st["vwap"] is not None:
        parts.append(f"{w} VWAP {_lvl(st['vwap'])}")
    if st["range_high"] is not None and st["range_low"] is not None:
        edge = st["range_high"] if d > 0 else st["range_low"]
        parts.append(f"{w} range {'high' if d > 0 else 'low'} {_lvl(edge)}")
    if st["prev_close"] is not None:
        parts.append(f"{w} prev close {_lvl(st['prev_close'])}")
    return " · ".join(parts)


def watch_lines(st: TrendState, w_min: Mapping[str, float], hold: int) -> list[str]:
    """Exact conditions of this state machine that would change the raw state (never entries,
    targets or setups). Levels are the current ones."""
    out: list[str] = []
    raw = st["raw_state"]
    if raw != st["state"]:
        # confirmed at the close of the hold-th minute of the run
        at = datetime.fromtimestamp(st["raw_since"], UTC) + timedelta(minutes=hold)
        out.append(f"{STATE_LABEL[raw]} confirms at {to_ist(at).strftime('%H:%M')} if it holds")
    if st["price_trend"] == "n/a":
        out.append("Price checks n/a (missing previous close or VWAP data)")
        return out
    if to_ist(datetime.fromtimestamp(st["t"], UTC)).time() < RANGE_END:
        # before 09:30 no price check can set a direction: say so, not conditions already met
        lean = {"UP": " · price now leans UP", "DOWN": " · price now leans DOWN"}
        out.append("No direction before 09:30 (opening range)" + lean.get(st["price_trend"], ""))
        return out
    if raw == "NO_CLEAR_DIRECTION":
        for d, name, opp in ((1, "BULLISH", "DOWN"), (-1, "BEARISH", "UP")):
            out.append(
                f"{name} needs at least 2 of: {_needs(st, d)}, none against, "
                f"and no rule leaning {opp}"
            )
        return out
    d = 1 if st["price_trend"] == "UP" else -1
    direction = "BULLISH" if d > 0 else "BEARISH"
    if raw == "CONFLICT":
        rel = [
            f"{RULE_LABEL[r]} score {'rises above' if d > 0 else 'falls below'} "
            f"{-d * w_min[r]:+.2f} (now {st['scores'][r]:+.2f})"
            for r in st["conflict_rules"]
            if st["scores"].get(r) is not None
        ]
        if rel:
            out.append(f"{direction} if " + (" and ".join(rel)))
    else:
        for r, v in st["leans"].items():
            sc = st["scores"].get(r)
            if v != -d and sc is not None:
                out.append(
                    f"CONFLICT if {RULE_LABEL[r]} score {'falls to' if d > 0 else 'rises to'} "
                    f"{-d * w_min[r]:+.2f} or {'lower' if d > 0 else 'higher'} (now {sc:+.2f})"
                )
    moves = _break_moves(st, d)
    if moves:
        out.append("NO CLEAR DIRECTION if price " + " or ".join(moves))
    return out


def _at(d: Mapping[datetime, float], keys: list[datetime], m: datetime) -> float | None:
    i = bisect_right(keys, m) - 1
    return d[keys[i]] if i >= 0 else None


def build_trend(
    inp: TrendInputs,
    scores: Mapping[str, Mapping[int, float | None]],
    w_open: Mapping[str, Mapping[int, float | None]],
    w_min: Mapping[str, float],
    p: ContextParams,
    w_exit: Mapping[str, float] | None = None,
) -> list[TrendState]:
    """One TrendState per minute. `scores` / `w_open`: per rule, {state t: day score}; `w_min` /
    `w_exit`: per rule cut-off and hold-on threshold (none: no hysteresis)."""
    vw = SessionVwap()
    hi = lo = None
    rng_hi = rng_lo = None
    fut_keys, oi_keys = sorted(inp.fut_close), sorted(inp.fut_oi)
    base_px = base_oi = None
    out: list[TrendState] = []
    state, since = "NO_CLEAR_DIRECTION", None
    run_state, run_since, run_n = None, 0, 0
    held = {r: 0 for r in scores}
    for m in inp.minutes:
        _o, bar_hi, bar_lo, c = inp.ohlc[m]
        t = int(m.timestamp())
        vw.add((bar_hi + bar_lo + c) / 3, inp.fut_vol.get(m))
        if to_ist(m).time() < RANGE_END:
            hi = bar_hi if hi is None else max(hi, bar_hi)
            lo = bar_lo if lo is None else min(lo, bar_lo)
        elif rng_hi is None and hi is not None and lo is not None:
            rng_hi, rng_lo = hi, lo
        vwap = vw.value if vw.weighted else None
        checks = Checks(
            prev_close=side(c, inp.prev_close, p.trend_pc_band)
            if inp.prev_close is not None
            else None,
            range=(1 if c > rng_hi else -1 if c < rng_lo else 0)
            if rng_hi is not None and rng_lo is not None
            else 0,
            vwap=side(c, vwap, p.trend_vwap_band) if vwap is not None else None,
        )
        trend = price_trend([checks["prev_close"], checks["range"], checks["vwap"]])
        sc = {r: s.get(t) for r, s in scores.items()}
        leans = {r: lean(v, w_min[r], (w_exit or {}).get(r), held[r]) for r, v in sc.items()}
        held = dict(leans)
        raw, against = raw_state(trend, leans)
        if to_ist(m).time() < RANGE_END:  # like the box's bias: no direction before 09:30
            raw, against = "NO_CLEAR_DIRECTION", []
        if since is None:
            since = t
        if raw == run_state:
            run_n += 1
        else:
            run_state, run_since, run_n = raw, t, 1
        if raw != state and run_n >= p.state_hold:
            state, since = raw, run_since
        fpx, foi = _at(inp.fut_close, fut_keys, m), _at(inp.fut_oi, oi_keys, m)
        if base_px is None and fpx is not None and foi is not None:
            base_px, base_oi = fpx, foi
        px_chg = fpx - base_px if fpx is not None and base_px is not None else None
        oi_chg = foi - base_oi if foi is not None and base_oi is not None else None
        st = TrendState(
            t=t,
            spot=c,
            prev_close=inp.prev_close,
            range_high=rng_hi,
            range_low=rng_lo,
            vwap=vwap,
            checks=checks,
            price_trend=trend,
            raw_state=raw,
            raw_since=run_since,
            state=state,
            state_since=since,
            scores=sc,
            leans=leans,
            conflict_rules=against,
            w_open={r: s.get(t) for r, s in w_open.items()},
            fut_px_chg_pts=px_chg,
            fut_oi_chg=oi_chg,
            fut_build=buildup(px_chg, oi_chg, base_oi),
            watch=[],
        )
        st["watch"] = watch_lines(st, w_min, p.state_hold)
        out.append(st)
    return out

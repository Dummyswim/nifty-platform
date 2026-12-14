"""Price-first market state (C23, display only: never a trade signal).

Per closed NIFTY 1m bar, three price checks (-1/0/+1, None = n/a): spot vs the official previous
close, spot vs the 09:15-09:29 range, spot vs the session VWAP (index hlc3 weighted by the NIFTY
future's 1m volume, the `pine.fut_vwap` line; n/a without futures volume). Raw price trend:
checks UP minus checks DOWN >= 2 -> UP, <= -2 -> DOWN, else MIXED; fewer than two checks -> n/a.
State: UP -> BULLISH, DOWN -> BEARISH, else NO_CLEAR_DIRECTION; no direction before 09:30 (the
opening range counts from then). Price alone sets the state: option data is shown beside it
(flows) and never changes it. The shown state changes only after the raw state held
`state_hold` consecutive minutes. Minute m uses only data keyed <= m."""

from bisect import bisect_right
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, time, timedelta
from typing import TypedDict

from nifty.context.params import ContextParams
from nifty.engines.pinekit import SessionVwap
from nifty.timeutil import to_ist

RANGE_END = time(9, 30)  # the opening range is 09:15-09:29; it counts from 09:30
FUT_PX_BAND_PTS = 10.0  # futures buildup since 09:15: price change beyond this counts
FUT_OI_FRAC = 0.005  # and OI change beyond 0.5 % of the first OI (display wording only)
STATE_LABEL = {
    "BULLISH": "BULLISH",
    "BEARISH": "BEARISH",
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


def raw_state(trend: str) -> str:
    return {"UP": "BULLISH", "DOWN": "BEARISH"}.get(trend, "NO_CLEAR_DIRECTION")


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


def _walk(st: TrendState, m: int, done: Callable[[int], bool]) -> tuple[str, float] | None:
    """Move price from spot in direction m (+1 up / -1 down) across the check levels in order; the
    level (label, price) whose crossing first makes `done(sum of checks)` true (bands ignored)."""
    c, spot = st["checks"], st["spot"]
    vals: dict[str, int] = {k: v for k, v in c.items() if isinstance(v, int)}
    steps: list[tuple[float, str, int, str, float]] = []  # (pts away, check, new value, label, lvl)
    for key, name in (("vwap", "VWAP"), ("prev_close", "prev close")):
        ref = st[key]  # type: ignore[literal-required]
        if key in vals and ref is not None and vals[key] != m:
            steps.append(((ref - spot) * m, key, m, f"{name} {_lvl(ref)}", ref))
    hi, lo = st["range_high"], st["range_low"]
    if "range" in vals and hi is not None and lo is not None:
        near, far = (lo, hi) if m > 0 else (hi, lo)  # first back inside, then through the far edge
        names = ("range low", "range high") if m > 0 else ("range high", "range low")
        if vals["range"] == -m:
            steps.append(((near - spot) * m, "range", 0, f"{names[0]} {_lvl(near)}", near))
        if vals["range"] != m:
            steps.append(((far - spot) * m, "range", m, f"{names[1]} {_lvl(far)}", far))
    for _, key, new, label, lvl in sorted(steps):
        vals[key] = new
        if done(sum(vals.values())):
            return label, lvl
    return None


def _move(m: int, label: str, back: bool = False) -> str:
    return f"price {'gets' if m > 0 else 'drops'} {'back ' if back else ''}" + (
        f"{'above' if m > 0 else 'below'} {label}"
    )


def watch_lines(st: TrendState, hold: int) -> list[str]:
    """One line: the next condition of this state machine that changes the state on show (never
    entries, targets or setups). Price conditions name the one level where it flips (bands
    ignored). Levels are the current ones."""
    raw = st["raw_state"]
    if st["price_trend"] == "n/a":
        return ["Price checks n/a (missing previous close or VWAP data)"]
    if to_ist(datetime.fromtimestamp(st["t"], UTC)).time() < RANGE_END:
        # before 09:30 no price check can set a direction: say so, not conditions already met
        leaning = {"UP": " · price now leans UP", "DOWN": " · price now leans DOWN"}
        return ["No direction before 09:30 (opening range)" + leaning.get(st["price_trend"], "")]
    d = 1 if st["price_trend"] == "UP" else -1
    # the level where price moving against d ends direction d
    ends = _walk(st, -d, lambda s: s * d < 2) if st["price_trend"] in ("UP", "DOWN") else None
    if raw != st["state"]:  # a new state is forming: when it confirms and what stops it
        at = datetime.fromtimestamp(st["raw_since"], UTC) + timedelta(minutes=hold)
        head = f"{STATE_LABEL[raw]} confirms at {to_ist(at).strftime('%H:%M')}"
        if raw in ("BULLISH", "BEARISH") and ends:
            return [f"{head} unless {_move(-d, ends[0], back=True)}"]
        return [f"{head} if it holds"]
    if raw == "NO_CLEAR_DIRECTION":
        parts = []
        for m, name in ((1, "BULLISH"), (-1, "BEARISH")):
            hit = _walk(st, m, (lambda s: s >= 2) if m > 0 else (lambda s: s <= -2))
            if hit:
                parts.append((abs(st["spot"] - hit[1]), f"{name} if {_move(m, hit[0])}"))
        line = " · ".join(t for _, t in sorted(parts))  # nearer side first
        return [line] if line else []
    return [f"NO CLEAR DIRECTION if {_move(-d, ends[0])}"] if ends else []


def _at(d: Mapping[datetime, float], keys: list[datetime], m: datetime) -> float | None:
    i = bisect_right(keys, m) - 1
    return d[keys[i]] if i >= 0 else None


def build_trend(inp: TrendInputs, p: ContextParams) -> list[TrendState]:
    """One TrendState per minute."""
    vw = SessionVwap()
    hi = lo = None
    rng_hi = rng_lo = None
    fut_keys, oi_keys = sorted(inp.fut_close), sorted(inp.fut_oi)
    base_px = base_oi = None
    out: list[TrendState] = []
    state, since = "NO_CLEAR_DIRECTION", None
    run_state, run_since, run_n = None, 0, 0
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
        raw = raw_state(trend)
        if to_ist(m).time() < RANGE_END:  # the opening range is not known yet
            raw = "NO_CLEAR_DIRECTION"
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
            fut_px_chg_pts=px_chg,
            fut_oi_chg=oi_chg,
            fut_build=buildup(px_chg, oi_chg, base_oi),
            watch=[],
        )
        st["watch"] = watch_lines(st, p.state_hold)
        out.append(st)
    return out

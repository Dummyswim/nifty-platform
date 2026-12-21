"""Engine pine.zone_reader (display only): reads candles against the daily ladder zones.

It works the four daily zones out itself, with the ladder's formula and settings, and draws none
of them (switch pine.ladder_zones on to see them). Buy / sell volume is that of the NIFTY future,
as in pine.flow_candles. Per chart bar it
  * colours the candle by who was active, whichever way it closed (plot flow_color: the flow
    candles' codes and colour settings); a bar without a range is left alone;
  * reads a doji, hammer or shooting star at a zone by what happened inside it;
  * writes a short reading on every coloured candle (the vendor's stated rule for that colour);
  * marks an M or W once a bar closes through its neckline.
Version 2 adds the narrator's (GTI) rules from nifty.engines.gti, each behind a setting: his M / W
(mw_mode, FAKE for equal tops and two-attempt W), his candle shapes (gti_candles), 3- and 4-flags
and the double trap (gti_patterns), stall marks (stall_marks) and a colour from price alone when
there is no futures flow (proxy_colors). mw_mode="equal", gti_candles, gti_patterns off reproduce
version 1 exactly.
No events and no trades. Every threshold is PROVISIONAL: the vendor's rules are unknown and nothing
here has a tested edge (docs/engines/zone-reader.md).

The live collector stores each 1m bar in the same transaction that runs the engines, so a failure
here must not escape: the first error switches the engine off and shows on the panel.
"""

from collections import deque
from datetime import datetime
from itertools import pairwise
from statistics import median
from typing import Any, Literal

from pydantic import Field

import nifty.engines.pinekit as pk
from nifty.contracts import Bar, EngineOutput, EngineParams, OverlayElement, PlotSpec, UiParams
from nifty.engines.base import register_engine
from nifty.engines.context import EngineContext
from nifty.engines.gti.candles import ShapeParams, gti_shape, proxy_color
from nifty.engines.gti.patterns import DoubleTrap, Flags, GtiMW, Mark, MWFound, stall_kind
from nifty.engines.ladder.zones import LABEL, ZONES, ZoneAtr, zone_ladder
from nifty.engines.zone_reader.patterns import Found, Patterns
from nifty.engines.zone_reader.rules import (
    BUY,
    EXHAUST,
    NAMES,
    OPERATOR,
    SELL,
    base_color,
    candle_shape,
    read,
)

NaN = pk.NaN
SNAPSHOT_VERSION = 2
PLOTS = ("flow_color", "delta", "delta_z", "vol_z")
# the web colours an overlay by ui.color_<role>, so a reading takes its candle's colour
ROLE = {BUY: "strong_buy", SELL: "strong_sell", OPERATOR: "operator", EXHAUST: "exhaustion"}


class ReaderUi(UiParams):
    show_colors: bool = Field(default=True, title="Colour candles")
    show_labels: bool = Field(default=True, title="Show the reading on coloured candles")
    show_patterns: bool = Field(default=True, title="Show M and W patterns")
    show_panel: bool = Field(default=True, title="Show the reader card")
    color_strong_buy: str = Field(default="#2962ff", title="Major buyer candle (blue)")
    color_strong_sell: str = Field(default="#e040fb", title="Major seller candle (magenta)")
    color_operator: str = Field(default="#ffd600", title="Unusual activity candle (yellow)")
    color_exhaustion: str = Field(default="#76ff03", title="Exhausted buying candle (parrot green)")


class ReaderParams(EngineParams):
    fut_roll: Literal["volume", "nearest"] = Field("volume", title="Futures roll rule")
    delta_src: Literal["ticks", "bars"] = Field(
        "ticks", title="Buy / sell volume: futures ticks, or 1m bars (volume x direction)"
    )
    z_len: int = Field(50, ge=5, title="z-score window (bars with flow) [PROVISIONAL]")
    z_min: int = Field(20, ge=2, title="Bars needed before z-scores [PROVISIONAL]")
    k: float = Field(2.0, gt=0, title="Strong / unusual threshold k (z) [PROVISIONAL]")
    atr_method: Literal["rma", "sma"] = Field("rma", title="Daily zones: ATR method (as ladder)")
    d_atr_len: int = Field(20, ge=1, title="Daily zones: ATR length (as ladder)")
    d_slope: float = Field(0.69, gt=0, title="Daily zones: ATR slope (as ladder)")
    doji_body: float = Field(0.1, ge=0, le=1, title="Doji: largest body (of range) [PROVISIONAL]")
    wick_frac: float = Field(
        0.5, gt=0, le=1, title="Hammer / shooting star: smallest wick (of range) [PROVISIONAL]"
    )
    close_frac: float = Field(
        0.6, ge=0, le=1, title="Hammer / shooting star: close this far from the wick end (of range)"
    )
    swing_len: int = Field(3, ge=1, le=10, title="M / W: swing bars on each side [PROVISIONAL]")
    pat_atr_len: int = Field(14, ge=2, le=100, title="M / W: ATR length")
    pat_tol_atr: float = Field(0.5, gt=0, le=5, title="M / W: tops this close (ATR) [PROVISIONAL]")
    pat_depth_atr: float = Field(
        1.0, gt=0, le=10, title="M / W: smallest pullback between the tops (ATR) [PROVISIONAL]"
    )
    pat_max_bars: int = Field(
        40, ge=5, le=300, title="M / W: most bars between the tops [PROVISIONAL]"
    )
    # ---- GTI rules (version 2; nifty.engines.gti). [S] his number, [I] his structure with our
    # numbers, [G] our guess. Every one PROVISIONAL.
    mw_mode: Literal["gti", "equal"] = Field(
        "gti", title="M / W: the narrator's (unequal swings, 3 attempts) or equal tops / bottoms"
    )
    gti_swing_len: int = Field(
        1, ge=1, le=5, title="GTI M / W: swing bars on each side [G] [PROVISIONAL]"
    )
    m_max_bars: int = Field(
        8, ge=3, le=60, title="GTI M: most bars from first low to second top [I] [PROVISIONAL]"
    )
    m_ratio: float = Field(
        1.5, gt=0, le=10, title="GTI M: second swing / first swing at least [G] [PROVISIONAL]"
    )
    equal_atr: float = Field(
        0.2, ge=0, le=5, title="GTI M: tops this close (ATR) = FAKE [G] [PROVISIONAL]"
    )
    w_max_bars: int = Field(
        12, ge=3, le=120, title="GTI W: most bars from attempt 1 to the break [G] [PROVISIONAL]"
    )
    w_touch_atr: float = Field(
        0.15, ge=0, le=5, title="GTI W: attempts this close to the low (ATR) [G] [PROVISIONAL]"
    )
    w_attempts: int = Field(3, ge=2, le=10, title="GTI W: attempts at the low [S]")
    eps_atr: float = Field(0.05, ge=0, le=5, title="GTI: price tolerance (ATR) [G] [PROVISIONAL]")
    shark_lookback: int = Field(
        20, ge=2, le=200, title="GTI W shark: bars before attempt 1 [G] [PROVISIONAL]"
    )
    gti_candles: bool = Field(
        True, title="GTI candle shapes (pin size, belan, strong / master doji)"
    )
    pin_size: float = Field(
        1.5, ge=0, le=10, title="GTI pin: range vs median of last 5 [G] [PROVISIONAL]"
    )
    pin_wick_max: float = Field(
        0.85, gt=0, le=1, title="GTI pin: longest wick (of range) [G] [PROVISIONAL]"
    )
    opp_wick_max: float = Field(
        0.15, ge=0, le=1, title="GTI hammer: other wick at most (of range) [G] [PROVISIONAL]"
    )
    strong_atr: float = Field(
        1.0, ge=0, le=10, title="GTI strong doji: range at least (ATR) [G] [PROVISIONAL]"
    )
    strong_zv: float = Field(
        1.0, le=10, title="GTI strong doji: volume z at least [G] [PROVISIONAL]"
    )
    master_atr: float = Field(
        0.5, ge=0, le=10, title="GTI master doji: range at most (ATR) [G] [PROVISIONAL]"
    )
    master_run: int = Field(
        3, ge=1, le=20, title="GTI master doji: bars in one direction before [G] [PROVISIONAL]"
    )
    belan_diff: float = Field(
        0.2, ge=0, le=1, title="GTI belan: wick difference at most (of range) [G] [PROVISIONAL]"
    )
    belan_min_wick: float = Field(
        0.25, ge=0, le=1, title="GTI belan: both wicks at least (of range) [G] [PROVISIONAL]"
    )
    belan_bf_max: float = Field(
        0.5, ge=0, le=1, title="GTI belan: body at most (of range) [G] [PROVISIONAL]"
    )
    gti_patterns: bool = Field(True, title="GTI 3-flag, 4-flag and double trap marks")
    flag_bf: float = Field(
        0.5, ge=0, le=1, title="GTI 3-flag: body at least (of range) [G] [PROVISIONAL]"
    )
    flag_wait: int = Field(
        5, ge=1, le=50, title="GTI 3-flag: bars to wait for the turn [G] [PROVISIONAL]"
    )
    flag_cv: float = Field(
        0.25, ge=0, le=5, title="GTI 4-flag: range variation at most [G] [PROVISIONAL]"
    )
    trap_bars: int = Field(
        20, ge=1, le=200, title="GTI double trap: bars between the traps [G] [PROVISIONAL]"
    )
    trap_pivots: bool = Field(
        False, title="GTI double trap: also sweeps of the last swing high / low"
    )
    stall_marks: bool = Field(False, title="GTI stall marks (inside bar, equal bodies, diamond)")
    equal_body: float = Field(
        0.1, ge=0, le=1, title="GTI stall: equal bodies within (of range) [G] [PROVISIONAL]"
    )
    proxy_colors: bool = Field(False, title="Colour from price alone when there is no futures flow")
    proxy_size: float = Field(
        1.5, ge=0, le=10, title="Proxy blue / black: range vs median of 20 [G] [PROVISIONAL]"
    )
    proxy_yellow: float = Field(
        2.0, ge=0, le=10, title="Proxy yellow: range vs median of 20 [G] [PROVISIONAL]"
    )
    proxy_yellow_bf: float = Field(
        0.3, ge=0, le=1, title="Proxy yellow: body at most (of range) [G] [PROVISIONAL]"
    )
    ui: ReaderUi = Field(default_factory=ReaderUi)


def trap_levels(
    zones: dict[str, tuple[float, float]] | None, pd_hl: tuple[float, float],
    last_hl: tuple[float, float], pivots: bool,
) -> tuple[list[float], list[float]]:  # fmt: skip
    """Levels a double-trap sweep may take (T-09, "a zone edge, day level or swing"): the outer
    edge of each daily zone (Demand bottoms below, Supply tops above) and the previous day's low /
    high, plus the last confirmed swing low / high when `pivots`. (lows, highs)."""
    z = zones or {}
    lows = [z[k][0] for k in ("demand", "demand_target") if k in z] + [pd_hl[1]]
    highs = [z[k][1] for k in ("supply", "supply_target") if k in z] + [pd_hl[0]]
    if pivots:
        lows.append(last_hl[1])
        highs.append(last_hl[0])
    return lows, highs


def _hhmm(ts: datetime) -> str:
    m = pk.bar_minutes_ist(ts)
    return f"{m // 60:02d}:{m % 60:02d}"


class ZoneReader:
    id = "pine.zone_reader"
    version = "2"
    default_timeframe = "3m"
    Params = ReaderParams
    plots = [
        PlotSpec(name="flow_color", kind="color", role="neutral", pane="overlay"),
        PlotSpec(name="delta", role="hidden"),
        PlotSpec(name="delta_z", role="hidden"),
        PlotSpec(name="vol_z", role="hidden"),
    ]
    warmup_bars = 50
    warmup_sessions = 60  # the daily ATR, as pine.ladder_zones
    uses_fut_flow = True  # runners load ticks-derived flow only for engines that ask

    def __init__(self, params: ReaderParams, ctx: EngineContext) -> None:
        if params.z_min > params.z_len:
            raise ValueError("z_min <= z_len")
        self.p, self.ctx = params, ctx
        self.zd = pk.ZScore(params.z_len, params.z_min)
        self.zv = pk.ZScore(params.z_len, params.z_min)
        self.atr = pk.AtrSess(params.pat_atr_len)
        self.pat = Patterns(
            params.swing_len, params.pat_tol_atr, params.pat_depth_atr, params.pat_max_bars
        )
        self.sp = ShapeParams(
            params.wick_frac, params.close_frac, params.opp_wick_max, params.pin_size,
            params.pin_wick_max, params.doji_body, params.strong_atr, params.strong_zv,
            params.master_atr, params.master_run, params.belan_diff, params.belan_min_wick,
            params.belan_bf_max,
        )  # fmt: skip
        self.gmw = GtiMW(
            params.gti_swing_len, params.m_max_bars, params.m_ratio, params.equal_atr,
            params.w_max_bars, params.w_touch_atr, params.w_attempts, params.eps_atr,
            params.shark_lookback,
        )  # fmt: skip
        self.flags = Flags(params.flag_bf, params.flag_wait, params.flag_cv)
        self.trap = DoubleTrap(params.trap_bars)
        self.ranges: deque[float] = deque(maxlen=20)  # ranges of the bars before (all sessions)
        self.dirs: deque[int] = deque(maxlen=params.master_run)
        self.ohlc: deque[tuple[float, float, float, float]] = deque(maxlen=5)
        self.pd_hl = [NaN, NaN]  # previous session's high / low
        # the daily zones, built as the ladder builds them
        self.datr = ZoneAtr(params.d_atr_len, params.atr_method)
        self.day: str | None = None
        self.dh = self.dl = self.dc = NaN
        self.zones: dict[str, tuple[float, float]] | None = None
        self.touch: dict[str, list[Any]] = {}  # zone -> [inside, visits today]
        self.counts = dict.fromkeys(NAMES.values(), 0)
        self.last: dict[str, Any] = {}  # panel facts
        self.error: str | None = None

    # ---- daily zones ------------------------------------------------------------------------
    def _new_day(self, bar: Bar, day: str) -> None:
        if self.day is not None:
            self.datr.update(self.dh, self.dl, self.dc)
            self.pd_hl = [self.dh, self.dl]
        self.day, self.dh, self.dl, self.dc = day, bar.high, bar.low, bar.close
        a = self.datr.value
        self.zones = None if a != a else zone_ladder(bar.open, a, self.p.d_slope)
        self.touch = {}
        self.counts = dict.fromkeys(NAMES.values(), 0)
        self.last.pop("read", None)
        self.last.pop("pattern", None)
        self.last.pop("mark", None)
        self.pat.reset()
        self.gmw.reset()
        self.flags.reset()
        self.trap.reset()
        self.dirs.clear()
        self.ohlc.clear()

    def _touch(self, bar: Bar) -> tuple[str | None, str | None, bool]:
        """(side, zone, first visit today) of the daily zone the bar overlaps; no side when it
        overlaps none, or zones on both sides."""
        if self.zones is None:
            return None, None, False
        hit = []
        for z in ZONES:
            bot, top = self.zones[z]
            st = self.touch.setdefault(z, [False, 0])
            inside = bar.low <= top and bar.high >= bot
            if inside and not st[0]:
                st[1] += 1
            st[0] = inside
            if inside:
                hit.append(z)
        if len({z.split("_")[0] for z in hit}) != 1:
            return None, None, False
        side = hit[0].split("_")[0]
        zone = hit[0] if side == "supply" else hit[-1]  # the outer zone when a bar spans two
        return side, zone, self.touch[zone][1] == 1

    # ---- buy / sell volume ------------------------------------------------------------------
    def _flow(self, bar: Bar) -> tuple[float, float] | None:
        """(buy, sell) futures volume of the bar: each trade signed (as pine.flow_candles), or
        built from 1m bars, where a minute's futures volume goes to the side its index 1m bar
        closed on (a flat minute is split). None when a minute is missing."""
        if self.p.delta_src == "ticks":
            return self.ctx.flow(bar)
        subs = [bar] if self.ctx.timeframe == "1m" else self.ctx.sub_bars(bar, "1m")
        buy = sell = 0.0
        for m in subs:
            v = self.ctx.proxy_volume(m)
            if v is None:
                return None
            up = 1.0 if m.close > m.open else 0.0 if m.close < m.open else 0.5
            buy, sell = buy + up * v, sell + (1 - up) * v
        return (buy, sell) if subs else None

    # ---- per bar ----------------------------------------------------------------------------
    def _step(self, bar: Bar) -> EngineOutput:
        plots: dict[str, float | None] = dict.fromkeys(PLOTS, NaN)
        out = EngineOutput(plots=plots)
        day = self.ctx.calendar.session_date(bar.bar_start_utc).isoformat()
        new_day = day != self.day
        if new_day:
            self._new_day(bar, day)
        else:
            self.dh, self.dl, self.dc = max(self.dh, bar.high), min(self.dl, bar.low), bar.close
        atr = self.atr.update(bar.high, bar.low, bar.close, new_session=new_day)
        side, zone, first = self._touch(bar)
        t = bar.bar_start_utc.isoformat()
        f = self._flow(bar)
        self.last["flow"] = f is not None
        p, o, h, lo, c = self.p, bar.open, bar.high, bar.low, bar.close
        rs = list(self.ranges)
        med5 = median(rs[-5:]) if len(rs) >= 5 else NaN
        med20 = median(rs) if len(rs) == 20 else NaN
        if f is not None or p.proxy_colors:
            k, proxy = p.k, f is None
            if f is not None:
                delta = f[0] - f[1]
                zd, zv = self.zd.update(delta), self.zv.update(f[0] + f[1])
                base = base_color(zd, zv, k)
            else:
                delta = zd = zv = NaN
                base = proxy_color(o, h, lo, c, med20, p.proxy_size, 0.6, p.proxy_yellow,
                                   p.proxy_yellow_bf)  # fmt: skip
            if p.gti_candles:
                shape = gti_shape(o, h, lo, c, med5, atr, zv, list(self.dirs), self.sp)
            else:
                shape = candle_shape(o, h, lo, c, p.doji_body, p.wick_frac, p.close_frac)
            code, text = read(base, delta, zv, k, shape, side, first)
            if bar.high <= bar.low:
                code = 0  # a minute the index did not move (a frozen feed): nothing to read
            plots["flow_color"] = float(code) if code else NaN
            if not proxy:
                plots.update(delta=delta, delta_z=zd, vol_z=zv)
                self.last["z"] = pk.enc([zd, zv])
            if code:
                self.counts[NAMES[code]] += 1
                self.last["read"] = [_hhmm(bar.bar_start_utc), NAMES[code], text]
                out.overlay_ops.append(
                    OverlayElement(
                        id=f"zr:read:{t}",
                        kind="label",
                        t0=bar.bar_start_utc,
                        p0=bar.high,
                        text=text,
                        style={"role": ROLE[code]},
                        meta={"code": code, "zone": zone, "shape": shape, "first_touch": first}
                        | ({"proxy": True} if proxy else {}),
                    )
                )
        self._patterns(out, bar, t, atr)
        self.ranges.append(h - lo)
        self.dirs.append((c > o) - (c < o))
        self.ohlc.append((o, h, lo, c))
        return out

    def _patterns(self, out: EngineOutput, bar: Bar, t: str, atr: float) -> None:
        p, o, h, lo, c = self.p, bar.open, bar.high, bar.low, bar.close
        if p.mw_mode == "equal":
            for found in self.pat.step(t, h, lo, c, atr):
                self._draw(out, found, bar)
        if p.gti_patterns:
            lows, highs = trap_levels(
                self.zones, (self.pd_hl[0], self.pd_hl[1]),
                (self.gmw.last_high, self.gmw.last_low), p.trap_pivots,
            )  # fmt: skip
            tr = self.trap.step(t, h, lo, c, lows, highs, p.eps_atr * atr)
            for m in [*self.flags.step(t, o, h, lo, c), *([tr] if tr else [])]:
                self._mark(out, m, bar)
        if p.mw_mode == "gti" or p.gti_patterns:
            for mw in self.gmw.step(t, o, h, lo, c, atr):
                if p.mw_mode == "gti":
                    self._draw(out, mw, bar)
        if p.stall_marks:
            kind = stall_kind([*self.ohlc, (o, h, lo, c)], p.equal_body)
            if kind is not None:
                self._mark(out, Mark("T-08", "stall", t, c, 0, NaN, t), bar, f"stall: {kind}")

    def _mark(self, out: EngineOutput, m: Mark, bar: Bar, text: str | None = None) -> None:
        role = "bull" if m.d > 0 else "bear" if m.d < 0 else "neutral"
        base = f"zr:pat:{'stall' if m.rule == 'T-08' else 'gti:' + m.kind}:{m.t}"
        text = text or m.kind
        out.overlay_ops.append(
            OverlayElement(
                id=base, kind="marker", t0=bar.bar_start_utc, p0=m.price, text=text,
                style={"role": role}, meta={"rule": m.rule, "d": m.d},
            )
        )  # fmt: skip
        if m.target == m.target:
            out.overlay_ops.append(
                OverlayElement(
                    id=f"{base}:target", kind="hline", t0=datetime.fromisoformat(m.t0),
                    t1=bar.bar_start_utc, p0=m.target,
                    style={"role": role, "dashed": True, "width": 1}, meta={"rule": m.rule},
                )
            )  # fmt: skip
        self.last["mark"] = [_hhmm(bar.bar_start_utc), text, m.price]

    def _draw(self, out: EngineOutput, f: Found | MWFound, bar: Bar) -> None:
        name, role = ("M", "bear") if f.top else ("W", "bull")
        gti: dict[str, Any] = {}
        if isinstance(f, MWFound):
            whale = not f.top and not f.fake and self._below_demand(f.low)
            gti = {"rule": "T-03" if f.top else "T-05", "fake": f.fake, "whale": whale,
                   "shark": f.shark}  # fmt: skip
            if f.fake:
                name, role = f"{name} FAKE", "neutral"
            elif whale or (f.shark and not f.top):
                name += " (whale)" if whale else " (shark)"
        zone = None
        if self.zones is not None:
            for lo, h in reversed(f.ends):  # the second top (bottom) first
                for z in ZONES:
                    bot, top = self.zones[z]
                    if zone is None and z.startswith("supply") == f.top and lo <= top and h >= bot:
                        zone = z
        text = f"{name} at {LABEL[zone]}" if zone else name
        (t_first, _), (t_second, p_second), (t_break, _) = f.pts[-4], f.pts[-2], f.pts[-1]
        base = f"zr:pat:{t_second}:{name.split()[0]}"
        for i, ((t0, p0), (t1, p1)) in enumerate(pairwise(f.pts)):
            out.overlay_ops.append(
                OverlayElement(
                    id=f"{base}:leg{i}",
                    kind="line",
                    t0=datetime.fromisoformat(t0),
                    t1=datetime.fromisoformat(t1),
                    p0=p0,
                    p1=p1,
                    style={"role": role},
                )
            )
        out.overlay_ops.append(
            OverlayElement(
                id=f"{base}:neck",
                kind="hline",
                t0=datetime.fromisoformat(t_first),
                t1=datetime.fromisoformat(t_break),
                p0=f.neck,
                style={"role": role, "dashed": True, "width": 1},
            )
        )
        out.overlay_ops.append(
            OverlayElement(
                id=f"{base}:tag",
                kind="marker",
                t0=datetime.fromisoformat(t_second),
                p0=p_second,
                text=text,
                style={"role": role},
                meta={"pattern": name.split()[0], "zone": zone} | gti,
            )
        )
        self.last["pattern"] = [_hhmm(bar.bar_start_utc), text, f.neck]

    def _below_demand(self, low: float) -> bool:
        """T-06 whale: the W's low is under the daily demand zone nearest to it."""
        if self.zones is None:
            return False
        bot, top = min((self.zones[z] for z in ("demand", "demand_target")),
                       key=lambda b: abs((b[0] + b[1]) / 2 - low))  # fmt: skip
        return low < bot

    # ---- Engine protocol --------------------------------------------------------------------
    def on_bar(self, bar: Bar) -> EngineOutput:
        if self.error is None:
            try:
                return self._step(bar)
            except Exception as e:  # noqa: BLE001  (see the module docstring)
                self.error = f"{type(e).__name__}: {e}"
        plots: dict[str, float | None] = dict.fromkeys(PLOTS, NaN)
        return EngineOutput(plots=plots)

    def on_provisional(self, bar: Bar) -> EngineOutput:
        return EngineOutput()

    def snapshot(self) -> dict[str, Any]:
        return {
            "v": SNAPSHOT_VERSION,
            "zd": self.zd.state(),
            "zv": self.zv.state(),
            "atr": self.atr.state(),
            "pat": self.pat.state(),
            "gmw": self.gmw.state(),
            "flags": self.flags.state(),
            "trap": self.trap.state(),
            "ranges": list(self.ranges),
            "dirs": list(self.dirs),
            "ohlc": [list(x) for x in self.ohlc],
            "pd_hl": pk.enc(self.pd_hl),
            "datr": self.datr.state(),
            "day": self.day,
            "dhlc": pk.enc([self.dh, self.dl, self.dc]),
            "zones": None if self.zones is None else {z: list(v) for z, v in self.zones.items()},
            "touch": {z: list(v) for z, v in self.touch.items()},
            "counts": dict(self.counts),
            "last": dict(self.last),
            "error": self.error,
        }

    def restore(self, snap: dict[str, Any]) -> None:
        if snap.get("v") != SNAPSHOT_VERSION:
            raise ValueError(f"unsupported zone reader snapshot version {snap.get('v')!r}")
        self.zd.load(snap["zd"])
        self.zv.load(snap["zv"])
        self.atr.load(snap["atr"])
        self.pat.load(snap["pat"])
        self.gmw.load(snap["gmw"])
        self.flags.load(snap["flags"])
        self.trap.load(snap["trap"])
        self.ranges.clear()
        self.ranges.extend(snap["ranges"])
        self.dirs.clear()
        self.dirs.extend(snap["dirs"])
        self.ohlc.clear()
        self.ohlc.extend((x[0], x[1], x[2], x[3]) for x in snap["ohlc"])
        self.pd_hl = list(pk.dec(snap["pd_hl"]))
        self.datr.load(snap["datr"])
        self.day = snap["day"]
        self.dh, self.dl, self.dc = pk.dec(snap["dhlc"])
        z = snap["zones"]
        self.zones = None if z is None else {k: (v[0], v[1]) for k, v in z.items()}
        self.touch = {k: list(v) for k, v in snap["touch"].items()}
        self.counts = dict(snap["counts"])
        self.last = dict(snap["last"])
        self.error = snap["error"]

    def panel(self) -> dict[str, Any] | None:
        if self.error is not None:
            rows = [("Engine error (switched off)", self.error, "warn")]
        elif self.day is None:
            return None
        else:
            rows = self._rows()
        return {"rows": [{"label": a, "value": b, "role": r} for a, b, r in rows]}

    def _rows(self) -> list[tuple[str, str, str]]:
        lt, c = self.last, self.counts
        if self.zones is None:
            zones = f"warming up ({self.datr.n}/{self.p.d_atr_len} sessions)"
        else:
            (s_bot, s_top), (d_bot, d_top) = self.zones["supply"], self.zones["demand"]
            zones = f"Supply {s_bot:.1f} - {s_top:.1f}, Demand {d_bot:.1f} - {d_top:.1f}"
        src = "futures ticks" if self.p.delta_src == "ticks" else "futures 1m volume x index 1m bar"
        rows = [("Daily zones", zones, "neutral")]
        if lt.get("flow"):
            zd, zv = pk.dec(lt["z"])
            z = " / ".join("n/a" if x != x else f"{x:.1f}" for x in (zd, zv))
            rows += [("Buy / sell volume", src, "neutral"), ("Delta z / volume z", z, "neutral")]
        else:
            rows.append(("Buy / sell volume", f"none for the last bar ({src})", "warn"))
        rows += [
            ("Today blue / magenta / yellow / green",
             f"{c['blue']} / {c['magenta']} / {c['yellow']} / {c['green']}", "info"),
            ("Last reading", "{} {}: {}".format(*lt["read"]) if "read" in lt else "none today",
             "neutral"),
            ("Last pattern",
             "{} {}, neckline {:.1f}".format(*lt["pattern"]) if "pattern" in lt else "none today",
             "neutral"),
        ]  # fmt: skip
        p = self.p
        if p.mw_mode == "gti" or p.gti_candles or p.gti_patterns or p.stall_marks or p.proxy_colors:
            on = {True: "on", False: "off"}
            rows += [
                ("GTI", f"M / W {p.mw_mode} · candles {on[p.gti_candles]} · patterns "
                 f"{on[p.gti_patterns]} · stall {on[p.stall_marks]} · proxy {on[p.proxy_colors]}",
                 "neutral"),
                ("Last GTI mark", "{} {} at {:.1f}".format(*lt["mark"]) if "mark" in lt
                 else "none today", "neutral"),
            ]  # fmt: skip
        rows.append(("Rules", "PROVISIONAL (vendor rules unknown, no tested edge)", "warn"))
        return rows


register_engine(ZoneReader, ready=True)

"""Ghost Map core, step 1a ("the map"): one pure step per closed chart bar, `BarIn -> Out`.

Per bar: session roll and zones (D and W via `gti.zones.ZoneTrack`, 4H from the daily ATR at each 4h
bucket), ATR, colour (A3 `base_color` from futures flow, else the OHLC proxy, tagged), read (A2),
candle shape (C-01, C-03..C-05), unstructured (C-06), probability class (C-07), swings and
structure (A5), compression and its type (S-03, S-05, decided on the session's first bar),
accumulation (S-04), golden line (B-01, B-02), phase (P-03), day type (P-04), patterns (T-01..T-03,
T-05, T-06, T-08, T-09), gaps (G-01..G-05, G-07). No trades in step 1a.
"""

from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from itertools import pairwise
from statistics import median
from typing import Any

import nifty.engines.gti.zones as gz
import nifty.engines.pinekit as pk
from nifty.engines.ghost_map.gaps import GapHit, Gaps
from nifty.engines.ghost_map.params import GhostParams
from nifty.engines.ghost_map.state import (
    PHASE_CODE,
    day_type,
    distinct_sets,
    in_overlap,
    phase,
    retrace,
    structure,
    sweep_levels,
)
from nifty.engines.gti.candles import ShapeParams, geom, gti_shape, proxy_color, structure_read
from nifty.engines.gti.codes import BELAN, DOJIS, HAMMER, MASTER_DOJI, OPERATOR, STAR, STRONG_DOJI
from nifty.engines.gti.patterns import (
    DoubleTrap,
    Flags,
    GtiMW,
    Mark,
    MWFound,
    stall_kind,
    sweep_hi,
    sweep_lo,
)
from nifty.engines.ladder.zones import LABEL, zone_ladder
from nifty.engines.zone_reader.engine import trap_levels
from nifty.engines.zone_reader.rules import base_color

NaN = pk.NaN
PLOTS = ("gm_color", "phase", "score", "bias", "golden")
FLOAT_FACTS = ("golden", "magnet", "acc_gap", "atr_d")


@dataclass(frozen=True)
class BarIn:
    t: datetime  # bar start (UTC)
    t_end: datetime
    day: str  # session date, ISO
    sess_end: datetime
    bucket4h: str  # start of the 4h bucket, ISO
    o: float
    h: float
    lo: float
    c: float
    flow: tuple[float, float] | None  # futures (buy, sell) volume; None = no ticks
    vol: float | None  # futures volume (golden VWAP / POC); None = unknown


@dataclass
class Draw:
    id: str
    kind: str
    t0: datetime
    rule: str
    t1: datetime | None = None
    p0: float | None = None
    p1: float | None = None
    text: str | None = None
    role: str = "neutral"
    dashed: bool = False
    meta: dict[str, Any] = field(default_factory=dict)


@dataclass
class Out:
    plots: dict[str, float | None]
    draws: list[Draw] = field(default_factory=list)
    events: list[tuple[str, dict[str, Any]]] = field(default_factory=list)


def _num(x: float) -> float | None:
    return None if x != x else round(x, 2)


class GhostCore:
    def __init__(self, p: GhostParams) -> None:
        if p.z_min > p.z_len or p.corr_lo > p.corr_hi:
            raise ValueError("z_min <= z_len and corr_lo <= corr_hi")
        self.p = p
        self.sp = ShapeParams(
            p.pin_wick, p.close_frac, p.opp_wick_max, p.pin_size, p.pin_wick_max, p.doji_body,
            p.strong_atr, p.strong_zv, p.master_atr, p.master_run, p.belan_diff,
            p.belan_min_wick, p.belan_bf_max,
        )  # fmt: skip
        self.zt = gz.ZoneTrack(p.d_atr_len, p.d_slope, p.w_atr_len, p.w_slope, p.atr_method,
                               p.vp_bin_pts)  # fmt: skip
        self.atr = pk.AtrSess(p.atr_len)
        self.zd, self.zv = pk.ZScore(p.z_len, p.z_min), pk.ZScore(p.z_len, p.z_min)
        self.ph, self.pl = (
            pk.PivotHigh(p.swing_len, p.swing_len),
            pk.PivotLow(p.swing_len, p.swing_len),
        )
        self.gmw = GtiMW(p.mw_swing, p.m_max_bars, p.m_ratio, p.equal_atr, p.w_max_bars,
                         p.w_touch_atr, p.w_attempts, p.eps_atr, p.shark_lookback)  # fmt: skip
        self.flags = Flags(p.flag_bf, p.flag_wait, p.flag_cv)
        self.trap = DoubleTrap(p.trap_bars)
        self.gaps = Gaps(p.gap_touch_atr, p.gap_valid_pts)
        self.n = 0  # bars seen (all sessions)
        self.day: str | None = None
        self.day_open = NaN
        self.pd_hl = [NaN, NaN]  # previous session's high / low
        self.dhl = [NaN, NaN]  # this session's high / low
        self.prev_hl = [NaN, NaN]  # the previous bar's high / low
        self.h4_key: str | None = None
        self.h4: gz.Zones | None = None
        self.ranges: deque[float] = deque(maxlen=20)
        self.dirs: deque[int] = deque(maxlen=p.master_run)
        self.ohlc: deque[tuple[float, float, float, float]] = deque(maxlen=5)
        self.win: deque[tuple[float, float, float]] = deque(maxlen=p.dist_bars)  # h, l, delta
        self.swing_hl: list[list[float]] = [[], []]  # last two confirmed swing highs, lows
        self.last_swing: list[Any] | None = None  # [is_high, price] of the latest swing
        self.prev_swing: list[Any] | None = None
        self.leg_hi = self.leg_lo = NaN
        self.leg_up = 0  # bars since the last swing low with closes above it
        self.recent: deque[tuple[float, float]] = deque(maxlen=p.swing_len + 1)  # (h, l)
        self.last_sweep = -999
        self.last_yellow: datetime | None = None
        self.comp: dict[str, Any] | None = None  # today's compression (decided on bar 1)
        self.first_phase = "none"
        self.dtype = "range"
        self.state_key: tuple[Any, ...] | None = None
        self.seg: list[Any] | None = (
            None  # [line t1 iso, t iso, price]: where the next segment starts
        )
        self.last: dict[str, Any] = {}  # panel facts

    # ---- helpers ----------------------------------------------------------------------------
    def sets(self) -> dict[str, gz.Zones]:
        s = {"D": self.zt.day_zones, "W": self.zt.week_zones, "4H": self.h4}
        return {k: v for k, v in s.items() if v is not None}

    def _roll(self, b: BarIn) -> None:
        if self.day is not None:
            self.pd_hl = list(self.dhl)
        self.day, self.day_open, self.dhl = b.day, b.o, [b.h, b.lo]
        for d in (self.gmw, self.flags, self.trap):
            d.reset()
        self.ohlc.clear()
        self.win.clear()
        self.comp = None
        self.first_phase, self.dtype = "none", "range"

    def _colour(self, b: BarIn, med20: float) -> tuple[int, float, float, bool]:
        """(code, zd, zv, proxy)."""
        if b.flow is not None:
            buy, sell = b.flow
            zd, zv = self.zd.update(buy - sell), self.zv.update(buy + sell)
            return base_color(zd, zv, self.p.k), zd, zv, False
        p = self.p
        code = proxy_color(b.o, b.h, b.lo, b.c, med20, p.proxy_size, p.proxy_bf, p.proxy_yellow,
                           p.proxy_yellow_bf)  # fmt: skip
        return code, NaN, NaN, True

    def _swings(self, b: BarIn) -> None:
        self.recent.append((b.h, b.lo))  # the pivot bar and the bars confirming it
        sh, sl = self.ph.update(b.h), self.pl.update(b.lo)
        for is_high, v in ((True, sh), (False, sl)):
            if v != v:
                continue
            lst = self.swing_hl[0 if is_high else 1]
            lst[:] = [*lst[-1:], v]
            self.prev_swing, self.last_swing = self.last_swing, [is_high, v]
            if is_high:  # the new leg down starts at the pivot bar: its low since then
                self.leg_lo = min(x[1] for x in self.recent)
            else:
                self.leg_hi, self.leg_up = max(x[0] for x in self.recent), self.p.swing_len
        self.leg_hi = b.h if self.leg_hi != self.leg_hi else max(self.leg_hi, b.h)
        self.leg_lo = b.lo if self.leg_lo != self.leg_lo else min(self.leg_lo, b.lo)
        sl_price = self.swing_hl[1][-1] if self.swing_hl[1] else NaN
        self.leg_up = self.leg_up + 1 if sl_price == sl_price and b.c > sl_price else 0

    # ---- the step ---------------------------------------------------------------------------
    def step(self, b: BarIn) -> Out:
        p = self.p
        out = Out(plots=dict.fromkeys(PLOTS, NaN))
        new_day = b.day != self.day
        if new_day:
            self._roll(b)
        else:
            self.dhl = [max(self.dhl[0], b.h), min(self.dhl[1], b.lo)]
        self.zt.step(b.day, b.o, b.h, b.lo, b.c, b.vol)
        atr_d = self.zt.atr_d
        if b.bucket4h != self.h4_key:  # 4H zones from the daily ATR, fixed at the bucket's open
            self.h4_key = b.bucket4h
            self.h4 = None if atr_d != atr_d else zone_ladder(b.o, atr_d, p.h4_slope)
        atr = self.atr.update(b.h, b.lo, b.c, new_session=new_day)
        eps = p.eps_atr * atr if atr == atr else 0.0
        rs = list(self.ranges)
        med5 = median(rs[-5:]) if len(rs) >= 5 else NaN
        med20 = median(rs) if len(rs) == 20 else NaN
        o, h, lo, c = b.o, b.h, b.lo, b.c
        col, zd, zv, proxy = self._colour(b, med20)
        g = geom(o, h, lo, c)
        updown = (c > o) - (c < o)
        read = structure_read(g, updown, p.read_wick, p.money_bf)
        shape = gti_shape(o, h, lo, c, med5, atr, zv, list(self.dirs), self.sp)
        pin = 0
        if g.r > 0 and med5 == med5 and g.r >= p.pin_size * med5:
            if p.pin_wick * g.r <= g.lw <= p.pin_wick_max * g.r:
                pin = 1
            elif p.pin_wick * g.r <= g.uw <= p.pin_wick_max * g.r:
                pin = -1
        structured = pin != 0 or shape in (HAMMER, BELAN) or shape in DOJIS or g.bf >= p.money_bf
        unstructured = g.r > 0 and not structured
        sets = self.sets()
        at_buy = any(lo <= z[k][1] and h >= z[k][0] for z in sets.values() for k in gz.BUYZ)
        at_sell = any(lo <= z[k][1] and h >= z[k][0] for z in sets.values() for k in gz.SELLZ)
        if at_buy and at_sell:
            at_buy = at_sell = False
        cls = self._c07(read, updown, shape, at_buy, at_sell)
        leg_prev = (self.leg_hi, self.leg_lo)  # the leg before this bar (G-01)
        self._swings(b)
        st = structure(self.swing_hl[0], self.swing_hl[1])
        # manipulation inputs: a sweep of a zone edge or a day level; a yellow candle
        lows, highs = sweep_levels(sets, (self.pd_hl[0], self.pd_hl[1]))
        if any(sweep_lo(lo, c, x, eps) for x in lows) or any(sweep_hi(h, c, x, eps) for x in highs):
            self.last_sweep = self.n
        if col == OPERATOR:
            self.last_yellow = b.t
        manip = self.n - self.last_sweep < p.sweep_bars or (
            self.last_yellow is not None
            and b.t - self.last_yellow < timedelta(minutes=p.yellow_min)
        )
        if new_day:
            self._compression(b, distinct_sets(sets), atr, out)
        comp = self.comp is not None and self.comp["on"]
        gap = gz.accumulation_gap(distinct_sets(sets), atr_d)
        acc = gap == gap and gap >= p.acc_atr
        dz = self.zt.day_zones
        inside_bf = dz is not None and dz["demand"][1] <= c <= dz["supply"][0]
        self.win.append((h, lo, NaN if b.flow is None else b.flow[0] - b.flow[1]))
        dist = False
        if len(self.win) == p.dist_bars and self.leg_up >= p.dist_bars and atr_d == atr_d:
            ds = [w[2] for w in self.win]
            rng = max(w[0] for w in self.win) - min(w[1] for w in self.win)
            dist = all(x == x for x in ds) and sum(ds) < 0 and rng <= p.dist_range * atr_d
        corr = False
        if self.last_swing is not None and self.prev_swing is not None:
            if self.last_swing[0] != self.prev_swing[0]:
                r = retrace(self.prev_swing[1], self.last_swing[1], c)
                corr = r == r and p.corr_lo <= r <= p.corr_hi
        ph = phase(compression=comp, manipulation=manip, accumulation=acc, inside_bf=inside_bf,
                   distribution=dist, correction=corr)  # fmt: skip
        if new_day:
            self.first_phase = ph
        if self.dtype == "range":
            self.dtype = day_type(self.first_phase, c, self.day_open, atr_d, p.dir_atr)
        gl = self.zt.golden(p.golden_src)
        side = gz.golden_side(c, gl, eps) if gl == gl else 0
        mag = gz.magnet(c, gl, atr_d) if gl == gl else NaN
        if new_day and p.show_states:
            self._day_draws(b, gl, out)
        if p.show_candles:
            self._candle(b, shape, pin, out)
        self._patterns(b, atr, eps, out)
        self._gaps(b, atr, leg_prev, out)
        # outputs
        out.plots.update({
            "gm_color": float(col) if p.show_colors and col else NaN,
            "phase": float(PHASE_CODE[ph]),
            "bias": float(side) if gl == gl else NaN,
            "golden": gl,
        })  # fmt: skip
        ctype = self.comp["type"] if comp and self.comp else None
        key = (ph, ctype, self.dtype, proxy)
        if key != self.state_key:
            self.state_key = key
            out.events.append(("state", {"phase": ph, "compression": ctype,
                                         "day_type": self.dtype, "proxy": proxy}))  # fmt: skip
        self.last.update({
            "phase": ph, "dtype": self.dtype, "structure": st, "golden": gl, "side": side,
            "magnet": mag, "proxy": proxy, "col": col, "read": read, "cls": cls,
            "acc_gap": gap, "sets": sorted(sets), "unstructured": unstructured,
            "atr_d": atr_d, "atr_n": self.zt.datr.n,
        })  # fmt: skip
        # remember for the next bar
        self.ranges.append(g.r)
        self.dirs.append(updown)
        self.ohlc.append((o, h, lo, c))
        self.prev_hl = [h, lo]
        self.n += 1
        return out

    def _c07(self, read: int, updown: int, shape: str | None, at_buy: bool, at_sell: bool) -> str:
        """C-07 probability class (his claimed odds, to test)."""
        if read != 0 and ((read > 0 and at_buy) or (read < 0 and at_sell)):
            return "struct_sr"
        if read != 0 and read != updown:
            return "opp_colour"
        if shape == HAMMER and at_sell:
            return "hammer_top"
        return "with_colour"

    def _compression(self, b: BarIn, sets: dict[str, gz.Zones], atr: float, out: Out) -> None:
        p = self.p
        ov = gz.compression(sets)
        if ov is None:
            self.comp = {"on": False, "type": None}
            return
        on = in_overlap(ov.bot, ov.top, b.c, atr, p.comp_atr)
        ctype = gz.compression_type(ov, sets, p.level_r, p.zone_r, p.area_span, p.area_count)
        pair = f"{ov.buy_tf} {LABEL[ov.buy_zone]} / {ov.sell_tf} {LABEL[ov.sell_zone]}"
        self.comp = {"on": on, "type": ctype, "pair": pair, "bot": ov.bot, "top": ov.top}
        if p.show_states and on:
            out.draws.append(Draw(
                f"gm:ov:{b.day}", "zone", b.t, "S-03", t1=b.sess_end, p0=ov.top, p1=ov.bot,
                text=f"compression ({ctype})", meta={"status": "active", "top": ov.top,
                                                     "bot": ov.bot, "type": ctype},
            ))  # fmt: skip

    def _day_draws(self, b: BarIn, gl: float, out: Out) -> None:
        dz = self.zt.day_zones
        if dz is not None:
            bot, top = dz["demand"][1], dz["supply"][0]
            out.draws.append(Draw(
                f"gm:bf:{b.day}", "zone", b.t, "S-01", t1=b.sess_end, p0=top, p1=bot,
                text="battlefield", meta={"status": "projected", "top": top, "bot": bot},
            ))  # fmt: skip
        if gl == gl:
            out.draws.append(Draw(
                f"gm:golden:{b.day}", "hline", b.t, "B-01", t1=b.sess_end, p0=gl,
                text=f"golden ({self.p.golden_src})", role="neutral", dashed=True,
            ))  # fmt: skip

    def _candle(self, b: BarIn, shape: str | None, pin: int, out: Out) -> None:
        text = None
        if shape in (HAMMER, STAR, STRONG_DOJI, MASTER_DOJI, BELAN):
            text = shape
        elif pin:
            text = "pin (bull)" if pin > 0 else "pin (bear)"
        if text is None:
            return
        rule = {HAMMER: "C-03", STAR: "C-03", BELAN: "C-04"}.get(str(shape), "C-05")
        rule = "C-01" if text.startswith("pin") else rule
        bull = text in (HAMMER, "pin (bull)")
        role = "bull" if bull else "bear" if text in (STAR, "pin (bear)") else "neutral"
        out.draws.append(Draw(f"gm:candle:{b.t.isoformat()}", "label", b.t, rule,
                              p0=b.lo if bull else b.h, text=text, role=role))  # fmt: skip

    def _patterns(self, b: BarIn, atr: float, eps: float, out: Out) -> None:
        t = b.t.isoformat()
        o, h, lo, c = b.o, b.h, b.lo, b.c
        lows, highs = trap_levels(
            self.zt.day_zones, (self.pd_hl[0], self.pd_hl[1]),
            (self.gmw.last_high, self.gmw.last_low), self.p.trap_pivots,
        )  # fmt: skip
        tr = self.trap.step(t, h, lo, c, [x for x in lows if x == x], [x for x in highs if x == x],
                            eps)  # fmt: skip
        marks = [*self.flags.step(t, o, h, lo, c), *([tr] if tr else [])]
        found = self.gmw.step(t, o, h, lo, c, atr)
        kind = stall_kind([*self.ohlc, (o, h, lo, c)], self.p.equal_body)
        if kind is not None:
            marks.append(Mark("T-08", "stall", t, c, 0, NaN, t))
        for m in marks:
            self.last["pattern"] = [m.kind, m.d]
            if self.p.show_patterns:
                self._mark(b, m, out, f"stall: {kind}" if m.rule == "T-08" else m.kind)
        for f in found:
            self.last["pattern"] = [("M" if f.top else "W") + (" FAKE" if f.fake else ""),
                                    -1 if f.top else 1]  # fmt: skip
            if self.p.show_patterns:
                self._mw(b, f, out)

    def _mark(self, b: BarIn, m: Mark, out: Out, text: str) -> None:
        role = "bull" if m.d > 0 else "bear" if m.d < 0 else "neutral"
        base = f"gm:pat:{m.kind.replace(' ', '_')}:{m.t}"
        out.draws.append(Draw(base, "marker", b.t, m.rule, p0=m.price, text=text, role=role,
                              meta={"d": m.d}))  # fmt: skip
        if m.target == m.target:
            out.draws.append(Draw(f"{base}:target", "hline", datetime.fromisoformat(m.t0), m.rule,
                                  t1=b.t, p0=m.target, role=role, dashed=True))  # fmt: skip

    def _mw(self, b: BarIn, f: MWFound, out: Out) -> None:
        name, role, rule = ("M", "bear", "T-03") if f.top else ("W", "bull", "T-05")
        dz = self.zt.day_zones
        whale = (not f.top and not f.fake and dz is not None
                 and f.low < min(dz[k][0] for k in gz.BUYZ))  # fmt: skip
        if f.fake:
            name, role = f"{name} FAKE", "neutral"
        elif whale or (f.shark and not f.top):
            name += " (whale)" if whale else " (shark)"
        (t_first, _), (t_second, p_second), (t_break, _) = f.pts[-4], f.pts[-2], f.pts[-1]
        base = f"gm:pat:{name.split()[0]}:{t_second}"
        for i, ((t0, p0), (t1, p1)) in enumerate(pairwise(f.pts)):
            out.draws.append(Draw(f"{base}:leg{i}", "line", datetime.fromisoformat(t0), rule,
                                  t1=datetime.fromisoformat(t1), p0=p0, p1=p1,
                                  role=role))  # fmt: skip
        out.draws.append(Draw(f"{base}:neck", "hline", datetime.fromisoformat(t_first), rule,
                              t1=datetime.fromisoformat(t_break), p0=f.neck, role=role,
                              dashed=True))  # fmt: skip
        out.draws.append(Draw(f"{base}:tag", "marker", datetime.fromisoformat(t_second), rule,
                              p0=p_second, text=name, role=role,
                              meta={"fake": f.fake, "whale": whale, "shark": f.shark}))  # fmt: skip

    def _gaps(self, b: BarIn, atr: float, leg: tuple[float, float], out: Out) -> None:
        hits = self.gaps.step(self.n, b.t, b.o, b.h, b.lo, b.c, self.prev_hl[0], self.prev_hl[1],
                              leg[0], leg[1], atr)  # fmt: skip
        for x in hits:
            self.last["gap"] = [x.kind, x.d, x.extra.get("cnt", x.extra.get("n"))]
            if self.p.show_gaps:
                out.draws.extend(self._gap_draws(x))

    def _gap_draws(self, x: GapHit) -> list[Draw]:
        role = "bull" if x.d > 0 else "bear"
        arrow = "↑" if x.d > 0 else "↓"
        ts = x.t.isoformat()
        if x.kind == "gap":
            rule = "G-07" if x.extra["cnt"] == 4 else "G-01"
            return [Draw(f"gm:gap:{ts}:gap", "label", x.t, rule, p0=x.p,
                         text=f"gap {x.extra['cnt']} {arrow}", role=role)]  # fmt: skip
        if x.kind == "line":
            e = x.extra
            self.seg = [e["t1"].isoformat(), e["t2"].isoformat(), e["p2"]]
            return [Draw(f"gm:gap:{e['t1'].isoformat()}:line", "line", e["t1"], "G-03", t1=e["t2"],
                         p0=e["p1"], p1=e["p2"], role=role)]  # fmt: skip
        if x.kind == "touch":
            e = x.extra
            t1 = e["t1"].isoformat()
            draws = [Draw(f"gm:gap:{t1}:touch{e['n']}", "marker", x.t, "G-04", p0=x.p,
                          text=f"touch {e['n']}" + (" (break armed)" if e["arm"] else ""),
                          role=role)]  # fmt: skip
            if self.seg is not None and self.seg[0] == t1:  # extend the line to this touch
                draws.append(Draw(f"gm:gap:{t1}:seg{e['n']}", "line",
                                  datetime.fromisoformat(self.seg[1]), "G-03", t1=x.t,
                                  p0=self.seg[2], p1=x.p, role=role, dashed=True))  # fmt: skip
                self.seg = [t1, ts, x.p]
            return draws
        return [Draw(f"gm:gap:{ts}:{x.kind}", "label", x.t, "G-05", p0=x.p,
                     text=f"line {x.kind}", role="neutral")]  # fmt: skip

    # ---- snapshot ---------------------------------------------------------------------------
    def state(self) -> dict[str, Any]:
        ly = None if self.last_yellow is None else self.last_yellow.isoformat()
        return {
            "zt": self.zt.state(), "atr": self.atr.state(), "zd": self.zd.state(),
            "zv": self.zv.state(), "ph": self.ph.state(), "pl": self.pl.state(),
            "gmw": self.gmw.state(), "flags": self.flags.state(), "trap": self.trap.state(),
            "gaps": self.gaps.state(), "n": self.n, "day": self.day,
            "f": pk.enc([self.day_open, *self.pd_hl, *self.dhl, *self.prev_hl, self.leg_hi,
                         self.leg_lo]),
            "h4_key": self.h4_key,
            "h4": None if self.h4 is None else {k: list(v) for k, v in self.h4.items()},
            "ranges": list(self.ranges), "dirs": list(self.dirs),
            "ohlc": [list(x) for x in self.ohlc], "win": [pk.enc(list(x)) for x in self.win],
            "swing_hl": [list(x) for x in self.swing_hl], "last_swing": self.last_swing,
            "prev_swing": self.prev_swing, "leg_up": self.leg_up, "last_sweep": self.last_sweep,
            "recent": [list(x) for x in self.recent],
            "last_yellow": ly, "comp": self.comp, "first_phase": self.first_phase,
            "dtype": self.dtype,
            "state_key": None if self.state_key is None else list(self.state_key),
            "seg": self.seg,
            "last": {k: pk.enc([v])[0] if isinstance(v, float) else v
                     for k, v in self.last.items()},
        }  # fmt: skip

    def load(self, st: dict[str, Any]) -> None:
        self.zt.load(st["zt"])
        self.atr.load(st["atr"])
        self.zd.load(st["zd"])
        self.zv.load(st["zv"])
        self.ph.load(st["ph"])
        self.pl.load(st["pl"])
        self.gmw.load(st["gmw"])
        self.flags.load(st["flags"])
        self.trap.load(st["trap"])
        self.gaps.load(st["gaps"])
        self.n, self.day = st["n"], st["day"]
        f = pk.dec(st["f"])
        self.day_open, self.pd_hl, self.dhl, self.prev_hl = f[0], f[1:3], f[3:5], f[5:7]
        self.leg_hi, self.leg_lo = f[7], f[8]
        self.h4_key = st["h4_key"]
        self.h4 = None if st["h4"] is None else {k: (v[0], v[1]) for k, v in st["h4"].items()}
        self.ranges = deque(st["ranges"], maxlen=20)
        self.dirs = deque(st["dirs"], maxlen=self.p.master_run)
        self.ohlc = deque(((x[0], x[1], x[2], x[3]) for x in st["ohlc"]), maxlen=5)
        win = [pk.dec(x) for x in st["win"]]
        self.win = deque(((x[0], x[1], x[2]) for x in win), maxlen=self.p.dist_bars)
        self.swing_hl = [list(x) for x in st["swing_hl"]]
        self.last_swing, self.prev_swing = st["last_swing"], st["prev_swing"]
        self.leg_up, self.last_sweep = st["leg_up"], st["last_sweep"]
        self.recent = deque(((x[0], x[1]) for x in st["recent"]), maxlen=self.p.swing_len + 1)
        ly = st["last_yellow"]
        self.last_yellow = None if ly is None else datetime.fromisoformat(ly)
        self.comp, self.first_phase, self.dtype = st["comp"], st["first_phase"], st["dtype"]
        self.state_key = None if st["state_key"] is None else tuple(st["state_key"])
        self.seg = st["seg"]
        self.last = {k: pk.dec([v])[0] if k in FLOAT_FACTS else v for k, v in st["last"].items()}

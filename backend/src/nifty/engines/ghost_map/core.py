"""Ghost Map core, step 1a ("the map"): one pure step per closed chart bar, `BarIn -> Out`.

Per bar: session roll and zones (D and W via `gti.zones.ZoneTrack`, 4H from the daily ATR at each 4h
bucket), ATR, colour (A3 `base_color` from futures flow, else the OHLC proxy, tagged), read (A2),
candle shape (C-01, C-03..C-05), unstructured (C-06), probability class (C-07), swings and
structure (A5), compression and its type (S-03, S-05, decided on the session's first bar),
accumulation (S-04), golden line (B-01, B-02), phase (P-03), day type (P-04), patterns (T-01..T-03,
T-05, T-06, T-08, T-09), gaps (G-01..G-05, G-07).

Step 1b ("the trades"): the order book fills last bar's orders on this bar's 1m bars and walks the
open position (`risk.Book`); at the close the setups (`setups.Setups`) propose candidates, each is
scored (A7) and checked against the no-trade reasons, and the first clean one (or OCO pair) is
placed for the next bar. Exits decided at the close (X-03 close stop, R-09) fill at the next open.

Phase 2 (every switch off by default): the gti.flow I-07..I-11 detectors on tick bars, the
session / half-session volume profile, chart and 15m Bollinger bands and RSI (`indic`), the I-01
strict colour, extra score items and vetoes, and the yesterday value-area overlay.
"""

import math
from collections import deque
from collections.abc import Mapping
from copy import deepcopy
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta
from itertools import pairwise
from statistics import median
from typing import Any

import nifty.engines.gti.zones as gz
import nifty.engines.pinekit as pk
from nifty.engines.flow.engine import bubble_tier
from nifty.engines.ghost_map.gaps import GapHit, Gaps
from nifty.engines.ghost_map.indic import Bands, Bb15, Profile
from nifty.engines.ghost_map.moon import CalBias
from nifty.engines.ghost_map.oi import IvRank, OiWin, PoleFlag
from nifty.engines.ghost_map.params import GhostParams
from nifty.engines.ghost_map.risk import (
    BLACK,
    BLUE,
    Book,
    Facts,
    Sub,
    col_strict,
    reasons,
    score,
)
from nifty.engines.ghost_map.setups import Cand, Ctx, Setups, next_down, next_up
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
from nifty.engines.ghost_map.x10 import HeavyRes
from nifty.engines.gti.candles import ShapeParams, geom, gti_shape, proxy_color, structure_read
from nifty.engines.gti.codes import BELAN, DOJIS, HAMMER, MASTER_DOJI, OPERATOR, STAR, STRONG_DOJI
from nifty.engines.gti.flow import (
    BubbleCheck,
    Cluster,
    EndOfLeg,
    Fb,
    Fuel,
    Hit,
    Retest,
    Trap,
    TwoBlack,
    YellowLock,
)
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
from nifty.marketdata.stock_flow import BasketRead

NaN = pk.NaN
PLOTS = ("gm_color", "phase", "score", "bias", "golden")
FLOAT_FACTS = ("golden", "magnet", "acc_gap", "atr_d")
OWN_PATTERN = {"T-01", "T-02", "T-03", "T-05", "X-05", "X-06", "X-08", "G-06"}  # A7 c_pattern
IST_CLOSE = 930  # session end, IST minutes (the clock's fallback when BarIn has no midnight)
HALF = 742.5  # S-09 half-session split, IST minutes (09:15-12:22:30 | 12:22:30-15:30)
P30: dict[str, Any] = {"oi_dir": 0, "iv": [0.0, 0], "iv_day": None, "iv_tight": None,
                       "iv_done": False, "cal": [0, None], "t10": None, "t11": None,
                       "veto": 0, "x10": False, "hw": None, "stock_dir": 0}  # fmt: skip
G0: dict[str, Any] = {"mix": [], "mixed": None, "stall": None, "c06": 0, "sweep": 0, "pat": [],
                      "trap": [0, 0, 0], "be": None, "se": None, "clmix": 0, "fuel": [0, 0],
                      "mx": [False, False]}  # fmt: skip


def x10_lean(hw: list[str] | None, at_day_sell: bool, col: int, h: float, day_high: float) -> bool:
    """X-10: a heavyweight at its weekly resistance, Nifty at its daily resistance and a blue candle
    (institutional buying) making the session high: buyers trapped at the top."""
    return bool(hw) and at_day_sell and col == BLUE and h >= day_high


def day_sell_only(dz: gz.Zones | None, lo: float, h: float) -> bool:
    """The bar overlaps a daily sell zone and no daily buy zone (both: neither, as at_sell)."""
    if dz is None:
        return False
    sell = any(lo <= dz[k][1] and h >= dz[k][0] for k in gz.SELLZ)
    return sell and not any(lo <= dz[k][1] and h >= dz[k][0] for k in gz.BUYZ)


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
    subs: tuple[Sub, ...] = ()  # the 1m bars inside (none: the bar is its own)
    midnight: datetime | None = None  # 00:00 IST of the session day, in UTC
    tf_min: int = 3  # chart timeframe, minutes
    oi: float | None = None  # futures OI at the bar's last minute with one (Phase 3)
    atm_iv: float | None = None  # ATM IV, vol points (Phase 3)
    # heavyweight stocks' OHLC inside the bar (Phase 3 step 2, X-10); empty = no stock data
    stocks: Mapping[str, tuple[float, float, float, float]] = field(default_factory=dict)
    stock_flow: BasketRead | None = None  # heavyweight trades and books; None = no stock ticks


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
    trades: list[dict[str, Any]] = field(default_factory=list)


def bucket15(day: str, t: datetime, tf_min: int, midnight: datetime) -> str | None:
    """S-08 15m bucket of a chart bar: buckets start at 09:15 IST and carry the session, so none
    spans two sessions. None (n/a) when the chart timeframe is above 15 minutes."""
    if tf_min > 15:
        return None
    return f"{day}:{math.floor(((t - midnight).total_seconds() / 60 - 555) / 15)}"


def half_of(t: datetime, t_end: datetime, midnight: datetime) -> int:
    """S-09 half-session of a chart bar: the half holding its midpoint (0 morning, 1 afternoon)."""
    return int(t + (t_end - t) / 2 >= midnight + timedelta(minutes=HALF))


def cal_order(ds_scores: list[tuple[int, int]], bias: int) -> list[int]:
    """P-07: candidates (direction, score) in their order, except that within a run of adjacent
    equal scores the calendar bias's side goes first; nothing moves past a different score."""
    if bias == 0:
        return list(range(len(ds_scores)))
    runs, r = [], 0
    for i, (_, sc) in enumerate(ds_scores):
        r += i > 0 and sc != ds_scores[i - 1][1]
        runs.append(r)
    return sorted(range(len(ds_scores)),
                  key=lambda i: (runs[i], ds_scores[i][0] != bias, i))  # fmt: skip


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
        # step 1b
        self.book = Book(p.delta, p.cost_fixed_pts, p.cost_per_min_pts,
                         p.tp1_opt if p.tp1_on else None, p.big_win_opt, p.big_win_r,
                         min(p.sl_max_idx, p.sl_max_opt / p.delta))  # fmt: skip
        self.setups = Setups(p)
        self.ylock, self.ttrap = YellowLock(p.yellow_min), Trap(p.i03_bars, p.eps_atr)
        self.fuel, self.tb = Fuel(p.fuel_n), TwoBlack(p.two_black_bars, p.eps_atr)
        self.last_c = self.pd_c = NaN  # the previous bar's close; the previous session's close
        self.g: dict[str, Any] = deepcopy(G0)
        # Phase 2
        self.p2_flow = any((p.use_x04, p.use_i09, p.use_i10, p.be_veto, p.use_i11, p.mixed_full,
                            p.bubble_score))  # fmt: skip
        self.retest = Retest(p.retest_atr, p.touch_atr, p.lvt_zv, p.st_zd)
        self.end = EndOfLeg(p.swing_len, p.end_bars, p.end_div, p.end_wick, p.k)
        self.bub, self.cl = BubbleCheck(p.bias_min), Cluster(p.cluster_bars, p.cluster_atr)
        self.prof = Profile(p.vp_bin_pts, p.vp_hist, p.vp_min, p.vp_pct, p.vp_cover)
        self.bands = Bands(p.bb_len, p.bb_mult)
        self.bb15 = Bb15(p.bb_len, p.bb_mult, p.bb15_hist, p.bb15_min, p.bb15_pct,
                         p.bb_slope_bars, p.bb_flat_atr, p.bb_touch_bars)  # fmt: skip
        self.rsi = pk.Rsi(p.rsi_len)
        self.rsi_prev = NaN
        self.vp_prev: dict[str, float] | None = None  # yesterday's {poc, val, vah}
        self.vp_tight = False  # yesterday's value area in its lowest vp_pct % (S-06)
        # Phase 3 step 1
        self.p3_oi = p.oi_score or p.use_t10 or p.use_t11
        self.oiw = OiWin(p.oi_bars)
        self.pf = PoleFlag(p.pole_min, p.pole_atr, p.flag_max, p.flag_retrace)
        self.ivr, self.cal = IvRank(p.iv_hist, p.iv_min, p.iv_pct), CalBias()
        self.low20: deque[float] = deque(maxlen=20)  # the last 20 session lows (K-01)
        self.p3: dict[str, Any] = deepcopy(P30)
        # Phase 3 step 2: X-10, each heavyweight's own weekly zones (Nifty's zone settings)
        self.hw = HeavyRes(p.d_atr_len, p.d_slope, p.w_atr_len, p.w_slope, p.atr_method,
                           p.vp_bin_pts)  # fmt: skip

    # ---- helpers ----------------------------------------------------------------------------
    def sets(self) -> dict[str, gz.Zones]:
        s = {"D": self.zt.day_zones, "W": self.zt.week_zones, "4H": self.h4}
        return {k: v for k, v in s.items() if v is not None}

    def _roll(self, b: BarIn) -> None:
        if self.day is not None:
            self.pd_hl = list(self.dhl)
            self.pd_c = self.last_c
            self.low20.append(self.dhl[1])
            if self.p.cal_on:
                self.cal.end(date.fromisoformat(self.day), self.dhl[0], self.last_c)
        cal = self.p3["cal"]
        self.p3 = deepcopy(P30)
        self.p3["cal"] = cal
        self.day, self.day_open, self.dhl = b.day, b.o, [b.h, b.lo]
        for d in (self.gmw, self.flags, self.trap, self.ylock, self.ttrap, self.fuel, self.tb,
                  self.retest, self.end, self.bub, self.cl):  # fmt: skip
            d.reset()
        self.g.update(deepcopy(G0))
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
        midnight = b.midnight or b.sess_end - timedelta(minutes=IST_CLOSE)
        closed = self._book(b, new_day, midnight, out)
        self.zt.step(b.day, b.o, b.h, b.lo, b.c, b.vol)
        atr_d = self.zt.atr_d
        seg = self._profile(b, new_day, midnight, atr_d, out)
        if new_day and self.p2_flow:
            dz0 = self.zt.day_zones
            self.retest.set_fixed(
                [] if dz0 is None else sorted({e for z in dz0.values() for e in z})
            )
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
        if p.h_min > 0:
            col = col_strict(col, in_zone=at_buy if col == BLUE else at_sell, bf=g.bf, lw=g.lw,
                             uw=g.uw, r=g.r, zv=zv, h_min=p.h_min, h_bf=p.h_bf, h_wick=p.h_wick,
                             h_zv=p.h_zv)  # fmt: skip
        if p.use_x10:
            self._x10(b, col, new_day)
        bb = self.bands.update(c)
        rsi = self.rsi.update(c)
        key15 = bucket15(b.day, b.t, b.tf_min, midnight)
        bb15 = None if key15 is None else self.bb15.update(key15, h, lo, c, atr)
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
        # Phase 2: S-06 tight profile and S-08 squeeze count as compression, S-08 flat as acc.
        comp2 = comp or (p.vp_comp and self.vp_tight) or (p.bb_phase and bb15 == "squeeze")
        s07 = self._s07(b, midnight, comp or (p.vp_comp and self.vp_tight))  # always: it samples
        comp2 = comp2 or s07
        if p.cal_on and new_day:
            low20 = min(self.low20) if self.low20 else NaN
            self.p3["cal"] = list(self.cal.begin(date.fromisoformat(b.day), c, low20))
        if self.p3_oi:
            self.p3["oi_dir"] = self.oiw.update(b.day, b.oi, c)
        self.p3["stock_dir"] = 0 if b.stock_flow is None else b.stock_flow.side
        acc2 = acc or (p.bb_phase and bb15 == "flat")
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
        ph = phase(compression=comp2, manipulation=manip, accumulation=acc2, inside_bf=inside_bf,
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
        marks, found, stall = self._patterns(b, atr, eps, out)
        ghits = self._gaps(b, atr, leg_prev, out)
        x = Ctx(
            n=self.n, t=b.t, first=new_day, o=o, h=h, lo=lo, c=c, atr=atr, eps=eps, col=col,
            read=read, shape=shape, pin=pin, at_buy=at_buy, at_sell=at_sell, side=side,
            comp=self.comp, zones=[z[k] for z in sets.values() for k in z],
            buy_zones=[] if dz is None else [dz[k] for k in gz.BUYZ], cpr=self._cpr(),
            marks=[m for m in marks if m.rule != "T-08"], found=found, gaps=ghits,
            leg_hi_prev=leg_prev[0], prev_c=self.last_c,
            sl_price=self.swing_hl[1][-1] if self.swing_hl[1] else NaN,
            sh_price=self.swing_hl[0][-1] if self.swing_hl[0] else NaN,
            supports=[v for v in (self.pd_hl[1], *(self._cpr() or ()), *self.swing_hl[1][-1:])
                      if v == v],
            resists=[v for v in (self.pd_hl[0], *(self._cpr() or ()), *self.swing_hl[0][-1:])
                     if v == v],
            dem=[z[k] for z in sets.values() for k in gz.BUYZ],
            sup=[z[k] for z in sets.values() for k in gz.SELLZ],
            win_end=self._win_end(b.t, b.t_end, midnight), stopped=self._stopped(b, closed),
            tick=self._tick(b, col, zd, zv, read, atr, at_buy, at_sell),
            flow2=self._flow2(b, col, zd, zv, atr, at_sell), vp_prev=self.vp_prev,
            seg=seg, bb=bb, rsi=rsi, rsi_prev=self.rsi_prev,
        )  # fmt: skip
        sc = self._trades(b, x, midnight, ph, st, cls, gl, mag, unstructured, stall, comp, proxy,
                          out, comp2=comp2)  # fmt: skip
        # outputs
        out.plots.update({
            "gm_color": float(col) if p.show_colors and col else NaN,
            "phase": float(PHASE_CODE[ph]),
            "bias": float(side) if gl == gl else NaN,
            "golden": gl,
            "score": sc,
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
            "bb15": bb15 if key15 is not None else "n/a (chart above 15m)",
            "vp": None if self.vp_prev is None else {**self.vp_prev, "tight": self.vp_tight},
            "bub": [self.bub.net, self.bub.bias],
            "oi": [b.oi, self.p3["oi_dir"]], "moon": list(self.p3["cal"]),
            "iv": [self.p3["iv_day"], self.p3["iv_tight"], len(self.ivr.hist)],
            "x10": [self.p3["hw"], self.p3["x10"]],
            "stocks": None if b.stock_flow is None else b.stock_flow.text,
        })  # fmt: skip
        self.rsi_prev = rsi
        # remember for the next bar
        self.ranges.append(g.r)
        self.dirs.append(updown)
        self.ohlc.append((o, h, lo, c))
        self.prev_hl = [h, lo]
        self.last_c = c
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

    def _patterns(
        self, b: BarIn, atr: float, eps: float, out: Out
    ) -> tuple[list[Mark], list[MWFound], str | None]:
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
        return marks, found, kind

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

    def _gaps(self, b: BarIn, atr: float, leg: tuple[float, float], out: Out) -> list[GapHit]:
        hits = self.gaps.step(self.n, b.t, b.o, b.h, b.lo, b.c, self.prev_hl[0], self.prev_hl[1],
                              leg[0], leg[1], atr)  # fmt: skip
        for x in hits:
            self.last["gap"] = [x.kind, x.d, x.extra.get("cnt", x.extra.get("n"))]
            if self.p.show_gaps:
                out.draws.extend(self._gap_draws(x))
        return hits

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

    # ---- step 1b: trades ----------------------------------------------------------------------
    def _book(self, b: BarIn, new_day: bool, midnight: datetime, out: Out) -> list[dict[str, Any]]:
        """Fill the orders placed at the last close on this bar's 1m bars and walk the open
        position. A new session drops yesterday's orders, closes a position left open (missing
        data: no 15:15 bar) at the first open, and resets the day's count, side and lock."""
        bk = self.book
        early: list[dict[str, Any]] = []
        if new_day:
            bk.pending, bk.why_next = [], None
            if bk.pos is not None:
                early.append(bk.close_now("EOD"))
            bk.new_day()
            self.setups.new_day()
        subs = list(b.subs) or [Sub(b.t_end, b.o, b.h, b.lo, b.c, start=b.t)]
        closed = [*early, *bk.step(subs, midnight + timedelta(minutes=self.p.eod_exit))]
        for t in closed:
            out.trades.append(t)
            if self.p.show_trades:
                out.draws.extend(self._trade_draws(t))
        return closed

    def _trade_draws(self, t: dict[str, Any]) -> list[Draw]:
        role = "bull" if t["net"] > 0 else "bear"
        return [
            Draw(f"gm:tr:{t['sig']}", "line", t["entry_t"], t["setup"], t1=t["exit_t"],
                 p0=t["entry"], p1=t["exit"], role=role,
                 meta={"reason": t["reason"], "net_pts": round(t["net"], 2)}),
            Draw(f"gm:tr:{t['sig']}:exit", "label", t["exit_t"], t["setup"], p0=t["exit"],
                 text=f"{t['setup']} {t['reason']} {t['net']:+.1f}", role=role),
        ]  # fmt: skip

    def _cpr(self) -> tuple[float, float] | None:
        """X-09 CPR of the previous session: P = (H + L + C) / 3, BC = (H + L) / 2,
        TC = 2P - BC."""
        (ph, pl), pc = self.pd_hl, self.pd_c
        if ph != ph or pl != pl or pc != pc:
            return None
        piv, bc = (ph + pl + pc) / 3, (ph + pl) / 2
        tc = 2 * piv - bc
        return min(bc, tc), max(bc, tc)

    def _windows(self, midnight: datetime) -> list[tuple[datetime, datetime]]:
        p, m = self.p, midnight
        w = [(m + timedelta(minutes=p.win_from), m + timedelta(minutes=p.win_to))]
        if p.pm_window:
            w.append((m + timedelta(minutes=780), m + timedelta(minutes=900)))
        return w

    def _win_end(self, t: datetime, t_end: datetime, midnight: datetime) -> datetime | None:
        """B-04: the end of the entry window the bar starts in, else None (also when the bar
        closes at the window's end: its order could never fill)."""
        return next((b for a, b in self._windows(midnight) if a <= t and t_end < b), None)

    def _stopped(self, b: BarIn, closed: list[dict[str, Any]]) -> dict[str, Any] | None:
        sl = [t for t in closed if t["reason"] == "SL"]
        return {"d": sl[-1]["d"], "h": b.h, "l": b.lo} if sl else None

    def _tick(self, b: BarIn, col: int, zd: float, zv: float, read: int, atr: float,
              at_buy: bool, at_sell: bool) -> list[Hit]:  # fmt: skip
        """gti.flow detectors for the tick rules, run only when their switch is on."""
        p, g = self.p, self.g
        fb = Fb(b.t, b.o, b.h, b.lo, b.c, col, zd, zv)
        side = "buy" if at_buy else "sell" if at_sell else None
        hits: list[Hit] = []
        if p.use_x07 or p.yellow_lock:
            hits += self.ylock.step(fb)
        trap = 0
        if p.use_i03:
            th = self.ttrap.step(fb, side, atr)
            hits += th
            trap = th[-1].side if th else 0
        g["trap"] = [*g["trap"][-2:], trap]
        if p.use_x08 or p.fuel_inst:
            fh = self.fuel.step(fb, side)
            hits += fh
            if side is None or b.flow is None:  # I-05 as c_inst: tick bars only
                g["fuel"] = [0, 0]
            for x in fh if b.flow is not None else ():
                if x.kind == "fuel_n":
                    g["fuel"][0 if x.side > 0 else 1] = x.extra["n"]
        g["sweep"] = max(0, g["sweep"] - 1)
        if p.two_black:
            for x in self.tb.step(fb, read, atr):
                if x.extra.get("branch") == "sweep":
                    g["sweep"] = p.two_black_bars
        return hits

    def _profile(self, b: BarIn, new_day: bool, midnight: datetime, atr_d: float,
                 out: Out) -> dict[str, Any] | None:  # fmt: skip
        """Feed the volume profile; returns a half-session finished on this bar (S-09). Volume:
        the futures volume, else the tick buy + sell; none: no profile (n/a)."""
        half = half_of(b.t, b.t_end, midnight)
        vol = b.vol if b.vol is not None else None if b.flow is None else b.flow[0] + b.flow[1]
        po = self.prof.add(b.day, half, b.h, b.lo, b.c, vol, atr_d)
        if new_day:
            s = po.sess
            self.vp_prev = None if s is None else {k: s[k] for k in ("poc", "val", "vah")}
            self.vp_tight = bool(s is not None and s["tight"])
            vp = self.vp_prev
            if self.p.show_profile and vp is not None:
                out.draws.append(Draw(
                    f"gm:vp:{b.day}", "zone", b.t, "S-06", t1=b.sess_end, p0=vp["vah"],
                    p1=vp["val"], text=f"value area (yesterday), POC {vp['poc']:,.0f}",
                    meta={"status": "projected", "top": vp["vah"], "bot": vp["val"],
                          "poc": vp["poc"], "tight": self.vp_tight},
                ))  # fmt: skip
        return po.seg

    def _flow2(self, b: BarIn, col: int, zd: float, zv: float, atr: float,
               at_sell: bool) -> list[Hit]:  # fmt: skip
        """Phase 2 tick detectors (I-07..I-11), only when a Phase 2 flow switch is on and the bar
        has ticks; the I-10 vetoes, the I-11 countdown and the B-07 extras they feed."""
        p, g, c = self.p, self.g, b.c
        if g["be"] is not None and col == BLUE and c > g["be"]:
            g["be"] = None
        if g["se"] is not None and col == BLACK and c < g["se"]:
            g["se"] = None
        g["clmix"] = max(0, g["clmix"] - 1)
        g["mx"] = [False, False]
        if not self.p2_flow or b.flow is None:
            return []
        fb = Fb(b.t, b.o, b.h, b.lo, c, col, zd, zv)
        hits = self.retest.step(fb, atr, at_sell)
        for e in self.end.step(fb):
            if e.kind.startswith("swing"):
                self.retest.add_level(e.p)
            else:
                hits.append(e)
        delta = b.flow[0] - b.flow[1]
        tier = bubble_tier(zv, p.bubble_z) if delta != 0 else 0
        buying = delta > 0
        bubs = self.bub.step(fb, tier, buying)
        valid = [x for x in bubs if x.extra["valid"]]  # I-07: valid bubbles only
        late = [x.side for x in valid if x.t0 != b.t]  # decided now for the previous bar
        now = [x.side for x in valid if x.t0 == b.t]
        ks = [(x.kind, x.side) for x in hits]
        trap = g["trap"][-1]
        bull = (col == BLUE) + (1 in late + now) + ks.count(("lvt", 1)) + (trap == 1)
        bear = (col == BLACK) + (-1 in late + now) + ks.count(("be", -1)) + (trap == -1)
        hits += self.cl.step(fb, bull, bear, atr)
        if col in (BLUE, BLACK):
            self.retest.add_level(b.h)
            self.retest.add_level(b.lo)
        for x in hits:
            if x.kind == "be":
                g["be"] = x.p
            elif x.kind == "se":
                g["se"] = x.p
            elif x.kind == "cluster" and x.side == 0:
                g["clmix"] = p.cluster_bars
        if p.mixed_full:
            # P-02: the candle outranks indicators, so an indicator disagreeing is not mixed
            g["mx"] = [1 in now or ("lvt", 1) in ks, -1 in now or ("be", -1) in ks]
            if g["mix"]:  # a late bubble marks its own (the previous) bar in the B-07 window
                g["mix"][-1][2] = g["mix"][-1][2] or 1 in late
                g["mix"][-1][3] = g["mix"][-1][3] or -1 in late
        return hits

    def _extras(self, d: int, x: Ctx, items: list[str]) -> list[str]:
        """Phase 2 score items: c_bb (the low at the lower band for a long, the high at the upper
        for a short), the I-08 session bubble bias, I-05 fuel as institutional."""
        p, out = self.p, []
        if p.bb_score and x.bb is not None and (x.lo <= x.bb[0] if d > 0 else x.h >= x.bb[2]):
            out.append("bb")
        if p.bubble_score and self.bub.bias == d:
            out.append("bubbles")
        if p.fuel_inst and "inst" not in items and self.g["fuel"][0 if d > 0 else 1] >= p.fuel_n:
            out.append("inst")
        if p.oi_score and self.p3["oi_dir"] == d:
            out.append("oi")
        if p.use_x10 and d < 0 and self.p3["x10"]:
            out.append("x10")
        if p.stock_score and self.p3["stock_dir"] == d:
            out.append("stocks")
        return out

    def _x10(self, b: BarIn, col: int, new_day: bool) -> None:
        """X-10 lean, on for the rest of the session once armed (`_roll` clears it)."""
        p3 = self.p3
        p3["hw"] = self.hw.step(b.day, b.stocks, new_day)
        at_day_sell = day_sell_only(self.zt.day_zones, b.lo, b.h)
        if x10_lean(p3["hw"], at_day_sell, col, b.h, self.zt.d[1]):
            p3["x10"] = True

    def _s07(self, b: BarIn, midnight: datetime, comp: bool) -> bool:
        """S-07: the opening ATM IV (mean 09:15-09:30) ranked once, at the first bar from 09:30;
        a breakout day = that IV low and compression. No IV, or a chart above 15m (a bar straddles
        09:30): n/a, nothing ranked."""
        p3 = self.p3
        if not self.p.use_s07 or b.tf_min > 15:
            return False
        if b.t_end <= midnight + timedelta(minutes=570):
            if b.atm_iv is not None:
                p3["iv"] = [p3["iv"][0] + b.atm_iv, p3["iv"][1] + 1]
            return False
        if not p3["iv_done"]:
            p3["iv_done"] = True
            p3["iv_day"] = p3["iv"][0] / p3["iv"][1] if p3["iv"][1] else None
            p3["iv_tight"] = self.ivr.add(p3["iv_day"])
        return bool(p3["iv_tight"]) and comp

    def _p3_cands(self, b: BarIn, x: Ctx, st: int) -> list[Cand]:
        """T-10 / T-11 from pole-and-flag breaks with the futures OI change (none without OI)."""
        p, p3 = self.p, self.p3
        out: list[Cand] = []
        p3["veto"] = 0
        if not (p.use_t10 or p.use_t11):
            return out
        fb = self.pf.step(b.day, b.t.isoformat(), b.o, b.h, b.lo, b.c, x.atr, b.oi)
        if fb is not None and fb.doi == fb.doi:
            if p.use_t10 and fb.doi > 0 and st == fb.d:
                p3["veto"] = fb.d
                p3["t10"] = [fb.d, fb.brk + fb.d * p.t10_r * fb.risk_f, False]
            if p.use_t11 and fb.d > 0 and fb.doi < 0:
                p3["t11"] = [fb.flag_hi, fb.flag_lo, b.h, 0]
                return out
        t10 = p3["t10"]
        if t10 is not None and p3["veto"] == 0:
            d = t10[0]
            t10[2] = t10[2] or (b.h >= t10[1] if d > 0 else b.lo <= t10[1])
            rev = x.read == -d or any(h.kind in ("be", "se") and h.side == -d for h in x.flow2)
            if t10[2] and rev:
                if d > 0:
                    out.append(Cand("T-10", -1, "FADE", "stop", b.lo, b.h + p.sl_buf,
                                    next_down(b.lo, x.zones, x.eps)))  # fmt: skip
                else:
                    out.append(Cand("T-10", 1, "FADE", "stop", b.h, b.lo - p.sl_buf,
                                    next_up(b.h, x.zones, x.eps)))  # fmt: skip
                p3["t10"] = None
        t11 = p3["t11"]
        if t11 is not None:
            t11[2], t11[3] = max(t11[2], b.h), t11[3] + 1  # stop above the highest high since
            if t11[1] <= b.c <= t11[0]:
                t1 = next_down(b.lo, x.zones, x.eps)
                t2 = next_down(t1, x.zones, x.eps) if t1 == t1 else NaN
                out.append(Cand("T-11", -1, "FADE", "stop", b.lo, t11[2] + p.sl_buf,
                                t2 if t2 == t2 else t1))  # fmt: skip
                p3["t11"] = None
            elif t11[3] > p.flag_max:
                p3["t11"] = None
        return out

    def _gate_state(self, b: BarIn, col: int, unstructured: bool, stall: str | None) -> None:
        """B-07 mixed box, T-08 stall box, C-06 cool-off, from this bar."""
        p, g, c = self.p, self.g, b.c
        bull = col == 1 or g["trap"][-1] == 1 or g["mx"][0]
        bear = col == 2 or g["trap"][-1] == -1 or g["mx"][1]
        g["mix"] = [*g["mix"][-2:], [b.h, b.lo, bull, bear, col]]
        if g["mixed"] is not None and not g["mixed"][0] <= c <= g["mixed"][1]:
            g["mixed"] = None
        if p.mixed_on and any(x[2] for x in g["mix"]) and any(x[3] for x in g["mix"]):
            g["mixed"] = [min(x[1] for x in g["mix"]), max(x[0] for x in g["mix"])]
        if g["stall"] is not None and not g["stall"][0] <= c <= g["stall"][1]:
            g["stall"] = None
        if stall is not None:
            g["stall"] = [min(b.lo, self.prev_hl[1]), max(b.h, self.prev_hl[0])]
        g["c06"] = p.unstructured_bars if unstructured else max(0, g["c06"] - 1)

    def _trades(
        self, b: BarIn, x: Ctx, midnight: datetime, ph: str, st: int, cls: str, gl: float,
        mag: float, unstructured: bool, stall: str | None, comp: bool, proxy: bool, out: Out,
        comp2: bool = False,
    ) -> float:  # fmt: skip
        """Exits decided at this close, then candidates: score, reasons, place. Returns the
        score of the bar's first candidate (NaN when none)."""
        p, g, bk = self.p, self.g, self.book
        self._gate_state(b, x.col, unstructured, stall)
        for m in x.marks:
            g["pat"].append([self.n, m.d])
        for f in x.found:
            if not f.fake:
                g["pat"].append([self.n, -1 if f.top else 1])
        g["pat"] = [q for q in g["pat"] if self.n - q[0] < p.pattern_bars]
        dirs = list(self.dirs)
        master = 0
        if x.shape == MASTER_DOJI and dirs and len(set(dirs)) == 1 and dirs[0] != 0:
            master = dirs[0]
        pos = bk.pos
        if pos is not None:
            bk.after_close(b.c)
            gain = pos["d"] * (b.c - pos["entry"]) > 0
            if gain and p.exit_unstructured and unstructured:
                bk.exit_next("UNSTRUCTURED")
            elif gain and p.exit_stall and stall is not None:
                bk.exit_next("STALL")
            elif p.exit_master and master == pos["d"]:
                bk.exit_next("MASTER")
        cands = [*self.setups.step(x), *self._p3_cands(b, x, st)]
        if not cands:
            return NaN
        ln = self.gaps.line
        win_end = x.win_end
        facts = Facts(
            phase=ph, locked_yellow=p.yellow_lock and self.ylock.phase == "lock",
            mixed=g["mixed"] is not None, sweep=g["sweep"] > 0, structure=st,
            comp_area=comp and self.comp is not None and self.comp["type"] == "AREA",
            pattern=False, day_side=bk.side, in_window=win_end is not None,
            side=x.side, magnet=0.0 if mag != mag else mag, trades=bk.trades, locked=bk.locked,
            busy=bk.busy, comp=comp, c06=g["c06"] > 0, stall=g["stall"] is not None,
            c08_veto=0, touch3=ln["d"] if ln is not None and ln["touches"] == 3 else 0,
            master=master,
        )  # fmt: skip
        kw: dict[str, Any] = {
            "golden_mode": p.golden_mode, "magnet_on": p.magnet_on, "k_mag": p.k_mag,
            "one_side": p.one_side, "max_trades": p.max_trades,
            "require_pattern": p.require_pattern, "sl_max_idx": p.sl_max_idx,
            "sl_max_opt": p.sl_max_opt, "delta": p.delta,
        }  # fmt: skip
        first = NaN
        orders: list[dict[str, Any]] = []
        if p.cal_on and self.p3["cal"][0]:
            order = cal_order([(cd.d, self._score(cd, x, st, cls)[0]) for cd in cands],
                              self.p3["cal"][0])  # fmt: skip
            cands = [cands[i] for i in order]
        for cd in cands:
            ref = b.c if cd.entry == "next" else cd.trigger
            risk = cd.d * (ref - cd.stop)
            sc, items, pat = self._score(cd, x, st, cls)
            need = p.min_conf + cd.need_plus + (p.p05_on and cd.kind == "BREAK" and not comp2)
            c8 = self.setups.c08
            busy = bk.busy or bool(orders and (cd.oco is None or orders[0]["oco"] != cd.oco))
            fx = replace(facts, pattern=pat, busy=busy,
                        c08_veto=cd.d if c8 and c8[0] == cd.d and cd.d * (ref - c8[1]) > 0
                        else 0)  # fmt: skip
            why = reasons(cd.d, cd.kind, sc, need, max(risk, 0.0), fx, **kw)
            if p.be_veto and cd.d > 0 and g["be"] is not None:
                why.append("I-10 buying end")
            if p.be_veto and cd.d < 0 and g["se"] is not None:
                why.append("I-10 selling end")
            if p.use_i11 and g["clmix"] > 0:
                why.append("I-11 mixed cluster")
            if cd.kind == "BREAK" and self.p3["veto"] == cd.d:
                why.append("T-10 real flag, no chase")
            if cd.target != cd.target or cd.d * (cd.target - ref) <= 0 or risk <= 0:
                why.append("R-03 no target or stop")
            if first != first:
                first = float(sc)
            if why:
                out.events.append(("no_trade", {"setup": cd.setup, "side": cd.d, "score": sc,
                                                "reasons": why}))  # fmt: skip
                self.last["no_trade"] = f"{cd.setup}: {why[0]}" + (
                    f" (+{len(why) - 1})" if len(why) > 1 else ""
                )
                continue
            orders.append(self._order(b, cd, win_end, sc, proxy))
            self._signal(b, cd, ref, sc, items, need, proxy, out)
        if orders:
            bk.place(orders)
        return first

    def _score(self, cd: Cand, x: Ctx, st: int, cls: str) -> tuple[int, list[str], bool]:
        """A7 score of a candidate with the Phase 2 / 3 extras and C-07: (score, items, pattern)."""
        p, g = self.p, self.g
        pat = cd.setup in OWN_PATTERN or any(q[1] == cd.d for q in g["pat"])
        sc, items = score(cd.d, at_buy=x.at_buy, at_sell=x.at_sell, side=x.side,
                          read=x.read, structure=st, cols3=[m[4] for m in g["mix"]],
                          trapped=cd.d if cd.d in g["trap"] else 0, pattern=pat,
                          golden_in=p.golden_mode == "score")  # fmt: skip
        extra = self._extras(cd.d, x, items)
        sc, items = sc + len(extra), [*items, *extra]
        if p.c07_on and cls != "struct_sr":
            sc -= 1
            items = [*items, "C-07 -1"]
        return sc, items, pat

    def _order(self, b: BarIn, cd: Cand, win_end: datetime | None, sc: int,
               proxy: bool) -> dict[str, Any]:  # fmt: skip
        return {"setup": cd.setup, "d": cd.d, "entry": cd.entry, "trigger": cd.trigger,
                "stop": cd.stop, "target": cd.target,
                "ttl": 10_000 if cd.until_window else cd.ttl or self.p.stop_ttl,
                "until": win_end,
                "close_stop": cd.close_stop, "sig": b.t.isoformat(), "oco": cd.oco,
                "score": sc, "proxy": proxy}  # fmt: skip

    def _signal(self, b: BarIn, cd: Cand, ref: float, sc: int, items: list[str], need: int,
                proxy: bool, out: Out) -> None:  # fmt: skip
        side = "BUY" if cd.d > 0 else "SELL"
        trig = None if cd.trigger != cd.trigger else round(cd.trigger, 2)
        out.events.append(("signal", {
            "setup": cd.setup, "rule": cd.setup, "side": side, "entry": cd.entry,
            "trigger": trig, "stop": round(cd.stop, 2), "target": round(cd.target, 2),
            "score": sc, "need": need, "items": items, "proxy": proxy, "kind": cd.kind,
        }))  # fmt: skip
        how = {"stop": f"stop at {ref:,.2f}", "limit": f"limit at {ref:,.2f}",
               "next": "at the next open"}[cd.entry]  # fmt: skip
        self.last["signal"] = (f"{cd.setup} {side} {how}, stop {cd.stop:,.2f}, "
                               f"target {cd.target:,.2f} (score {sc})")  # fmt: skip
        if self.p.show_trades:
            out.draws.append(Draw(
                f"gm:sig:{b.t.isoformat()}:{cd.setup}:{side}", "marker", b.t, cd.setup, p0=ref,
                text=f"{cd.setup} {side}", role="bull" if cd.d > 0 else "bear",
                meta={"stop": cd.stop, "target": cd.target, "score": sc, "kind": cd.kind},
            ))  # fmt: skip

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
            "book": self.book.state(), "setups": self.setups.state(),
            "tick": [self.ylock.state(), self.ttrap.state(), self.fuel.state(), self.tb.state()],
            "f2": pk.enc([self.last_c, self.pd_c]), "g": deepcopy(self.g),
            "p2": {"retest": self.retest.state(), "end": self.end.state(),
                   "bub": self.bub.state(), "cl": self.cl.state(), "prof": self.prof.state(),
                   "bands": self.bands.state(), "bb15": self.bb15.state(),
                   "rsi": self.rsi.state(), "rsi_prev": pk.enc([self.rsi_prev]),
                   "vp_prev": self.vp_prev, "vp_tight": self.vp_tight},
            "p3": {"oiw": self.oiw.state(), "pf": self.pf.state(), "ivr": self.ivr.state(),
                   "cal": self.cal.state(), "low20": list(self.low20), "s": deepcopy(self.p3),
                   "hw": self.hw.state()},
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
        self.book.load(st["book"])
        self.setups.load(st["setups"])
        self.ylock.load(st["tick"][0])
        self.ttrap.load(st["tick"][1])
        self.fuel.load(st["tick"][2])
        self.tb.load(st["tick"][3])
        self.last_c, self.pd_c = pk.dec(st["f2"])
        self.g = deepcopy(st["g"])
        p2 = st["p2"]
        for k in ("retest", "end", "bub", "cl", "prof", "bands", "bb15", "rsi"):
            getattr(self, k).load(p2[k])
        self.rsi_prev = pk.dec(p2["rsi_prev"])[0]
        self.vp_prev, self.vp_tight = deepcopy(p2["vp_prev"]), p2["vp_tight"]
        p3 = st["p3"]
        for k in ("oiw", "pf", "ivr", "cal"):
            getattr(self, k).load(p3[k])
        self.low20 = deque(p3["low20"], maxlen=20)
        self.p3 = deepcopy(p3["s"])
        self.hw.load(p3["hw"])
        self.last = {k: pk.dec([v])[0] if k in FLOAT_FACTS else v for k, v in st["last"].items()}

"""Scalp Map: the pure logic of engine research.scalp_map (no platform imports, plain floats).

One closed chart bar in, everything the chart shows out. Per bar, in this order:
1. trade: a signal from the previous bar fills at this bar's open; stop first, then the favourable
   extreme; once the move reaches the floor the stop locks there and trails (floor-lock-trail);
2. levels: PDH / PDL / PDC, opening range high / low and swing clusters (support / resistance),
   each watched for a sweep (wick through, close back) and a break (close through);
3. zones: order blocks and fair value gaps, ended when price closes / trades through them;
4. swings -> structure (BOS / CHoCH), trendlines through rising lows / falling highs and their
   channel parallels;
5. compression box: a tight range; it becomes accumulation (blue) / distribution (magenta)
   while net futures buying / selling inside it is at least 10 % of its volume;
6. candle colour from NIFTY futures buy / sell volume (codes of pine.flow_candles);
7. the reaction setup: a reversal candle at a marked zone, with every reason it is not a trade.

Nothing here has a tested edge: thresholds are PROVISIONAL and the setup is a hypothesis.
State is a JSON-safe dict (no NaN, no tuples), so snapshot / restore is a plain copy.
"""

import json
import math
import statistics
from dataclasses import dataclass, field
from typing import Any, Literal

from nifty.engines.gti.candles import ShapeParams, gti_shape, proxy_color
from nifty.engines.gti.patterns import DoubleTrap, stall_kind
from nifty.engines.gti.score import confirmations
from nifty.engines.gti.zones import BUYZ, SELLZ, ZoneTrack, compression, golden_side, magnet
from nifty.engines.zone_reader.rules import base_color

SNAPSHOT_VERSION = 2
BUY, SELL, TRAP = 1, 2, 3  # candle colour codes shared with pine.flow_candles
HIST = 80  # bars kept for swings, order blocks, boxes and channel offsets
SWINGS = 12  # swings kept per side
SR_MAX = 10  # swing clusters tracked per session
TOUCH_ATR = 0.15  # this close (in ATR) counts as touching a level, zone edge or trendline
EDGE_ATR = 0.1  # a close this far (in ATR) beyond a box or trendline breaks it
BOX_GROW = 1.5  # a box wider than this multiple of its opening limit is no longer compression
BOX_IMBALANCE = 0.10  # net flow share that turns compression into accumulation / distribution
EXIT_TEXT = {
    "SL": "stop hit",
    "TARGET": "trailing stop hit after the floor locked",
    "TIME": "time limit reached",
    "EOD": "end of day",
    "SESSION_END": "session ended",
    "UNSTRUCTURED": "unstructured candle while in profit (C-06)",
    "STALL": "stall (inside bar, equal bodies or diamond) while in profit (T-08)",
}
# box label -> role: accumulation / distribution take the strong buying / selling candle colours
BOX_ROLE = {"compression": "warn", "accumulation": "strong_buy", "distribution": "strong_sell"}
LEVEL_LOOK = {  # state -> (role, alpha)
    "fresh": ("info", 0.9),
    "swept": ("warn", 0.6),
    "broken": ("neutral", 0.7),
    "expired": ("neutral", 0.3),
}


@dataclass(frozen=True)
class Params:
    tf_min: int = 3
    atr_len: int = 14
    swing_len: int = 3
    or_minutes: int = 15
    sr_tol_atr: float = 0.35
    fvg_min_atr: float = 0.5
    ob_max_atr: float = 1.5
    ob_lookback: int = 15
    zone_max: int = 3
    comp_len: int = 8
    comp_atr: float = 2.0
    z_len: int = 50
    z_min: int = 20
    z_k: float = 2.0
    body_frac: float = 0.3
    color_traps: bool = True
    show_trendlines: bool = True
    show_channels: bool = True
    show_no_trade: bool = True
    # the reaction setup (minutes are IST minutes after midnight)
    entry_from: int = 570
    entry_to: int = 870
    eod_exit: int = 915
    min_range30: float = 40.0
    flow_veto_z: float = 1.0
    stop_buf_pts: float = 2.0
    min_risk_pts: float = 8.0
    max_risk_pts: float = 25.0
    min_room_pts: float = 25.0
    floor_pts: float = 20.0
    trail_pts: float = 10.0
    max_hold_min: int = 60
    max_trades: int = 4
    max_stopouts: int = 2
    cost_fixed_pts: float = 3.1
    cost_per_min_pts: float = 0.1
    # GTI (docs/engines/scalp-map.md): every switch off by default
    d_atr_len: int = 20
    d_slope: float = 0.69
    w_atr_len: int = 5
    w_slope: float = 0.68
    atr_method: Literal["rma", "sma"] = "rma"
    vp_bin_pts: float = 5.0
    golden_mode: Literal["off", "veto", "score"] = "off"
    golden_src: Literal["week_open", "fut_vwap_week", "vp_poc_week"] = "week_open"
    golden_eps_atr: float = 0.05
    k_mag: float = 0.0
    color_rule: Literal["agree", "actor"] = "agree"
    proxy_colors: bool = False
    proxy_size: float = 1.5
    proxy_yellow: float = 2.0
    proxy_yellow_bf: float = 0.3
    money_bf: float = 0.6
    use_score: bool = False
    min_conf: int = 3
    sl_max_opt: float = 20.0
    delta: float = 0.5
    stop_ttl: int = 3
    setup_c09: bool = False
    c09_strong_bf: float = 0.6
    c09_strong_atr: float = 1.2
    c09_weak_ratio: float = 0.5
    c09_bars: int = 3
    c09_sl_opt: float = 7.0
    near_atr: float = 0.5
    setup_trap2: bool = False
    trap_bars: int = 20
    eps_atr: float = 0.05
    setup_first: bool = False
    first_until: int = 675
    trigger_pad_pts: float = 0.05
    exit_unstructured: bool = False
    exit_stall: bool = False
    equal_body: float = 0.1

    @property
    def gti_on(self) -> bool:
        return (self.golden_mode != "off" or self.k_mag > 0 or self.use_score
                or self.color_rule != "agree" or self.proxy_colors or self.setup_c09
                or self.setup_trap2 or self.setup_first or self.exit_unstructured
                or self.exit_stall)  # fmt: skip


@dataclass(frozen=True)
class Sub:
    """A 1m bar inside the chart bar, for stop / trail checks."""

    end: str  # ISO-8601 UTC
    end_min: int  # IST minutes after midnight
    o: float
    h: float
    lo: float
    c: float


@dataclass(frozen=True)
class BarIn:
    t: str  # bar start, ISO-8601 UTC (also used in overlay ids)
    end: str
    day: str  # session date
    start_min: int  # IST minutes after midnight
    end_min: int
    o: float
    h: float
    lo: float
    c: float
    flow: tuple[float, float] | None = None  # futures (buy, sell) volume of the bar
    prior: tuple[float, float, float] | None = None  # previous session high, low, close
    subs: tuple[Sub, ...] = ()


@dataclass
class Out:
    plots: dict[str, float | None] = field(default_factory=dict)
    draws: list[dict[str, Any]] = field(default_factory=list)  # overlay elements
    events: list[tuple[str, dict[str, Any]]] = field(default_factory=list)
    trades: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class _Notes:
    """What the bar did at marked places: why it is at demand / supply, and whether it trapped."""

    demand: list[str] = field(default_factory=list)
    supply: list[str] = field(default_factory=list)
    trap_lo: bool = False
    trap_hi: bool = False


def _pts(x: float) -> str:
    return f"{x:,.0f}"


def zscore(win: list[float], x: float, length: int, min_n: int) -> float | None:
    """z of x within the last length values including x (population stdev); None while short."""
    win.append(x)
    del win[:-length]
    if len(win) < min_n:
        return None
    mean = math.fsum(win) / len(win)
    sd = math.sqrt(math.fsum((v - mean) ** 2 for v in win) / len(win))
    return (x - mean) / sd if sd > 0 else None


def candle_color(
    zd: float | None, zv: float | None, delta: float, o: float, h: float, lo: float, c: float,
    k: float, body_frac: float,
) -> int:  # fmt: skip
    """Colour code of one bar from futures flow (0 = normal), as pine.flow_candles:
    strong buying on an up bar, strong selling on a down bar, else big volume against the bar or
    big volume with a small body (absorption)."""
    up, down = c > o, c < o
    if zd is not None and zd >= k and up:
        return BUY
    if zd is not None and zd <= -k and down:
        return SELL
    if zv is None:
        return 0
    against = (delta > 0 and down) or (delta < 0 and up)
    rng = h - lo
    small = rng > 0 and abs(c - o) <= body_frac * rng
    return TRAP if (abs(zv) >= k and against) or (zv >= k and small) else 0


def reversal(
    o: float, h: float, lo: float, c: float, prev_o: float, prev_c: float
) -> tuple[bool, bool]:
    """(bullish, bearish) reversal candle: a pin bar (wick at least half the range, close in the
    far 40 %) or an engulfing body."""
    rng = h - lo
    if rng <= 0:
        return False, False
    bull_pin = min(o, c) - lo >= 0.5 * rng and c - lo >= 0.6 * rng
    bear_pin = h - max(o, c) >= 0.5 * rng and h - c >= 0.6 * rng
    bull_eng = c > o and prev_c < prev_o and c >= prev_o and o <= prev_c
    bear_eng = c < o and prev_c > prev_o and c <= prev_o and o >= prev_c
    return bull_pin or bull_eng, bear_pin or bear_eng


def _line_at(ln: dict[str, Any], i: int) -> float:
    return float(ln["p"] + ln["m"] * (i - ln["i"]))


class ScalpMap:
    def __init__(self, params: Params) -> None:
        self.p = params
        self.zt = ZoneTrack(params.d_atr_len, params.d_slope, params.w_atr_len, params.w_slope,
                            params.atr_method, params.vp_bin_pts)  # fmt: skip
        self.s: dict[str, Any] = {
            "v": SNAPSHOT_VERSION,
            "n": 0,  # bars seen; the current bar's index
            "day": None,
            "last_end": None,
            "last_end_min": 0,
            "atr": {"v": None, "acc": [], "pc": None},
            "hist": [],  # [t, o, h, lo, c, buy, sell]
            "zd": [],
            "zv": [],
            "trade": None,
            "pending": None,
            "view": {},
            "codes": [],  # colour codes of the last 3 bars (GTI institutional item)
            "exit_next": None,  # a GTI exit decided at the last close, done at this open
            **self._session_state(),
        }

    @staticmethod
    def _session_state() -> dict[str, Any]:
        return {
            "sess": {"n": 0, "hi": 0.0, "lo": 0.0, "or_hi": 0.0, "or_lo": 0.0},
            "levels": [],
            "zones": [],
            "box": None,
            "box_end": 0,
            "sw": {"hi": [], "lo": []},
            "st": {"trend": 0, "sh": None, "sl": None, "last": ""},
            "tl": {"sup": None, "res": None},
            "cnt": {"trades": 0, "stops": 0},
            "c09": None,  # C-09 candidate: strong bar, then its weak bar
            "dtrap": {"n": 0, "trap": None},  # T-09 detector state
        }

    # ---- contract ---------------------------------------------------------------------------
    def snapshot(self) -> dict[str, Any]:
        snap: dict[str, Any] = json.loads(
            json.dumps({**self.s, "zt": self.zt.state()}, allow_nan=False)
        )
        return snap

    def restore(self, snap: dict[str, Any]) -> None:
        if snap.get("v") != SNAPSHOT_VERSION:
            raise ValueError(f"unsupported scalp map snapshot version {snap.get('v')!r}")
        s = json.loads(json.dumps(snap, allow_nan=False))
        self.zt.load(s.pop("zt"))
        self.s = s

    def step(self, b: BarIn) -> Out:
        s, p, out = self.s, self.p, Out()
        if b.day != s["day"]:
            self._new_session(out, b)
        exited = self._manage(out, b)
        atr = self._atr(b)
        s["n"] += 1
        self._session(out, b)
        f = b.flow
        self.zt.step(b.day, b.o, b.h, b.lo, b.c, f[0] + f[1] if f else None)
        s["hist"].append([b.t, b.o, b.h, b.lo, b.c, f[0] if f else None, f[1] if f else None])
        del s["hist"][:-HIST]
        code, zd, zv = self._flow(b)
        nt = _Notes()
        if atr is not None:
            self._levels(out, b, atr, nt)
            self._zones(out, b, atr, nt)
            self._lines(b, atr, nt)
            self._swings(out, b, atr)
            self._structure(out, b, atr, nt)
            self._fvg(out, b, atr)
            self._box(out, b, atr)
        if not code and p.color_traps and (nt.trap_lo or nt.trap_hi):
            code = TRAP
        s["codes"] = [*s["codes"], code][-3:]
        rng30 = self._range30()
        view = s["view"]
        view.update(
            loc=", ".join(nt.demand + nt.supply),
            rng30=rng30,
            flow=[f[0], f[1], zd, zv] if f else None,
        )
        cands = self._detect(b, atr)
        self._setup(out, b, atr, nt, zd, rng30, exited, cands)
        if s["trade"] is not None:
            self._gti_exit(b, atr, zv)
        tr, tl = s["trade"], s["tl"]
        sup, res = self._line_plot(tl["sup"]), self._line_plot(tl["res"])
        chan = p.show_channels
        out.plots = {
            "flow_color": float(code) if code else None,
            "tl_sup": sup,
            "ch_top": sup + tl["sup"]["off"] if sup is not None and chan else None,
            "tl_res": res,
            "ch_bot": res - tl["res"]["off"] if res is not None and chan else None,
            "trade_stop": tr["stop"] if tr else None,
            "trade_floor": tr["entry"] + tr["side"] * p.floor_pts
            if tr and not tr["locked"]
            else None,
            "atr": atr,
            "trend": float(s["st"]["trend"]),
            "range30": rng30,
            "delta_z": zd,
            "vol_z": zv,
            "action": float(view["code"]),
        }
        s["last_end"], s["last_end_min"] = b.end, b.end_min
        return out

    def panel(self) -> list[tuple[str, str, str]]:
        s, p, v = self.s, self.p, self.s["view"]
        if not v:
            return [("Action", "waiting for the first bar", "neutral")]
        act = v["act"]
        rows = [("Action", f"{act[0]}: {act[1]}", act[2])]
        tr = s["trade"]
        if tr is not None:
            opt = "CE" if tr["side"] > 0 else "PE"
            lock = "floor locked" if tr["locked"] else f"floor at {_pts(self._floor(tr))}"
            rows.append(
                ("Position", f"{opt} from {tr['entry']:,.2f}, stop {_pts(tr['stop'])}, {lock}",
                 "bull" if tr["side"] > 0 else "bear")
            )  # fmt: skip
        st = s["st"]
        trend = {1: "up", -1: "down", 0: "none yet"}[st["trend"]]
        rows.append(
            ("Structure", f"{trend}{' (' + st['last'] + ')' if st['last'] else ''}", "info")
        )
        rows.append(("Location", v["loc"] or "not at a marked zone", "info"))
        quiet = v["rng30"] < p.min_range30
        rows.append(
            ("Last 30 min range", f"{v['rng30']:.0f} points ({'too quiet' if quiet else 'enough'})",
             "warn" if quiet else "neutral")
        )  # fmt: skip
        fl = v["flow"]
        if fl is None:
            rows.append(("Futures flow", "no futures ticks for this bar", "neutral"))
        else:
            z = "n/a" if fl[2] is None else f"{fl[2]:+.1f}"
            rows.append(("Futures flow", f"buy {fl[0]:,.0f} / sell {fl[1]:,.0f}, z {z}", "neutral"))
        cnt = s["cnt"]
        rows.append(
            ("Today", f"trades {cnt['trades']}/{p.max_trades}, "
                      f"stop-outs {cnt['stops']}/{p.max_stopouts}", "neutral")
        )  # fmt: skip
        if p.gti_on:
            g = self.zt.golden(p.golden_src)
            last = s["hist"][-1][4]
            where = "above" if last > g else "below" if last < g else "on"
            rows.append(
                ("GTI golden line", "unknown (no whole week yet)" if g != g
                 else f"{g:,.0f} ({p.golden_src}), price {where} it", "neutral")
            )  # fmt: skip
        rows.append(("Status", "UNTESTED: no proven edge", "warn"))
        return rows

    # ---- drawing helpers --------------------------------------------------------------------
    @staticmethod
    def _mark(
        out: Out, mid: str, t: str, px: float, role: str, text: str,
        meta: dict[str, Any] | None = None,
    ) -> None:  # fmt: skip
        out.draws.append(
            {"id": mid, "ver": 0, "kind": "marker", "t0": t, "t1": None, "p0": px, "p1": None,
             "style": {"role": role}, "text": text, "meta": meta or {}}
        )  # fmt: skip

    @staticmethod
    def _label(lv: dict[str, Any]) -> str:
        return str(lv["name"]) if lv["key"] else f"S/R {_pts(lv['px'])}"

    @staticmethod
    def _short(lv: dict[str, Any]) -> str:
        """Marker text: the triangle and its colour already give the direction and the price."""
        return str(lv["name"]) if lv["key"] else "S/R"

    def _draw_level(self, out: Out, lv: dict[str, Any], t1: str | None = None) -> None:
        if not (lv["key"] or lv["touches"] >= 2):
            return
        role, alpha = LEVEL_LOOK[lv["state"]]
        text = lv["name"] if lv["key"] else f"S/R x{lv['touches']}"
        if lv["state"] != "fresh":
            text += f" {lv['state']}"
        out.draws.append(
            {"id": lv["id"], "ver": lv["ver"], "kind": "hline", "t0": lv["t0"], "t1": t1,
             "p0": lv["px"], "p1": None,
             "style": {"role": role, "dotted": bool(lv["key"]), "alpha": alpha, "width": 1},
             "text": text,
             "meta": {"level": lv["name"], "state": lv["state"], "price": lv["px"],
                      "touches": lv["touches"]}}
        )  # fmt: skip
        lv["ver"] += 1

    def _add_level(
        self, out: Out, name: str, px: float, t0: str, above: bool, key: bool = True
    ) -> None:
        s = self.s
        lv = {"id": f"lv:{s['day']}:{name}", "name": name, "px": px, "key": key, "above": above,
              "state": "fresh", "touches": 1, "t0": t0, "i": s["n"], "ver": 0}  # fmt: skip
        s["levels"].append(lv)
        self._draw_level(out, lv)

    @staticmethod
    def _draw_zone(out: Out, z: dict[str, Any], state: str, t1: str | None) -> None:
        ob = z["typ"] == "ob"
        style: dict[str, Any] = {"role": "demand" if z["demand"] else "supply"}
        if t1 is not None:
            style["dashed"] = True
        out.draws.append(
            {"id": z["id"], "ver": z["ver"], "kind": "zone" if ob else "band", "t0": z["t0"],
             "t1": t1, "p0": z["top"], "p1": z["bot"], "style": style,
             "text": "OB" if ob else "FVG",
             "meta": {"top": z["top"], "bot": z["bot"], "type": z["typ"], "state": state,
                      "status": "active" if state == "active" else "mitigated"}}
        )  # fmt: skip
        z["ver"] += 1

    def _add_zone(
        self, out: Out, b: BarIn, typ: str, demand: bool, top: float, bot: float, t0: str
    ) -> None:
        zones = self.s["zones"]
        same = [z for z in zones if z["typ"] == typ and z["demand"] == demand]
        if len(same) >= self.p.zone_max:
            zones.remove(same[0])
            self._draw_zone(out, same[0], "expired", b.t)
        z = {"id": f"{typ}:{b.t}:{'d' if demand else 's'}", "typ": typ, "demand": demand,
             "top": top, "bot": bot, "t0": t0, "ver": 0}  # fmt: skip
        zones.append(z)
        self._draw_zone(out, z, "active", None)

    @staticmethod
    def _box_label(bx: dict[str, Any]) -> str:
        vol = bx["buy"] + bx["sell"]
        imb = (bx["buy"] - bx["sell"]) / vol if vol > 0 else 0.0
        if imb >= BOX_IMBALANCE:
            return "accumulation"
        return "distribution" if imb <= -BOX_IMBALANCE else "compression"

    def _draw_box(self, out: Out, bx: dict[str, Any], t1: str | None) -> None:
        label = bx["label"] = self._box_label(bx)
        out.draws.append(
            {"id": bx["id"], "ver": bx["ver"], "kind": "band", "t0": bx["t0"], "t1": t1,
             "p0": bx["hi"], "p1": bx["lo"], "style": {"role": BOX_ROLE[label]},
             "text": label, "meta": {"top": bx["hi"], "bot": bx["lo"], "box": label}}
        )  # fmt: skip
        bx["ver"] += 1

    # ---- session, ATR, flow -----------------------------------------------------------------
    def _new_session(self, out: Out, b: BarIn) -> None:
        s = self.s
        end = s["last_end"]
        if end is not None:
            if s["trade"] is not None:
                self._close(out, end, s["last_end_min"], s["hist"][-1][4], "SESSION_END")
            for lv in s["levels"]:
                lv["state"] = "expired"
                self._draw_level(out, lv, end)
            for z in s["zones"]:
                self._draw_zone(out, z, "expired", end)
            if s["box"] is not None:
                self._draw_box(out, s["box"], end)
        pend = s["pending"]
        if pend is not None and "trigger" in pend:
            out.events.append(
                ("alert", {"kind": "skip", "name": "NO ENTRY", "signal_bar": pend["t"],
                           "reason": f"The stop order at {pend['trigger']:,.0f} lapsed: the "
                                     "session ended."})
            )  # fmt: skip
        s.update(self._session_state())
        s["day"], s["pending"], s["exit_next"] = b.day, None, None
        if b.prior is not None:
            for name, px in zip(("PDH", "PDL", "PDC"), b.prior, strict=True):
                self._add_level(out, name, px, b.t, b.o > px)

    def _atr(self, b: BarIn) -> float | None:
        a, n = self.s["atr"], self.p.atr_len
        if self.s["sess"]["n"] == 0 or a["pc"] is None:
            tr = b.h - b.lo  # a session's first bar ignores the overnight gap
        else:
            tr = max(b.h - b.lo, abs(b.h - a["pc"]), abs(b.lo - a["pc"]))
        a["pc"] = b.c
        if a["v"] is None:
            a["acc"].append(tr)
            if len(a["acc"]) >= n:
                a["v"], a["acc"] = math.fsum(a["acc"]) / n, []
        else:
            a["v"] = (a["v"] * (n - 1) + tr) / n
        return None if a["v"] is None else float(a["v"])

    def _session(self, out: Out, b: BarIn) -> None:
        ss, p = self.s["sess"], self.p
        if ss["n"] == 0:
            ss.update(hi=b.h, lo=b.lo, or_hi=b.h, or_lo=b.lo)
        else:
            ss["hi"], ss["lo"] = max(ss["hi"], b.h), min(ss["lo"], b.lo)
        ss["n"] += 1
        or_bars = max(1, math.ceil(p.or_minutes / p.tf_min))
        if ss["n"] <= or_bars:
            ss["or_hi"], ss["or_lo"] = max(ss["or_hi"], b.h), min(ss["or_lo"], b.lo)
        if ss["n"] == or_bars:
            self._add_level(out, "ORH", ss["or_hi"], b.end, False)
            self._add_level(out, "ORL", ss["or_lo"], b.end, True)

    def _flow(self, b: BarIn) -> tuple[int, float | None, float | None]:
        p, s = self.p, self.s
        if b.flow is None:
            if not p.proxy_colors or len(s["hist"]) < 2:
                return 0, None, None
            med = statistics.median(r[2] - r[3] for r in s["hist"][-21:-1])
            code = proxy_color(b.o, b.h, b.lo, b.c, med, p.proxy_size, p.money_bf,
                               p.proxy_yellow, p.proxy_yellow_bf)  # fmt: skip
            return code, None, None
        buy, sell = b.flow
        zd = zscore(s["zd"], buy - sell, p.z_len, p.z_min)
        zv = zscore(s["zv"], buy + sell, p.z_len, p.z_min)
        if p.color_rule == "actor":
            nan = math.nan
            return base_color(nan if zd is None else zd, nan if zv is None else zv, p.z_k), zd, zv
        return candle_color(zd, zv, buy - sell, b.o, b.h, b.lo, b.c, p.z_k, p.body_frac), zd, zv

    def _range30(self) -> float:
        k = min(max(1, math.ceil(30 / self.p.tf_min)), self.s["sess"]["n"])
        w = self.s["hist"][-k:]
        return float(max(r[2] for r in w) - min(r[3] for r in w))

    def _line_plot(self, ln: dict[str, Any] | None) -> float | None:
        """A trendline's value for the plot: from the bar after it was drawn (its anchor segment
        covers the bars before), so one bar without a value separates it from the previous line."""
        if ln is None or ln["born"] == self.s["n"]:
            return None
        return _line_at(ln, self.s["n"])

    # ---- levels, zones, lines ---------------------------------------------------------------
    def _levels(self, out: Out, b: BarIn, atr: float, nt: _Notes) -> None:
        tol = TOUCH_ATR * atr
        for lv in self.s["levels"]:
            if lv["i"] == self.s["n"]:
                continue  # added on this bar
            px, label = lv["px"], self._label(lv)
            drawn = lv["key"] or lv["touches"] >= 2
            ev = ""
            if lv["above"]:
                if b.lo < px:
                    if b.c > px:
                        ev = "sweep_low"
                    elif b.c < px:
                        lv["above"], ev = False, "breakdown"
                elif drawn and b.lo <= px + tol:
                    nt.demand.append(f"support {label}")
            elif b.h > px:
                if b.c < px:
                    ev = "sweep_high"
                elif b.c > px:
                    lv["above"], ev = True, "breakout"
            elif drawn and b.h >= px - tol:
                nt.supply.append(f"resistance {label}")
            if not ev or not drawn:
                continue
            fresh = lv["state"] == "fresh"
            if ev in ("sweep_low", "sweep_high"):
                low = ev == "sweep_low"
                side = nt.demand if low else nt.supply
                if not fresh:
                    side.append(f"{'support' if low else 'resistance'} {label}")
                    continue
                side.append(f"sweep of {label}")
                lv["state"] = "swept"
                if low:
                    nt.trap_lo = True
                else:
                    nt.trap_hi = True
                self._mark(out, f"sw:{b.t}:{lv['name']}", b.t, b.lo if low else b.h,
                           "demand" if low else "supply", f"sweep {self._short(lv)}")  # fmt: skip
                self._draw_level(out, lv)
            elif lv["state"] != "broken":
                up = ev == "breakout"
                lv["state"] = "broken"
                self._mark(out, f"br:{b.t}:{lv['name']}", b.t, b.lo if up else b.h,
                           "bull" if up else "bear", f"break {self._short(lv)}")  # fmt: skip
                self._draw_level(out, lv)

    def _zones(self, out: Out, b: BarIn, atr: float, nt: _Notes) -> None:
        tol, keep = TOUCH_ATR * atr, []
        for z in self.s["zones"]:
            top, bot, fvg = z["top"], z["bot"], z["typ"] == "fvg"
            if z["demand"]:
                dead = b.lo <= bot if fvg else b.c < bot
                hit = b.lo <= top + tol
            else:
                dead = b.h >= top if fvg else b.c > top
                hit = b.h >= bot - tol
            if dead:
                self._draw_zone(out, z, "mitigated", b.t)
                continue
            if hit:
                kind = "FVG" if fvg else "order block"
                if z["demand"]:
                    nt.demand.append(f"bullish {kind}")
                else:
                    nt.supply.append(f"bearish {kind}")
            keep.append(z)
        self.s["zones"] = keep

    def _lines(self, b: BarIn, atr: float, nt: _Notes) -> None:
        """Existing trendlines: a close through one removes it; a touch is a location."""
        tl, tol = self.s["tl"], TOUCH_ATR * atr
        for key, d in (("sup", 1), ("res", -1)):
            ln = tl[key]
            if ln is None:
                continue
            v = _line_at(ln, self.s["n"])
            if d * (b.c - v) < -EDGE_ATR * atr:
                tl[key] = None
            elif d > 0 and b.lo <= v + tol:
                nt.demand.append("rising trendline")
            elif d < 0 and b.h >= v - tol:
                nt.supply.append("falling trendline")

    # ---- swings, structure, order blocks, gaps ----------------------------------------------
    def _swings(self, out: Out, b: BarIn, atr: float) -> None:
        s, k = self.s, self.p.swing_len
        if s["sess"]["n"] < 2 * k + 1:
            return  # the window must lie inside the session
        w = s["hist"][-(2 * k + 1) :]
        mid, i = w[k], s["n"] - k
        left, right = w[:k], w[k + 1 :]
        if all(mid[2] > x[2] for x in left) and all(mid[2] >= x[2] for x in right):
            self._new_swing(out, b, atr, True, mid[0], mid[2], i)
        if all(mid[3] < x[3] for x in left) and all(mid[3] <= x[3] for x in right):
            self._new_swing(out, b, atr, False, mid[0], mid[3], i)

    def _new_swing(
        self, out: Out, b: BarIn, atr: float, high: bool, t: str, px: float, i: int
    ) -> None:
        s = self.s
        sw = s["sw"]["hi" if high else "lo"]
        sw.append([t, px, i])
        del sw[:-SWINGS]
        s["st"]["sh" if high else "sl"] = {"t": t, "px": px, "broken": False, "swept": False}
        self._cluster(out, b, atr, t, px)
        if self.p.show_trendlines:
            self._fit_line(out, b, high)

    def _cluster(self, out: Out, b: BarIn, atr: float, t: str, px: float) -> None:
        """A swing near an earlier swing makes (or strengthens) a support / resistance level."""
        levels = self.s["levels"]
        near = [lv for lv in levels if abs(lv["px"] - px) <= self.p.sr_tol_atr * atr]
        if any(lv["key"] for lv in near):
            return  # the swing sits on a named level
        if near:
            lv = min(near, key=lambda x: abs(x["px"] - px))
            k = lv["touches"] + 1
            lv.update(px=(lv["px"] * (k - 1) + px) / k, touches=k)
            lv["above"] = b.c > lv["px"]
            self._draw_level(out, lv)
            return
        pool = [lv for lv in levels if not lv["key"]]
        if len(pool) >= SR_MAX:
            single = [lv for lv in pool if lv["touches"] < 2]
            if not single:
                return
            levels.remove(single[0])
        self._add_level(out, f"SR@{t}", px, t, b.c > px, key=False)

    def _fit_line(self, out: Out, b: BarIn, high: bool) -> None:
        """Trendline through the last two swing lows if rising (highs if falling), with the
        channel parallel through the farthest opposite extreme since the first anchor. The
        anchor segment is drawn to the next bar, where the plot takes over."""
        s = self.s
        key, d = ("res", -1) if high else ("sup", 1)
        pts = s["sw"]["hi" if high else "lo"]
        s["tl"][key] = None
        if len(pts) < 2:
            return
        (t1, p1, i1), (t2, p2, i2) = pts[-2], pts[-1]
        if i2 <= i1 or d * (p2 - p1) <= 0:
            return
        ln = {"p": p2, "i": i2, "m": (p2 - p1) / (i2 - i1), "off": 0.0, "born": s["n"]}
        v = _line_at(ln, s["n"])
        if d * (b.c - v) < 0:
            return  # price is already through it
        first = s["n"] - len(s["hist"]) + 1
        for k, row in enumerate(s["hist"]):
            if first + k >= i1:
                ext = row[2] if d > 0 else row[3]
                ln["off"] = max(ln["off"], d * (ext - _line_at(ln, first + k)))
        s["tl"][key] = ln
        role = "supply" if high else "demand"
        out.draws.append(
            {"id": f"tl:{t2}:{key}", "ver": 0, "kind": "line", "t0": t1, "t1": b.end, "p0": p1,
             "p1": _line_at(ln, s["n"] + 1), "style": {"role": role, "width": 1},
             "text": None, "meta": {"slope_per_bar": ln["m"]}}
        )  # fmt: skip

    def _structure(self, out: Out, b: BarIn, atr: float, nt: _Notes) -> None:
        st = self.s["st"]
        for key, d in (("sh", 1), ("sl", -1)):
            sw = st[key]
            if sw is None or sw["broken"]:
                continue
            px = sw["px"]
            if d * (b.c - px) > 0:
                tag = "CHoCH" if st["trend"] == -d else "BOS"
                st["trend"], sw["broken"] = d, True
                st["last"] = f"{tag} {'up' if d > 0 else 'down'}"
                role = "bull" if d > 0 else "bear"
                out.draws.append(
                    {"id": f"st:{b.t}:{key}", "ver": 0, "kind": "hline", "t0": sw["t"], "t1": b.t,
                     "p0": px, "p1": None, "style": {"role": role, "dashed": True, "width": 1},
                     "text": tag, "meta": {"structure": tag}}
                )  # fmt: skip
                self._order_block(out, b, atr, d)
            elif not sw["swept"] and d * ((b.h if d > 0 else b.lo) - px) > 0:
                sw["swept"] = True
                if d > 0:
                    nt.supply.append("sweep of the last swing high")
                    nt.trap_hi = True
                else:
                    nt.demand.append("sweep of the last swing low")
                    nt.trap_lo = True
                self._mark(out, f"sw:{b.t}:{key}", b.t, b.h if d > 0 else b.lo,
                           "supply" if d > 0 else "demand", "sweep")  # fmt: skip

    def _order_block(self, out: Out, b: BarIn, atr: float, d: int) -> None:
        """The last candle against the move before the bar that broke structure."""
        s, p = self.s, self.p
        hist = s["hist"]
        span = min(p.ob_lookback, s["sess"]["n"] - 1, len(hist) - 1)
        pick = next((r for r in reversed(hist[-1 - span : -1]) if d * (r[4] - r[1]) < 0), None)
        if pick is None:
            return
        top, bot = pick[2], pick[3]
        if top - bot > p.ob_max_atr * atr:  # a long wick: keep the body side
            if d > 0:
                top = max(pick[1], pick[4])
            else:
                bot = min(pick[1], pick[4])
        if not 0 < top - bot <= p.ob_max_atr * atr:
            return
        if d * (b.c - (top if d > 0 else bot)) <= 0:
            return  # price has not left the candle
        demand = d > 0
        for z in s["zones"]:
            if z["typ"] == "ob" and z["demand"] == demand and z["bot"] < top and z["top"] > bot:
                return
        self._add_zone(out, b, "ob", demand, top, bot, pick[0])

    def _fvg(self, out: Out, b: BarIn, atr: float) -> None:
        s = self.s
        if s["sess"]["n"] < 3:
            return
        a, m, c = s["hist"][-3:]
        need = self.p.fvg_min_atr * atr
        if c[3] - a[2] >= need and m[4] > m[1]:
            self._add_zone(out, b, "fvg", True, c[3], a[2], m[0])
        elif a[3] - c[2] >= need and m[4] < m[1]:
            self._add_zone(out, b, "fvg", False, a[3], c[2], m[0])

    def _box(self, out: Out, b: BarIn, atr: float) -> None:
        s, p = self.s, self.p
        bx = s["box"]
        if bx is None:
            n = p.comp_len
            if s["sess"]["n"] < n or s["n"] - n < s["box_end"]:
                return
            w = s["hist"][-n:]
            hi, lo = max(r[2] for r in w), min(r[3] for r in w)
            if hi - lo > p.comp_atr * atr:
                return
            bx = s["box"] = {
                "id": f"box:{w[0][0]}", "t0": w[0][0], "hi": hi, "lo": lo,
                "cap": BOX_GROW * p.comp_atr * atr, "ver": 0,
                "buy": math.fsum(r[5] or 0.0 for r in w),
                "sell": math.fsum(r[6] or 0.0 for r in w),
            }  # fmt: skip
            self._draw_box(out, bx, None)
            return
        up = b.c > bx["hi"] + EDGE_ATR * atr
        down = b.c < bx["lo"] - EDGE_ATR * atr
        if up or down or max(bx["hi"], b.h) - min(bx["lo"], b.lo) > bx["cap"]:
            s["box"], s["box_end"] = None, s["n"]
            self._draw_box(out, bx, b.t)  # the bar that leaves the box is not part of its flow
            if up or down:
                text = f"{bx['label']} break"
                px, role = (b.lo, "bull") if up else (b.h, "bear")
                self._mark(out, f"exp:{b.t}", b.t, px, role, text)
            return
        if b.flow is not None:
            bx["buy"] += b.flow[0]
            bx["sell"] += b.flow[1]
            if self._box_label(bx) != bx["label"]:
                self._draw_box(out, bx, None)

    # ---- the reaction setup -----------------------------------------------------------------
    def _obstacle(self, b: BarIn, side: int) -> tuple[str, float] | None:
        """The nearest marked price beyond the close in the trade's direction."""
        s = self.s
        cands: list[tuple[str, float]] = [
            (self._label(lv), lv["px"]) for lv in s["levels"] if lv["key"] or lv["touches"] >= 2
        ]
        for z in s["zones"]:
            if z["demand"] == (side < 0):
                kind = "FVG" if z["typ"] == "fvg" else "order block"
                cands.append((f"{'bullish' if z['demand'] else 'bearish'} {kind}",
                              z["top"] if side < 0 else z["bot"]))  # fmt: skip
        sw = s["st"]["sh" if side > 0 else "sl"]
        if sw is not None and not sw["broken"]:
            cands.append((f"the last swing {'high' if side > 0 else 'low'}", sw["px"]))
        ln = s["tl"]["res" if side > 0 else "sup"]
        if ln is not None:
            cands.append(("the trendline", _line_at(ln, s["n"])))
        cands.append((f"the day's {'high' if side > 0 else 'low'}",
                      s["sess"]["hi" if side > 0 else "lo"]))  # fmt: skip
        ahead = [(n, px) for n, px in cands if side * (px - b.c) > 0]
        return min(ahead, key=lambda x: side * (x[1] - b.c)) if ahead else None

    def _no_trade(
        self, out: Out, b: BarIn, side: int, tag: str, reason: str, exited: bool,
        setup: str | None = None,
    ) -> None:  # fmt: skip
        if not exited:  # an exit on this bar stays on the action card
            self.s["view"].update(act=["NO TRADE", reason, "neutral"], code=0)
        if not self.p.show_no_trade:
            return
        ev = {"kind": "no_trade", "name": "NO TRADE", "tag": tag, "reason": reason,
              "side": {1: "BUY", -1: "SELL"}.get(side)}  # fmt: skip
        if setup is not None:
            ev["setup"] = setup
        out.events.append(("alert", ev))
        px = b.lo if side > 0 else b.h if side < 0 else b.c
        mid = f"nt:{b.t}" if setup is None else f"nt:{setup}:{b.t}"
        self._mark(out, mid, b.t, px, "neutral", f"✕ {tag}", {"reason": reason})

    # ---- GTI gates --------------------------------------------------------------------------
    def _ladder_touch(self, b: BarIn, side: int) -> bool:
        names = BUYZ if side > 0 else SELLZ
        return any(
            b.lo <= z[k][1] and b.h >= z[k][0]
            for z in (self.zt.day_zones, self.zt.week_zones) if z is not None for k in names
        )  # fmt: skip

    def _gti_gates(
        self, out: Out, b: BarIn, side: int, atr: float, exited: bool, zone: bool, pattern: int,
        setup: str | None = None, against: str | None = None,
    ) -> tuple[list[str], int] | None:  # fmt: skip
        """B-01 golden veto, B-02 magnet, B-08 score. None = rejected (NO TRADE emitted), else the
        agreeing confirmation items and the score (one less when `against` names a reason)."""
        p = self.p
        g = self.zt.golden(p.golden_src)
        gs = golden_side(b.c, g, p.golden_eps_atr * atr)
        if p.golden_mode == "veto" and g == g and gs == -side:
            why = f"On the wrong side of the golden line ({g:,.0f})."
            self._no_trade(out, b, side, "golden", why, exited, setup)
            return None
        dg = magnet(b.c, g, self.zt.atr_d)
        if p.k_mag > 0 and dg == dg and abs(dg) >= p.k_mag and side * dg > 0:
            self._no_trade(out, b, side, "magnet",
                           f"Already {abs(dg):.1f} daily ATRs from the golden line ({g:,.0f}); "
                           "trades away from it are skipped.", exited, setup)  # fmt: skip
            return None
        items = confirmations(
            side, zone=zone or self._ladder_touch(b, side),
            golden=gs if p.golden_mode == "score" and g == g else None,
            structure=self.s["st"]["trend"], colors=self.s["codes"], pattern=pattern,
        )  # fmt: skip
        score = len(items) - (against is not None)
        if p.use_score and score < p.min_conf:
            have = ", ".join(items) or "none"
            minus = f"; minus one: {against}" if against else ""
            self._no_trade(out, b, side, "score",
                           f"Only {score} of {p.min_conf} confirmations ({have}{minus}).", exited,
                           setup)  # fmt: skip
            return None
        return items, score

    def _option_stop(self, out: Out, b: BarIn, side: int, risk: float, exited: bool,
                     setup: str | None = None) -> bool:  # fmt: skip
        """R-01: the index stop converted to premium points by delta must stay within the cap."""
        p = self.p
        if risk * p.delta <= p.sl_max_opt:
            return True
        self._no_trade(out, b, side, "option stop",
                       f"Option stop too wide: {risk:.0f} index points is about "
                       f"{risk * p.delta:.0f} premium points at delta {p.delta:.2f} "
                       f"(limit {p.sl_max_opt:.0f}).", exited, setup)  # fmt: skip
        return False

    def _setup(
        self, out: Out, b: BarIn, atr: float | None, nt: _Notes, zd: float | None,
        rng30: float, exited: bool, cands: list[dict[str, Any]],
    ) -> None:  # fmt: skip
        s, p, view = self.s, self.p, self.s["view"]
        tr = s["trade"]
        if tr is not None:
            opt = "CE" if tr["side"] > 0 else "PE"
            left = max(0, p.max_hold_min - (b.end_min - tr["min"]))
            view.update(act=[f"HOLD {opt}", f"stop {_pts(tr['stop'])}, {left} min left",
                             "bull" if tr["side"] > 0 else "bear"], code=2)  # fmt: skip
            return
        pend = s["pending"]
        if pend is not None:  # only a stop order outlives the bar it was placed on
            opt = "CE" if pend["side"] > 0 else "PE"
            view.update(act=["WAIT", f"{pend['setup']}: buy {opt} if price reaches "
                             f"{pend['trigger']:,.2f}", "bull" if pend["side"] > 0 else "bear"],
                        code=4)  # fmt: skip
            return
        if not exited:
            view.update(act=["NO TRADE", "no reversal candle at a marked zone", "neutral"], code=0)
        if (
            p.setup_first
            and s["sess"]["n"] == 1
            and atr is not None
            and s["cnt"]["trades"] < p.max_trades
            and s["cnt"]["stops"] < p.max_stopouts
        ):
            self._first(out, b, atr, exited)  # its own start time: before the entry hours
            if s["pending"] is not None:
                return
        idle = ""
        if atr is None:
            idle = "warming up"
        elif not p.entry_from <= b.end_min <= p.entry_to:
            idle = "outside the entry hours"
        elif s["cnt"]["stops"] >= p.max_stopouts:
            idle = f"stopped for the day ({p.max_stopouts} stop-outs)"
        elif s["cnt"]["trades"] >= p.max_trades:
            idle = f"daily limit reached ({p.max_trades} trades)"
        elif rng30 < p.min_range30:
            idle = (f"market too quiet: the last 30 minutes moved {rng30:.0f} points "
                    f"(needs {p.min_range30:.0f})")  # fmt: skip
        if idle:
            if not exited:
                view["act"][1] = idle
            return
        assert atr is not None  # idle above while warming up
        self._reaction(out, b, atr, nt, zd, exited)
        for cd in cands:
            if s["pending"] is not None:
                break
            self._arm(out, b, atr, exited, cd)

    def _reaction(
        self, out: Out, b: BarIn, atr: float, nt: _Notes, zd: float | None, exited: bool
    ) -> None:
        """Today's setup: a reversal candle at a marked zone, entered at the next bar's open."""
        s, p, view = self.s, self.p, self.s["view"]
        prev = s["hist"][-2] if s["sess"]["n"] > 1 else s["hist"][-1]
        bull, bear = reversal(b.o, b.h, b.lo, b.c, prev[1], prev[4])
        long, short = bull and bool(nt.demand), bear and bool(nt.supply)
        if not long and not short:
            return
        if long and short:
            self._no_trade(
                out, b, 0, "both sides", "The candle reacted at zones on both sides.", exited
            )
            return
        side = 1 if long else -1
        where = nt.demand if long else nt.supply
        trap = nt.trap_lo if long else nt.trap_hi
        if not p.use_score and s["st"]["trend"] == -side and not trap:
            self._no_trade(out, b, side, "against trend",
                           "Against the last structure break, and no sweep.", exited)  # fmt: skip
            return
        if not p.use_score and zd is not None and side * zd <= -p.flow_veto_z:
            self._no_trade(out, b, side, "flow against",
                           f"Futures flow is against it (delta z {zd:+.1f}).", exited)  # fmt: skip
            return
        against = (f"flow against (delta z {zd:+.1f})"
                   if zd is not None and side * zd <= -p.flow_veto_z else None)  # fmt: skip
        gated = self._gti_gates(out, b, side, atr, exited, True, side if trap else 0,
                                against=against)  # fmt: skip
        if gated is None:
            return
        items, score = gated
        wick = b.lo if long else b.h
        stop = (min(wick - p.stop_buf_pts, b.c - p.min_risk_pts) if long
                else max(wick + p.stop_buf_pts, b.c + p.min_risk_pts))  # fmt: skip
        risk = side * (b.c - stop)
        if risk > p.max_risk_pts:
            self._no_trade(out, b, side, "candle too big",
                           f"Candle too big: the stop would be {risk:.0f} points "
                           f"away (limit {p.max_risk_pts:.0f}).", exited)  # fmt: skip
            return
        if p.gti_on and not self._option_stop(out, b, side, risk, exited):
            return  # R-01 premium cap: a GTI rule, so version 1 settings keep version 1 output
        ahead = self._obstacle(b, side)
        room = None if ahead is None else side * (ahead[1] - b.c)
        if ahead is not None and room is not None and room < p.min_room_pts:
            self._no_trade(out, b, side, "no room",
                           f"No room: {ahead[0]} is only {room:.0f} points away "
                           f"(needs {p.min_room_pts:.0f}).", exited)  # fmt: skip
            return
        opt = "CE" if long else "PE"
        s["pending"] = {"side": side, "t": b.t, "stop": stop}
        why = f"{'Bullish' if long else 'Bearish'} reversal candle at: {', '.join(where)}."
        text = (f"Buy {opt} at the next candle's open: stop {_pts(stop)} ({risk:.0f} points), "
                f"lock at +{p.floor_pts:.0f}, then trail {p.trail_pts:.0f}; out after "
                f"{p.max_hold_min} minutes.")  # fmt: skip
        sig = {"side": "BUY" if long else "SELL", "option": opt, "close": b.c, "stop": stop,
               "target": b.c + side * p.floor_pts, "risk_pts": risk, "room_pts": room,
               "room_to": ahead[0] if ahead else None, "where": list(where), "trap": trap,
               "why": why, "text": text}  # fmt: skip
        if p.use_score:
            sig.update(score=score, items=items)
        out.events.append(("signal", sig))
        self._mark(out, f"sg:{b.t}", b.t, wick, "buy" if long else "sell", f"⚡ Buy {opt}",
                   {"stop": stop, "risk_pts": risk, "why": why})  # fmt: skip
        view.update(act=[f"BUY {opt}", f"at the next candle's open, stop {_pts(stop)}",
                         "bull" if long else "bear"], code=side)  # fmt: skip

    # ---- GTI setups: stop orders ------------------------------------------------------------
    def _near(self, px: float, side: int, atr: float) -> bool:
        """C-09 'near support' (side +1) / resistance: a ladder zone edge of that side, the
        previous day's low / high or the last swing low / high within near_atr x ATR."""
        s, tol = self.s, self.p.near_atr * atr
        lv = [x for z in (self.zt.day_zones, self.zt.week_zones) if z is not None
              for k in (BUYZ if side > 0 else SELLZ) for x in z[k]]  # fmt: skip
        lv += [x["px"] for x in s["levels"] if x["name"] == ("PDL" if side > 0 else "PDH")]
        sw = s["st"]["sl" if side > 0 else "sh"]
        if sw is not None:
            lv.append(sw["px"])
        return any(abs(px - x) <= tol for x in lv)

    def _detect(self, b: BarIn, atr: float | None) -> list[dict[str, Any]]:
        """Step the C-09 and T-09 detectors (every bar, trade or not); the setups they found."""
        p, s = self.p, self.s
        found: list[dict[str, Any]] = []
        buf = p.stop_buf_pts
        if p.setup_c09 and atr is not None:
            hit = self._c09_step(b, atr)
            if hit is not None:
                found.append(hit)
        if p.setup_trap2:
            dz = self.zt.day_zones
            lows = [dz[k][0] for k in BUYZ] if dz else []
            highs = [dz[k][1] for k in SELLZ] if dz else []
            if b.prior is not None:
                highs.append(b.prior[0])
                lows.append(b.prior[1])
            dt = DoubleTrap(p.trap_bars)
            dt.load(s["dtrap"])
            m = dt.step(b.t, b.h, b.lo, b.c, lows, highs, p.eps_atr * atr if atr else 0.0)
            s["dtrap"] = dt.state()
            if m is not None and m.d != 0:
                d = m.d
                found.append({
                    "setup": "T-09", "side": d, "trigger": b.h if d > 0 else b.lo,
                    "stop": b.lo - buf if d > 0 else b.h + buf, "zone": False, "left": p.stop_ttl,
                    "until": None,
                    "why": "Double trap (T-09): a sweep on each side; "
                           f"{'sellers' if d > 0 else 'buyers'} trapped last.",
                })  # fmt: skip
        return found

    def _c09_step(self, b: BarIn, atr: float) -> dict[str, Any] | None:
        """C-09: a strong bar, a weak bar (range <= c09_weak_ratio of the strong one), then
        within c09_bars bars a break of the weak bar in the strong bar's direction: arm a stop
        order the other way at the weak bar's far end (its stop is taken)."""
        p, s = self.p, self.s
        c, r = s["c09"], b.h - b.lo
        if c is not None:
            ds = c["ds"]
            c["ext"] = min(c["ext"], b.lo) if ds < 0 else max(c["ext"], b.h)
            if c["w"] is None:
                if r <= p.c09_weak_ratio * c["rs"]:
                    c["w"], c["k"] = [b.h, b.lo], 0
                    return None
                s["c09"] = None
            else:
                c["k"] += 1
                wh, wl = c["w"]
                if (ds < 0 and b.lo < wl) or (ds > 0 and b.h > wh):
                    s["c09"] = None
                    side, ext = -ds, c["ext"]
                    if not self._near(ext, side, atr):
                        return None
                    return {
                        "setup": "C-09", "side": side, "trigger": wh if side > 0 else wl,
                        "stop": ext - p.stop_buf_pts if side > 0 else ext + p.stop_buf_pts,
                        "zone": True, "left": p.stop_ttl, "until": None,
                        "why": "Strong, then weak, then the weak candle's break failed (C-09) "
                               f"near {'support' if side > 0 else 'resistance'}.",
                    }  # fmt: skip
                if c["k"] >= p.c09_bars:
                    s["c09"] = None
        if (
            r > 0
            and b.c != b.o
            and abs(b.c - b.o) >= p.c09_strong_bf * r
            and (r >= p.c09_strong_atr * atr)
        ):
            ds = 1 if b.c > b.o else -1
            s["c09"] = {"ds": ds, "rs": r, "ext": b.h if ds > 0 else b.lo, "w": None, "k": 0}
        return None

    def _first(self, out: Out, b: BarIn, atr: float, exited: bool) -> None:
        """X-01 / X-02: the session's first bar in cross-timeframe compression, on the golden
        line's side and coloured that way: a stop order beyond it, valid until first_until."""
        p, s, zt = self.p, self.s, self.zt
        if zt.day_zones is None or zt.week_zones is None:
            return
        sets = {"1d": zt.day_zones, "1w": zt.week_zones}
        ov = compression(sets)
        tol = p.near_atr * atr
        if ov is None or not ov.bot - tol <= b.c <= ov.top + tol:
            return
        gs = golden_side(b.c, zt.golden(p.golden_src), p.golden_eps_atr * atr)
        code = s["codes"][-1] if s["codes"] else 0
        side = 1 if gs == 1 and code == BUY else -1 if gs == -1 and code == SELL else 0
        if side == 0:
            return
        buf = p.stop_buf_pts
        if side > 0:
            trig = round(b.h + p.trigger_pad_pts, 2)
            stop = max(sets[ov.sell_tf][ov.sell_zone][0] - buf, trig - p.max_risk_pts)
        else:
            trig = round(b.lo - p.trigger_pad_pts, 2)
            stop = min(sets[ov.buy_tf][ov.buy_zone][1] + buf, trig + p.max_risk_pts)
        why = (f"First candle {'blue' if side > 0 else 'magenta'} in compression ({ov.buy_tf} "
               f"{ov.buy_zone} / {ov.sell_tf} {ov.sell_zone}), {'above' if side > 0 else 'below'} "
               "the golden line.")  # fmt: skip
        self._arm(out, b, atr, exited, {
            "setup": "X-01" if side > 0 else "X-02", "side": side, "trigger": trig, "stop": stop,
            "zone": True, "left": None, "until": p.first_until, "why": why,
        })  # fmt: skip

    def _arm(self, out: Out, b: BarIn, atr: float, exited: bool, cd: dict[str, Any]) -> None:
        """Gate a stop-order setup (golden, magnet, score, stop caps) and place it."""
        p, s = self.p, self.s
        side, setup, trig, stop = cd["side"], cd["setup"], cd["trigger"], cd["stop"]
        risk = side * (trig - stop)
        if risk <= 0:
            return
        gated = self._gti_gates(out, b, side, atr, exited, cd["zone"], side, setup)
        if gated is None:
            return
        items, score = gated
        cap = p.c09_sl_opt / p.delta
        if setup == "C-09" and risk > cap:
            self._no_trade(out, b, side, "C-09 stop too wide",
                           f"C-09 stop too wide: {risk:.0f} points (limit {cap:.0f}: "
                           f"{p.c09_sl_opt:.0f} premium points at delta {p.delta:.2f}).", exited,
                           setup)  # fmt: skip
            return
        if risk > p.max_risk_pts:
            self._no_trade(out, b, side, "stop too wide",
                           f"Stop too wide: {risk:.0f} points (limit {p.max_risk_pts:.0f}).",
                           exited, setup)  # fmt: skip
            return
        if not self._option_stop(out, b, side, risk, exited, setup):
            return
        s["pending"] = {"side": side, "t": b.t, "stop": stop, "trigger": trig, "left": cd["left"],
                        "until": cd["until"], "setup": setup}  # fmt: skip
        long, opt = side > 0, "CE" if side > 0 else "PE"
        text = (f"Buy {opt} if price {'rises' if long else 'falls'} to {trig:,.2f}: stop "
                f"{_pts(stop)} ({risk:.0f} points), lock at +{p.floor_pts:.0f}, then trail "
                f"{p.trail_pts:.0f}; out after {p.max_hold_min} minutes.")  # fmt: skip
        sig = {"side": "BUY" if long else "SELL", "option": opt, "close": b.c, "stop": stop,
               "target": trig + side * p.floor_pts, "risk_pts": risk, "room_pts": None,
               "room_to": None, "where": [], "trap": False, "why": cd["why"], "text": text,
               "setup": setup, "trigger": trig}  # fmt: skip
        if p.use_score:
            sig.update(score=score, items=items)
        out.events.append(("signal", sig))
        self._mark(out, f"sg:{b.t}", b.t, trig, "buy" if long else "sell",
                   f"⚡ {setup}: buy {opt} at {_pts(trig)}",
                   {"stop": stop, "risk_pts": risk, "why": cd["why"]})  # fmt: skip
        s["view"].update(act=[f"STOP ORDER {opt}", f"{setup}: buy {opt} if price reaches "
                              f"{_pts(trig)}, stop {_pts(stop)}", "bull" if long else "bear"],
                         code=side)  # fmt: skip

    # ---- the open trade ---------------------------------------------------------------------
    def _floor(self, tr: dict[str, Any]) -> float:
        return float(tr["entry"] + tr["side"] * self.p.floor_pts)

    def _manage(self, out: Out, b: BarIn) -> bool:
        """Fill a pending signal at this bar's open, then walk its 1m bars: stop first (a bar
        opening through the stop fills at its open), then the favourable extreme; a new trailing
        stop applies from the next 1m bar. True when a trade was closed on this bar."""
        s, p = self.s, self.p
        subs = b.subs or (Sub(b.end, b.end_min, b.o, b.h, b.lo, b.c),)
        why, s["exit_next"] = s["exit_next"], None
        if why is not None and s["trade"] is not None:
            self._close(out, b.t, b.start_min, subs[0].o, why)
            return True
        pend, s["pending"] = s["pending"], None
        start, fresh = 0, False
        if pend is not None and "trigger" in pend:
            k = self._stop_fill(out, b, subs, pend)
            if k is None:
                return False
            start, fresh = k, True
        elif pend is not None:
            side, entry = pend["side"], subs[0].o
            if side * (entry - pend["stop"]) <= 0:
                out.events.append(
                    ("alert", {"kind": "skip", "name": "NO ENTRY", "signal_bar": pend["t"],
                               "reason": "The next candle opened beyond the stop."})
                )  # fmt: skip
            else:
                s["trade"] = {"side": side, "sig": pend["t"], "t": b.t, "min": b.start_min,
                              "entry": entry, "stop": pend["stop"], "stop0": pend["stop"],
                              "mfe": 0.0, "mae": 0.0, "bars": 0, "locked": False}  # fmt: skip
                s["cnt"]["trades"] += 1
                out.events.append(
                    ("alert", {"kind": "entry", "name": "ENTRY", "side": "BUY" if side > 0
                               else "SELL", "entry": entry, "stop": pend["stop"],
                               "signal_bar": pend["t"]})
                )  # fmt: skip
        tr = s["trade"]
        if tr is None:
            return False
        tr["bars"] += 1
        side, entry = tr["side"], tr["entry"]
        for j, sb in enumerate(subs[start:]):
            stop = tr["stop"]
            if not (fresh and j == 0) and side * (sb.o - stop) <= 0:
                self._close(out, sb.end, sb.end_min, sb.o, "TARGET" if tr["locked"] else "SL")
                return True
            if side * ((sb.lo if side > 0 else sb.h) - stop) <= 0:
                self._close(out, sb.end, sb.end_min, stop, "TARGET" if tr["locked"] else "SL")
                return True
            tr["mfe"] = max(tr["mfe"], side * ((sb.h if side > 0 else sb.lo) - entry))
            tr["mae"] = max(tr["mae"], -side * ((sb.lo if side > 0 else sb.h) - entry))
            if tr["mfe"] >= p.floor_pts:
                lock = entry + side * max(p.floor_pts, tr["mfe"] - p.trail_pts)
                tr["stop"] = max(stop, lock) if side > 0 else min(stop, lock)
                tr["locked"] = True
            if sb.end_min >= p.eod_exit:
                self._close(out, sb.end, sb.end_min, sb.c, "EOD")
                return True
            if sb.end_min - tr["min"] >= p.max_hold_min:
                self._close(out, sb.end, sb.end_min, sb.c, "TIME")
                return True
        return False

    def _gti_exit(self, b: BarIn, atr: float | None, zv: float | None) -> None:
        """C-06 / T-08 (R-09): in profit at this close and the bar is unstructured or a stall:
        exit at the next bar's open."""
        p, s, tr = self.p, self.s, self.s["trade"]
        if tr["side"] * (b.c - tr["entry"]) <= 0:
            return
        if p.exit_stall and stall_kind([tuple(r[1:5]) for r in s["hist"][-5:]], p.equal_body):
            s["exit_next"] = "STALL"
            return
        if not p.exit_unstructured or b.h <= b.lo:
            return
        before = s["hist"][-21:-1]
        med = statistics.median(r[2] - r[3] for r in before) if before else b.h - b.lo
        dirs = [(r[4] > r[1]) - (r[4] < r[1]) for r in s["hist"][-4:-1]]
        shape = gti_shape(b.o, b.h, b.lo, b.c, med, math.nan if atr is None else atr,
                          math.nan if zv is None else zv, dirs, ShapeParams())  # fmt: skip
        if shape is None and abs(b.c - b.o) < p.money_bf * (b.h - b.lo):
            s["exit_next"] = "UNSTRUCTURED"

    def _stop_fill(
        self, out: Out, b: BarIn, subs: tuple[Sub, ...], pend: dict[str, Any]
    ) -> int | None:
        """A waiting stop order: the index of the 1m bar that reached its trigger (filled at
        max(open, trigger) for a buy, min for a sell), else None (kept, or lapsed with NO ENTRY)."""
        s = self.s
        side, trig, until = pend["side"], pend["trigger"], pend["until"]
        for k, sb in enumerate(subs):
            if until is not None and sb.end_min > until:
                break
            if (sb.h >= trig) if side > 0 else (sb.lo <= trig):
                entry = max(sb.o, trig) if side > 0 else min(sb.o, trig)
                s["trade"] = {"side": side, "sig": pend["t"], "t": b.t, "min": sb.end_min - 1,
                              "entry": entry, "stop": pend["stop"], "stop0": pend["stop"],
                              "mfe": 0.0, "mae": 0.0, "bars": 0, "locked": False}  # fmt: skip
                s["cnt"]["trades"] += 1
                out.events.append(
                    ("alert", {"kind": "entry", "name": "ENTRY", "side": "BUY" if side > 0
                               else "SELL", "entry": entry, "stop": pend["stop"],
                               "signal_bar": pend["t"], "setup": pend["setup"]})
                )  # fmt: skip
                return k
        if pend["left"] is not None:
            pend["left"] -= 1
        if pend["left"] is not None and pend["left"] <= 0:
            why = f"was not triggered within {self.p.stop_ttl} bars"
        elif until is not None and b.end_min >= until:
            why = f"was not triggered by {until // 60:02d}:{until % 60:02d}"
        else:
            s["pending"] = pend
            return None
        out.events.append(
            ("alert", {"kind": "skip", "name": "NO ENTRY", "signal_bar": pend["t"],
                       "reason": f"The stop order at {trig:,.0f} {why}."})
        )  # fmt: skip
        return None

    def _close(self, out: Out, end: str, end_min: int, px: float, reason: str) -> None:
        s, p = self.s, self.p
        tr, s["trade"] = s["trade"], None
        side = tr["side"]
        gross = side * (px - tr["entry"])
        minutes = max(0, end_min - tr["min"])
        cost = p.cost_fixed_pts + p.cost_per_min_pts * minutes
        net = gross - cost
        risk = side * (tr["entry"] - tr["stop0"])
        tr["mfe"], tr["mae"] = max(tr["mfe"], gross), max(tr["mae"], -gross)
        if reason == "SL":
            s["cnt"]["stops"] += 1
        trade = {"sig": tr["sig"], "side": side, "entry_t": tr["t"], "entry": tr["entry"],
                 "exit_t": end, "exit": px, "reason": reason, "gross": gross, "cost": cost,
                 "net": net, "r": net / risk if risk > 0 else None, "mfe": tr["mfe"],
                 "mae": tr["mae"], "bars": tr["bars"], "minutes": minutes}  # fmt: skip
        out.trades.append(trade)
        opt = "CE" if side > 0 else "PE"
        out.events.append(("alert", {"kind": "exit", "name": f"EXIT {opt}", **trade}))
        won = net > 0
        out.draws.append(
            {"id": f"tr:{tr['sig']}", "ver": 0, "kind": "line", "t0": tr["t"], "t1": end,
             "p0": tr["entry"], "p1": px, "style": {"role": "bull" if won else "bear", "width": 2},
             "text": None, "meta": {"reason": reason, "net_pts": net}}
        )  # fmt: skip
        out.draws.append(
            {"id": f"tr:{tr['sig']}:exit", "ver": 0, "kind": "label", "t0": end, "t1": None,
             "p0": px, "p1": None, "style": {"role": "bull" if won else "bear"},
             "text": f"{reason} {net:+.1f}", "meta": {}}
        )  # fmt: skip
        s["view"].update(
            act=[f"EXIT {opt}", f"{EXIT_TEXT[reason]} at {px:,.2f} ({net:+.1f} points after cost)",
                 "warn"],
            code=3,
        )  # fmt: skip

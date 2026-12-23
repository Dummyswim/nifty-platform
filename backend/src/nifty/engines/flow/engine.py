"""Engine `pine.flow_candles` (C21, display only): buyer/seller candle colours and volume bubbles
from NIFTY futures buy/sell volume (`ctx.flow`, classified from recorded ticks).

Colour codes (plot `flow_color`, kind "color"): 1 strong buying (blue), 2 strong selling (magenta;
was black, invisible on a dark chart; code unchanged), 3 operator / absorption (yellow),
4 exhaustion (parrot green); NaN = normal candle. Colours are display settings (`ui.color_*`).
Direction is the chart bar's own (close vs open). All thresholds are PROVISIONAL: the vendor's
rules are unknown (docs/engines/ladder-notes.md §1, §12.3-12.4); test them at ~60 sessions of ticks.

GTI marks (step 4, each switch off by default, `gti.flow`): labels / boxes `flow:gti:<t>:<kind>`
from the GTI colour (`zone_reader.rules.base_color`) and the daily zones, built as zone_reader does.
"""

import math
from typing import Any, Literal

from pydantic import Field

import nifty.engines.pinekit as pk
from nifty.contracts import Bar, EngineOutput, EngineParams, OverlayElement, PlotSpec, UiParams
from nifty.engines.base import register_engine
from nifty.engines.context import EngineContext
from nifty.engines.gti import flow as gf
from nifty.engines.gti.candles import geom, structure_read
from nifty.engines.ladder.zones import ZONES, ZoneAtr, zone_ladder
from nifty.engines.zone_reader.rules import base_color

NaN = pk.NaN
BUY, SELL, OPERATOR, EXHAUST = 1, 2, 3, 4
NAMES = {BUY: "buy", SELL: "sell", OPERATOR: "operator", EXHAUST: "exhaustion"}
KIND_SWITCH = {
    "lock": "show_lock", "lock_break": "show_lock", "trap": "show_trap", "fuel_n": "show_fuel",
    "fuel": "show_fuel", "lvt": "show_retest", "st": "show_retest", "be": "show_end",
    "se": "show_end", "bubble_ok": "show_bubble_check", "cluster": "show_cluster",
    "two_black": "show_two_black",
}  # fmt: skip
GTI_SWITCHES = tuple(dict.fromkeys(KIND_SWITCH.values()))


class FlowUi(UiParams):
    show_colors: bool = Field(default=True, title="Colour candles by buyer/seller flow")
    show_bubbles: bool = Field(default=True, title="Show volume bubbles")
    show_delta: bool = Field(default=False, title="Show delta histogram")
    show_panel: bool = Field(default=False, title="Show flow table")
    color_strong_buy: str = Field(default="#2962ff", title="Strong buying candle")
    color_strong_sell: str = Field(default="#e040fb", title="Strong selling candle (magenta)")
    color_operator: str = Field(default="#ffd600", title="Operator / absorption candle")
    color_exhaustion: str = Field(default="#76ff03", title="Exhaustion candle (parrot green)")
    color_bubble_buy: str = Field(default="#26a69a", title="Buying bubble")
    color_bubble_sell: str = Field(default="#ef5350", title="Selling bubble")


class FlowParams(EngineParams):
    fut_roll: Literal["volume", "nearest"] = Field("volume", title="Futures roll rule")
    z_len: int = Field(50, ge=5, title="z-score window (bars with flow) [PROVISIONAL]")
    z_min: int = Field(20, ge=2, title="Bars needed before z-scores [PROVISIONAL]")
    k: float = Field(2.0, gt=0, title="Colour threshold k (z) [PROVISIONAL]")
    yellow_src: Literal["volume", "delta"] = Field(
        "volume", title="Yellow: |z| of volume or of delta [PROVISIONAL]"
    )
    body_frac: float = Field(0.3, ge=0, le=1, title="Yellow small body (of range) [PROVISIONAL]")
    exhaustion_green: bool = Field(False, title="Operator rule on up bars = exhaustion (older GTI)")
    tod_baseline: bool = Field(False, title="z vs the same time of day (past sessions)")
    tod_sessions: int = Field(20, ge=2, title="Time-of-day sessions")
    tod_min: int = Field(5, ge=2, title="Time-of-day sessions needed")
    bubble_z: list[float] = Field(
        default_factory=lambda: [3.0, 6.0, 9.0, 12.0], title="Bubble z bands [PROVISIONAL]"
    )
    # GTI marks (GTI_EXECUTION_FORMULAS I-02..I-12): display only, each off by default
    show_lock: bool = Field(False, title="GTI: yellow lock box and its break (I-02)")
    show_trap: bool = Field(False, title="GTI: trapped sellers / buyers at a zone (I-03/I-04)")
    show_fuel: bool = Field(False, title="GTI: three-black counter, close above (I-05/I-06)")
    show_retest: bool = Field(False, title="GTI: LVT / ST retests (I-09)")
    show_end: bool = Field(False, title="GTI: Buying End / Selling End (I-10)")
    show_bubble_check: bool = Field(
        False, title="GTI: bubble valid / invalid, session net (I-07/08)"
    )
    show_cluster: bool = Field(False, title="GTI: signal clusters (I-11)")
    show_two_black: bool = Field(False, title="GTI: two-black branch label (I-12)")
    lock_min: int = Field(90, ge=1, title="GTI: yellow lock minutes [S]")
    trap_bars: int = Field(3, ge=1, title="GTI: bars the trapped low / high must hold [G]")
    fuel_n: int = Field(3, ge=1, title="GTI: black (blue) bars in a zone visit [S]")
    retest_atr: float = Field(0.5, gt=0, title="GTI: price leaves a level by (ATR) [G]")
    touch_atr: float = Field(0.15, ge=0, title="GTI: touch tolerance (ATR) [G]")
    lvt_zv: float = Field(-0.5, title="GTI: LVT / ST volume z at most [G]")
    st_zd: float = Field(1.0, gt=0, title="GTI: ST |delta z| below [G]")
    st_dir: Literal[1, -1] = Field(1, title="GTI: ST = +1 sellers turn buyers | -1 sell initiation")
    end_bars: int = Field(5, ge=1, title="GTI: BE / SE new high / low over bars [G]")
    end_div: float = Field(1.0, ge=0, title="GTI: BE / SE delta z below the last swing's by [G]")
    end_wick: float = Field(0.4, ge=0, le=1, title="GTI: BE / SE climax wick (of range) [G]")
    swing_len: int = Field(3, ge=1, title="GTI: swing pivot length")
    bias_min: int = Field(2, ge=1, title="GTI: bubble net for a bias [G]")
    cluster_bars: int = Field(5, ge=2, title="GTI: cluster window (bars with flow) [I]")
    cluster_atr: float = Field(0.5, gt=0, title="GTI: cluster price span (ATR) [I]")
    two_black_bars: int = Field(20, ge=1, title="GTI: two-black watch (bars with flow) [I]")
    eps_atr: float = Field(0.05, ge=0, title="GTI: price tolerance (ATR) [G]")
    atr_len: int = Field(14, ge=2, title="GTI: chart ATR length")
    atr_method: Literal["rma", "sma"] = Field("rma", title="Daily zones: ATR method (as ladder)")
    d_atr_len: int = Field(20, ge=1, title="Daily zones: ATR length (as ladder)")
    d_slope: float = Field(0.69, gt=0, title="Daily zones: ATR slope (as ladder)")
    ui: FlowUi = Field(default_factory=FlowUi)

    @property
    def gti_on(self) -> bool:
        return any(getattr(self, s) for s in GTI_SWITCHES)


def candle_color(
    zd: float, zv: float, delta: float, o: float, h: float, lo: float, c: float, p: FlowParams
) -> int:
    """The colour code of one bar (0 = normal). zd / zv: z of delta / volume (NaN = unknown)."""
    up, down = c > o, c < o
    if zd == zd and zd >= p.k and up:
        return BUY
    if zd == zd and zd <= -p.k and down:
        return SELL
    zy = zv if p.yellow_src == "volume" else zd
    rng, body = h - lo, abs(c - o)
    against = (delta > 0 and down) or (delta < 0 and up)
    yellow = (zy == zy and abs(zy) >= p.k and against) or (
        zv == zv and zv >= p.k and rng > 0 and body <= p.body_frac * rng
    )
    if not yellow:
        return 0
    return EXHAUST if p.exhaustion_green and up else OPERATOR


def bubble_tier(zv: float, bands: list[float]) -> int:
    """1..len(bands): the highest band zv reaches; 0 = no bubble."""
    if zv != zv:
        return 0
    return sum(1 for b in sorted(bands) if zv >= b)


def _text(h: gf.Hit, p: FlowParams) -> str:
    k, x = h.kind, h.extra
    if k == "lock":
        return "yellow lock"
    if k == "lock_break":
        return {1: "lock break ↑", -1: "lock break ↓", 0: "lock whipsaw"}[h.side]
    if k == "trap":
        return "trapped sellers" if h.side > 0 else "trapped buyers"
    if k == "fuel_n":
        return f"fuel {x['n']}"
    if k == "fuel":
        return f"{x['n']} blacks, close above" if h.side > 0 else f"{x['n']} blues, close below"
    if k == "lvt":
        return "LVT"
    if k == "st":
        return "ST ↑" if p.st_dir == 1 else "ST ↓"
    if k in ("be", "se"):
        return k.upper()
    if k == "bubble_ok":
        return "valid" if x["valid"] else "invalid"
    if k == "cluster":
        return {1: "bull cluster", -1: "bear cluster", 0: "mixed: sideways"}[h.side]
    return f"2 blacks: {x['branch'].replace('_', ' ')}"


class _Gti:
    """The GTI detectors, the daily zones (as zone_reader) and the chart ATR they need."""

    def __init__(self, p: FlowParams) -> None:
        self.p = p
        self.datr = ZoneAtr(p.d_atr_len, p.atr_method)
        self.atr = pk.AtrSess(p.atr_len)
        self.day: str | None = None
        self.dh = self.dl = self.dc = self.a = NaN
        self.zones: dict[str, tuple[float, float]] | None = None
        self.count: dict[str, int] = {}
        self.lock = gf.YellowLock(p.lock_min)
        self.trap = gf.Trap(p.trap_bars, p.eps_atr)
        self.fuel = gf.Fuel(p.fuel_n)
        self.retest = gf.Retest(p.retest_atr, p.touch_atr, p.lvt_zv, p.st_zd)
        self.end = gf.EndOfLeg(p.swing_len, p.end_bars, p.end_div, p.end_wick, p.k)
        self.bub = gf.BubbleCheck(p.bias_min)
        self.cl = gf.Cluster(p.cluster_bars, p.cluster_atr)
        self.tb = gf.TwoBlack(p.two_black_bars, p.eps_atr)

    def dets(self) -> dict[str, Any]:
        return {"lock": self.lock, "trap": self.trap, "fuel": self.fuel, "retest": self.retest,
                "end": self.end, "bub": self.bub, "cl": self.cl, "tb": self.tb}  # fmt: skip

    def price(self, bar: Bar, day: str) -> None:
        """Every bar, with or without flow: the session roll, daily zones and chart ATR."""
        new = day != self.day
        if new:
            if self.day is not None:
                self.datr.update(self.dh, self.dl, self.dc)
            self.day, self.dh, self.dl = day, bar.high, bar.low
            a = self.datr.value
            self.zones = None if a != a else zone_ladder(bar.open, a, self.p.d_slope)
            for d in self.dets().values():
                d.reset()
            edges = (
                [] if self.zones is None else sorted({x for z in self.zones.values() for x in z})
            )
            self.retest.set_fixed(edges)
            self.count = {}
        self.dh, self.dl, self.dc = max(self.dh, bar.high), min(self.dl, bar.low), bar.close
        self.a = self.atr.update(bar.high, bar.low, bar.close, new_session=new)

    def side(self, bar: Bar) -> str | None:
        """'buy' / 'sell' when the bar overlaps daily zones of one side only."""
        if self.zones is None:
            return None
        hit = {z.split("_")[0] for z in ZONES
               if bar.low <= self.zones[z][1] and bar.high >= self.zones[z][0]}  # fmt: skip
        if len(hit) != 1:
            return None
        return "buy" if hit == {"demand"} else "sell"

    def step(self, bar: Bar, zd: float, zv: float, delta: float, tier: int) -> list[gf.Hit]:
        col = base_color(zd, zv, self.p.k)
        o, h, lo, c = bar.open, bar.high, bar.low, bar.close
        b = gf.Fb(bar.bar_start_utc, o, h, lo, c, col, zd, zv)
        side, a = self.side(bar), self.a
        hits = self.lock.step(b) + self.trap.step(b, side, a) + self.fuel.step(b, side)
        hits += self.retest.step(b, a, side == "sell")
        for e in self.end.step(b):
            if e.kind.startswith("swing"):
                self.retest.add_level(e.p)
            else:
                hits.append(e)
        tier = tier if delta != 0 else 0
        buying = delta > 0
        hits += self.bub.step(b, tier, buying)
        hits += self.tb.step(b, structure_read(geom(o, h, lo, c), (c > o) - (c < o)), a)
        ks = [(x.kind, x.side) for x in hits]
        bull = (col == gf.BLUE) + (tier > 0 and buying) + ks.count(("lvt", 1))
        bull += ks.count(("trap", 1))
        bear = (col == gf.BLACK) + (tier > 0 and not buying) + ks.count(("be", -1))
        bear += ks.count(("trap", -1))
        hits += self.cl.step(b, bull, bear, a)
        if col in (gf.BLUE, gf.BLACK):
            self.retest.add_level(h)
            self.retest.add_level(lo)
        return hits

    def state(self) -> dict[str, Any]:
        z = None if self.zones is None else {k: list(v) for k, v in self.zones.items()}
        return {"datr": self.datr.state(), "atr": self.atr.state(), "day": self.day,
                "v": pk.enc([self.dh, self.dl, self.dc, self.a]), "zones": z,
                "count": dict(self.count),
                "det": {k: d.state() for k, d in self.dets().items()}}  # fmt: skip

    def load(self, st: dict[str, Any]) -> None:
        self.datr.load(st["datr"])
        self.atr.load(st["atr"])
        self.day, self.count = st["day"], dict(st["count"])
        self.dh, self.dl, self.dc, self.a = pk.dec(st["v"])
        z = st["zones"]
        self.zones = None if z is None else {k: (v[0], v[1]) for k, v in z.items()}
        for k, d in self.dets().items():
            d.load(st["det"][k])


class FlowCandles:
    id = "pine.flow_candles"
    version = "3"
    default_timeframe = "5m"
    Params = FlowParams
    plots = [
        PlotSpec(name="flow_color", kind="color", role="neutral", pane="overlay"),
        PlotSpec(name="delta", kind="hist", role="neutral", pane="own"),
        PlotSpec(name="buy_vol", role="hidden"),
        PlotSpec(name="sell_vol", role="hidden"),
        PlotSpec(name="delta_z", role="hidden"),
        PlotSpec(name="vol_z", role="hidden"),
    ]
    warmup_bars = 50
    warmup_sessions = 60  # the daily zone ATR (GTI marks), as zone_reader
    uses_fut_flow = True  # runners load ticks-derived flow only for engines that ask

    def __init__(self, params: FlowParams, ctx: EngineContext) -> None:
        if params.z_min > params.z_len or params.tod_min > params.tod_sessions:
            raise ValueError("z_min <= z_len and tod_min <= tod_sessions")
        self.p, self.ctx = params, ctx
        self.zd = pk.ZScore(params.z_len, params.z_min)
        self.zv = pk.ZScore(params.z_len, params.z_min)
        self.td = pk.TodZScore(params.tod_sessions, params.tod_min)
        self.tv = pk.TodZScore(params.tod_sessions, params.tod_min)
        self.n_flow = 0
        self.counts = {n: 0 for n in NAMES.values()}
        self.last: dict[str, float] = {}
        self.g = _Gti(params) if params.gti_on else None

    def _step(self, bar: Bar) -> EngineOutput:
        names = ("flow_color", "delta", "buy_vol", "sell_vol", "delta_z", "vol_z")
        nan: dict[str, float | None] = dict.fromkeys(names, NaN)
        if self.g is not None:
            self.g.price(bar, self.ctx.calendar.session_date(bar.bar_start_utc).isoformat())
        f = self.ctx.flow(bar)
        if f is None:
            out = EngineOutput(plots=nan)
            if self.g is not None:  # price windows (trap hold, lock box, swings) still see it
                self._marks(bar, self.g.step(bar, NaN, NaN, 0.0, 0), out)
            return out
        buy, sell = f
        delta, vol = buy - sell, buy + sell
        if self.p.tod_baseline:
            slot = f"{pk.bar_minutes_ist(bar.bar_start_utc)}"
            zd, zv = self.td.update(slot, delta), self.tv.update(slot, vol)
        else:
            zd, zv = self.zd.update(delta), self.zv.update(vol)
        self.n_flow += 1
        code = candle_color(zd, zv, delta, bar.open, bar.high, bar.low, bar.close, self.p)
        if code:
            self.counts[NAMES[code]] += 1
        out = EngineOutput(
            plots={
                "flow_color": float(code) if code else NaN,
                "delta": delta,
                "buy_vol": buy,
                "sell_vol": sell,
                "delta_z": zd,
                "vol_z": zv,
            }  # fmt: skip
        )
        tier = bubble_tier(zv, self.p.bubble_z)
        if tier and delta != 0:
            buying = delta > 0
            out.overlay_ops.append(
                OverlayElement(
                    id=f"flow:{bar.bar_start_utc.isoformat()}:bubble",
                    kind="marker",
                    t0=bar.bar_start_utc,
                    p0=bar.low if buying else bar.high,
                    style={"role": "buy" if buying else "sell", "bubble": tier},
                    text=f"{math.floor(zv)}σ",
                )  # fmt: skip
            )
        if self.g is not None:
            self._marks(bar, self.g.step(bar, zd, zv, delta, tier), out)
        self.last = {"buy": buy, "sell": sell, "zd": zd, "zv": zv, "code": code}
        return out

    def _marks(self, bar: Bar, hits: list[gf.Hit], out: EngineOutput) -> None:
        assert self.g is not None
        for h in hits:
            if not getattr(self.p, KIND_SWITCH[h.kind]):
                continue
            self.g.count[h.kind] = self.g.count.get(h.kind, 0) + 1
            side = self.p.st_dir if h.kind == "st" else h.side
            role = "buy" if side > 0 else "sell" if side < 0 else "neutral"
            meta = {"gti": h.kind} | {
                k: v.isoformat() if hasattr(v, "isoformat") else v for k, v in h.extra.items()
            }
            el = OverlayElement(
                id=f"flow:gti:{h.t0.isoformat()}:{h.kind}", kind="label", t0=h.t0, p0=h.p,
                text=_text(h, self.p), style={"role": role}, meta=meta,
            )  # fmt: skip
            if h.kind == "lock":
                t1 = h.extra["t1"] + (bar.bar_end_utc - bar.bar_start_utc)  # last bar's end
                box = {"kind": "zone", "t1": t1, "p1": h.extra["bot"], "style": {"role": "neutral"},
                       "meta": meta | {"status": "projected"}}  # fmt: skip
                el = el.model_copy(update=box)
            out.overlay_ops.append(el)

    # ---- Engine protocol ----------------------------------------------------------------------
    def on_bar(self, bar: Bar) -> EngineOutput:
        return self._step(bar)

    def on_provisional(self, bar: Bar) -> EngineOutput:
        tmp = FlowCandles(self.p, self.ctx)
        tmp.restore(self.snapshot())
        return EngineOutput(plots=tmp._step(bar).plots)

    def snapshot(self) -> dict[str, Any]:
        snap = {"zd": self.zd.state(), "zv": self.zv.state(), "td": self.td.state(),
                "tv": self.tv.state(), "n": self.n_flow, "counts": dict(self.counts),
                "last": {k: pk.enc([v])[0] for k, v in self.last.items()}}  # fmt: skip
        if self.g is not None:
            snap["gti"] = self.g.state()
        return snap

    def restore(self, snap: dict[str, Any]) -> None:
        self.zd.load(snap["zd"])
        self.zv.load(snap["zv"])
        self.td.load(snap["td"])
        self.tv.load(snap["tv"])
        self.n_flow, self.counts = snap["n"], dict(snap["counts"])
        self.last = {k: pk.dec([v])[0] for k, v in snap["last"].items()}
        if self.g is not None and "gti" in snap:
            self.g.load(snap["gti"])

    def panel(self) -> dict[str, Any] | None:
        lt = self.last
        if not lt:
            return {"rows": [{"label": "Flow", "value": "no futures ticks for these bars",
                              "role": "warn"}]}  # fmt: skip

        def f(x: float) -> str:
            return "n/a" if x != x else f"{x:.1f}"

        c = self.counts
        rows = [
            ("Last bar buy / sell", f"{lt['buy']:.0f} / {lt['sell']:.0f}", "neutral"),
            ("Delta z / volume z", f"{f(lt['zd'])} / {f(lt['zv'])}", "neutral"),
            ("Bars with flow", str(self.n_flow), "neutral"),
            ("Strong buy / strong sell / operator / exhaustion",
             f"{c['buy']} / {c['sell']} / {c['operator']} / {c['exhaustion']}", "info"),
            ("Rules", "PROVISIONAL (vendor rules unknown)", "warn"),
        ]  # fmt: skip
        g = self.g
        if g is not None:
            if g.zones is None:
                n = f"warming up ({g.datr.n}/{self.p.d_atr_len} sessions)"
                rows.append(("GTI daily zones", n, "warn"))
            marks = " · ".join(f"{k} {n}" for k, n in sorted(g.count.items())) or "none"
            rows.append(("GTI marks (today)", marks, "info"))
            if self.p.show_bubble_check:
                rows.append(("Bubble net (today)", f"{g.bub.net:+d}, bias {g.bub.bias:+d}", "info"))
        return {"rows": [{"label": a, "value": b, "role": r} for a, b, r in rows]}


register_engine(FlowCandles, ready=True)

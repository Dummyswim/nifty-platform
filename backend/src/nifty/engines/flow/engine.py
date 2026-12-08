"""Engine `pine.flow_candles` (C21, display only): buyer/seller candle colours and volume bubbles
from NIFTY futures buy/sell volume (`ctx.flow`, classified from recorded ticks).

Colour codes (plot `flow_color`, kind "color"): 1 strong buying (blue), 2 strong selling (magenta;
was black, invisible on a dark chart; code unchanged), 3 operator / absorption (yellow),
4 exhaustion (parrot green); NaN = normal candle. Colours are display settings (`ui.color_*`).
Direction is the chart bar's own (close vs open). All thresholds are PROVISIONAL: the vendor's
rules are unknown (docs/engines/ladder-notes.md §1, §12.3-12.4); test them at ~60 sessions of ticks.
"""

import math
from typing import Any, Literal

from pydantic import Field

import nifty.engines.pinekit as pk
from nifty.contracts import Bar, EngineOutput, EngineParams, OverlayElement, PlotSpec, UiParams
from nifty.engines.base import register_engine
from nifty.engines.context import EngineContext

NaN = pk.NaN
BUY, SELL, OPERATOR, EXHAUST = 1, 2, 3, 4
NAMES = {BUY: "buy", SELL: "sell", OPERATOR: "operator", EXHAUST: "exhaustion"}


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
    ui: FlowUi = Field(default_factory=FlowUi)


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


class FlowCandles:
    id = "pine.flow_candles"
    version = "1"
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

    def _step(self, bar: Bar) -> EngineOutput:
        names = ("flow_color", "delta", "buy_vol", "sell_vol", "delta_z", "vol_z")
        nan: dict[str, float | None] = dict.fromkeys(names, NaN)
        f = self.ctx.flow(bar)
        if f is None:
            return EngineOutput(plots=nan)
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
                    p0=bar.high if buying else bar.low,
                    style={"role": "buy" if buying else "sell", "bubble": tier},
                    text=f"{math.floor(zv)}σ",
                )  # fmt: skip
            )
        self.last = {"buy": buy, "sell": sell, "zd": zd, "zv": zv, "code": code}
        return out

    # ---- Engine protocol ----------------------------------------------------------------------
    def on_bar(self, bar: Bar) -> EngineOutput:
        return self._step(bar)

    def on_provisional(self, bar: Bar) -> EngineOutput:
        tmp = FlowCandles(self.p, self.ctx)
        tmp.restore(self.snapshot())
        return EngineOutput(plots=tmp._step(bar).plots)

    def snapshot(self) -> dict[str, Any]:
        return {"zd": self.zd.state(), "zv": self.zv.state(), "td": self.td.state(),
                "tv": self.tv.state(), "n": self.n_flow, "counts": dict(self.counts),
                "last": {k: pk.enc([v])[0] for k, v in self.last.items()}}  # fmt: skip

    def restore(self, snap: dict[str, Any]) -> None:
        self.zd.load(snap["zd"])
        self.zv.load(snap["zv"])
        self.td.load(snap["td"])
        self.tv.load(snap["tv"])
        self.n_flow, self.counts = snap["n"], dict(snap["counts"])
        self.last = {k: pk.dec([v])[0] for k, v in snap["last"].items()}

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
        return {"rows": [{"label": a, "value": b, "role": r} for a, b, r in rows]}


register_engine(FlowCandles, ready=True)

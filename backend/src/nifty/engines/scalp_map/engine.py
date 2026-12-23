"""Engine research.scalp_map: one indicator for the whole chart (logic in core.py).

Draws, on its own timeframe (3m by default): PDH / PDL / PDC, the opening range, swing-cluster
support and resistance, order blocks, fair value gaps, BOS / CHoCH, compression boxes, trendlines
and channels, and colours the candles from NIFTY futures buy / sell volume (ctx.flow, the same
codes as pine.flow_candles). On top it runs one setup, a reversal candle at a marked zone, as
signal events (side BUY = buy CE, SELL = buy PE; entry at the next bar's open, stop behind the
candle's wick) and follows the trade with the floor-lock-trail exit; every rejected candidate is
an alert of kind no_trade with a plain reason. The panel is the action card.

UNTESTED: no threshold here has a measured edge. Backtests get no futures flow (the backtest
runner does not load it), so they judge the price-only version of the setup.

The live collector stores each 1m bar in the same transaction that runs the engines, so a failure
here must not escape: the first error switches the engine off and shows on the panel.
"""

from datetime import datetime
from typing import TYPE_CHECKING, Any, Literal

from pydantic import Field

from nifty.contracts import (
    TF_MINUTES,
    Bar,
    EngineOutput,
    EngineParams,
    Ev,
    OverlayElement,
    PlotSpec,
    TradeRecord,
    UiParams,
)
from nifty.engines.base import register_engine
from nifty.engines.pinekit import bar_minutes_ist
from nifty.engines.scalp_map.core import BarIn, Out, Params, ScalpMap, Sub

if TYPE_CHECKING:
    from nifty.engines.context import EngineContext

SNAPSHOT_VERSION = 1
HHMM = r"^([01]\d|2[0-3]):[0-5]\d$"
TIME_FIELDS = ("entry_from", "entry_to", "eod_exit", "first_until")


class ScalpMapUi(UiParams):
    show_panel: bool = Field(default=True, title="Show the action card")
    show_colors: bool = Field(default=True, title="Colour candles by futures flow")
    show_fvg: bool = Field(default=True, title="Show FVG boxes (off: dotted mid line)")
    show_rejected: bool = Field(
        default=True, title="Show rejected setups (grey ✕ text: NO TRADE reasons)"
    )
    color_strong_buy: str = Field(default="#2962ff", title="Strong buying candle (blue)")
    color_strong_sell: str = Field(default="#e040fb", title="Strong selling candle (magenta)")
    color_operator: str = Field(default="#ffd600", title="Trap / absorption candle (yellow)")


class ScalpMapParams(EngineParams):
    fut_roll: Literal["volume", "nearest"] = Field("volume", title="Futures roll rule (flow)")
    atr_len: int = Field(14, ge=2, le=100, title="ATR length")
    swing_len: int = Field(3, ge=1, le=10, title="Swing: bars on each side")
    or_minutes: int = Field(15, ge=1, le=120, title="Opening range, minutes")
    sr_tol_atr: float = Field(0.35, gt=0, le=3, title="S/R: swings this close (ATR) are one level")
    fvg_min_atr: float = Field(0.5, ge=0, le=5, title="FVG: smallest gap (ATR)")
    ob_max_atr: float = Field(1.5, gt=0, le=10, title="Order block: largest height (ATR)")
    ob_lookback: int = Field(15, ge=1, le=60, title="Order block: bars searched back")
    zone_max: int = Field(3, ge=1, le=10, title="Zones kept per kind and side")
    comp_len: int = Field(8, ge=3, le=60, title="Compression: bars in the box")
    comp_atr: float = Field(2.0, gt=0, le=10, title="Compression: largest box height (ATR)")
    z_len: int = Field(50, ge=5, le=500, title="Flow z-score window (bars with flow)")
    z_min: int = Field(20, ge=2, le=500, title="Bars needed before flow z-scores")
    z_k: float = Field(2.0, gt=0, le=10, title="Candle colour threshold (z)")
    body_frac: float = Field(0.3, ge=0, le=1, title="Yellow: small body (share of range)")
    color_traps: bool = Field(True, title="Colour sweep candles yellow even without flow")
    show_trendlines: bool = Field(True, title="Draw trendlines")
    show_channels: bool = Field(True, title="Draw channel parallels")
    show_no_trade: bool = Field(True, title="Mark rejected setups (NO TRADE)")
    entry_from: str = Field("09:30", pattern=HHMM, title="First entry (bar end, IST)")
    entry_to: str = Field("14:30", pattern=HHMM, title="Last entry (bar end, IST)")
    eod_exit: str = Field("15:15", pattern=HHMM, title="Exit everything at (IST)")
    min_range30: float = Field(40.0, ge=0, le=1000, title="Skip unless the last 30 min moved, pts")
    flow_veto_z: float = Field(1.0, ge=0, le=10, title="Skip when flow z is this far against")
    stop_buf_pts: float = Field(2.0, ge=0, le=50, title="Stop this far beyond the wick, pts")
    min_risk_pts: float = Field(8.0, gt=0, le=100, title="Smallest stop distance, pts")
    max_risk_pts: float = Field(25.0, gt=0, le=200, title="Largest stop distance, pts")
    min_room_pts: float = Field(25.0, ge=0, le=500, title="Room needed to the next level, pts")
    floor_pts: float = Field(20.0, gt=0, le=500, title="Floor: lock the stop here, pts")
    trail_pts: float = Field(10.0, gt=0, le=500, title="Trail behind the best price, pts")
    max_hold_min: int = Field(60, ge=1, le=375, title="Longest hold, minutes")
    max_trades: int = Field(4, ge=1, le=50, title="Most trades a day")
    max_stopouts: int = Field(2, ge=1, le=50, title="Stop for the day after this many stop-outs")
    cost_fixed_pts: float = Field(3.1, ge=0, le=50, title="Round-trip cost, fixed part, pts")
    cost_per_min_pts: float = Field(0.1, ge=0, le=5, title="Cost per minute held (decay), pts")
    # GTI rules (docs/engines/scalp-map.md); every switch off by default. [S] stated by GTI,
    # [I] our reading of him, [G] our guess.
    d_atr_len: int = Field(20, ge=1, le=200, title="[S] Daily zones: ATR length (as ladder)")
    d_slope: float = Field(0.69, gt=0, le=5, title="[S] Daily zones: ATR slope (as ladder)")
    w_atr_len: int = Field(5, ge=1, le=100, title="[S] Weekly zones: ATR length (as ladder)")
    w_slope: float = Field(0.68, gt=0, le=5, title="[S] Weekly zones: ATR slope (as ladder)")
    atr_method: Literal["rma", "sma"] = Field("rma", title="Zones: ATR method (as ladder)")
    vp_bin_pts: float = Field(5.0, gt=0, le=100, title="[G] Weekly volume profile bin, pts")
    golden_mode: Literal["off", "veto", "score"] = Field(
        "off", title="[I] Golden line: off / veto the wrong side (B-01) / count it in the score"
    )
    golden_src: Literal["week_open", "fut_vwap_week", "vp_poc_week"] = Field(
        "week_open", title="[I] Golden line: week open / futures-volume VWAP / volume POC (proxy)"
    )
    golden_eps_atr: float = Field(
        0.05, ge=0, le=5, title="[G] Golden line: 'at the line' band, ATR"
    )
    k_mag: float = Field(
        0.0, ge=0, le=20, title="[G] Magnet: skip trades away from the line beyond k daily ATRs "
        "(0 = off; GTI 1.5) [PROVISIONAL]"
    )  # fmt: skip
    color_rule: Literal["agree", "actor"] = Field(
        "agree", title="[I] Candle colour: close must agree with flow / flow alone (zone_reader)"
    )
    proxy_colors: bool = Field(False, title="[G] Colour from price alone when there is no flow")
    proxy_size: float = Field(1.5, gt=0, le=10, title="[G] Price colour: range vs median range")
    proxy_yellow: float = Field(2.0, gt=0, le=10, title="[G] Price yellow: range vs median range")
    proxy_yellow_bf: float = Field(0.3, ge=0, le=1, title="[G] Price yellow: largest body share")
    money_bf: float = Field(0.6, ge=0, le=1, title="[S] Money candle: smallest body share")
    use_score: bool = Field(False, title="[S] Trade only with enough confirmations (B-08)")
    min_conf: int = Field(3, ge=1, le=5, title="[S] Confirmations needed")
    sl_max_opt: float = Field(
        20.0, gt=0, le=200, title="[S] Largest stop, option premium pts (R-01)"
    )
    delta: float = Field(0.5, gt=0, le=1, title="[G] Option delta for the premium stop (ATM 0.5)")
    stop_ttl: int = Field(3, ge=1, le=50, title="[G] Stop orders: cancel after this many bars")
    setup_c09: bool = Field(False, title="[S] Setup: strong, weak, failed break (C-09)")
    c09_strong_bf: float = Field(0.6, ge=0, le=1, title="[I] C-09 strong: smallest body share")
    c09_strong_atr: float = Field(1.2, gt=0, le=10, title="[I] C-09 strong: smallest range, ATR")
    c09_weak_ratio: float = Field(0.5, gt=0, le=1, title="[I] C-09 weak: largest range vs strong")
    c09_bars: int = Field(3, ge=1, le=20, title="[I] C-09: bars for the weak candle's break")
    c09_sl_opt: float = Field(7.0, gt=0, le=100, title="[S] C-09: largest stop, premium pts")
    near_atr: float = Field(0.5, ge=0, le=5, title="[I] Near a level / in the overlap: ATR band")
    setup_trap2: bool = Field(False, title="[S] Setup: double trap (T-09)")
    trap_bars: int = Field(20, ge=1, le=200, title="[G] Double trap: most bars between sweeps")
    eps_atr: float = Field(0.05, ge=0, le=5, title="[G] Sweep: wick beyond the level, ATR")
    setup_first: bool = Field(
        False, title="[S] Setup: first-candle breakout in compression (X-01 / X-02)"
    )
    first_until: str = Field("11:15", pattern=HHMM, title="[S] First-candle stop order valid until")
    trigger_pad_pts: float = Field(0.05, ge=0, le=10, title="First-candle trigger beyond it, pts")
    exit_unstructured: bool = Field(
        False, title="[S] Exit: unstructured candle while in profit (C-06), at the next open"
    )
    exit_stall: bool = Field(
        False, title="[I] Exit: inside bar / equal bodies / diamond while in profit (T-08)"
    )
    equal_body: float = Field(0.1, ge=0, le=1, title="[G] Stall: equal bodies within range share")
    ui: ScalpMapUi = Field(default_factory=ScalpMapUi)


def _minutes(hhmm: str) -> int:
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def core_params(params: ScalpMapParams, tf_min: int) -> Params:
    raw = params.model_dump(exclude={"ui", "fut_roll"})
    for k in TIME_FIELDS:
        raw[k] = _minutes(raw[k])
    return Params(tf_min=tf_min, **raw)


PLOTS = [
    PlotSpec(name="flow_color", kind="color", role="neutral", pane="overlay"),
    PlotSpec(name="tl_sup", kind="line", role="demand", pane="overlay"),
    PlotSpec(name="ch_top", kind="line", role="neutral", pane="overlay"),
    PlotSpec(name="tl_res", kind="line", role="supply", pane="overlay"),
    PlotSpec(name="ch_bot", kind="line", role="neutral", pane="overlay"),
    PlotSpec(name="trade_stop", kind="step", role="sell", pane="overlay"),
    PlotSpec(name="trade_floor", kind="step", role="buy", pane="overlay"),
    PlotSpec(name="atr", role="hidden"),
    PlotSpec(name="trend", role="hidden"),
    PlotSpec(name="range30", role="hidden"),
    PlotSpec(name="delta_z", role="hidden"),
    PlotSpec(name="vol_z", role="hidden"),
    PlotSpec(name="action", role="hidden"),
]


class ScalpMapEngine:
    id = "research.scalp_map"
    version = "2"  # 2: GTI switches (all off by default: version 1 output unchanged)
    default_timeframe = "3m"
    Params = ScalpMapParams
    plots = PLOTS
    warmup_bars = 50
    warmup_sessions = 60  # the daily zone ATR (GTI switches), as pine.ladder_zones
    uses_fut_flow = True  # runners load ticks-derived flow only for engines that ask

    def __init__(self, params: ScalpMapParams, ctx: "EngineContext") -> None:
        if params.z_min > params.z_len:
            raise ValueError("z_min <= z_len")
        if params.min_risk_pts > params.max_risk_pts:
            raise ValueError("min_risk_pts <= max_risk_pts")
        self.p, self.ctx = params, ctx
        self.tf_min = 375 if ctx.timeframe == "1d" else TF_MINUTES[ctx.timeframe]
        self.core = ScalpMap(core_params(params, self.tf_min))
        self.error: str | None = None

    # ---- bar in / out -----------------------------------------------------------------------
    def _subs(self, bar: Bar) -> tuple[Sub, ...]:
        if self.tf_min <= 1 or self.tf_min >= 375:
            return ()
        return tuple(
            Sub(m.bar_end_utc.isoformat(), bar_minutes_ist(m.bar_end_utc), m.open, m.high, m.low,
                m.close)
            for m in self.ctx.sub_bars(bar, "1m")
        )  # fmt: skip

    def _bar_in(self, bar: Bar) -> BarIn:
        pd = self.ctx.prior_day(bar)
        return BarIn(
            t=bar.bar_start_utc.isoformat(),
            end=bar.bar_end_utc.isoformat(),
            day=self.ctx.calendar.session_date(bar.bar_start_utc).isoformat(),
            start_min=bar_minutes_ist(bar.bar_start_utc),
            end_min=bar_minutes_ist(bar.bar_end_utc),
            o=bar.open,
            h=bar.high,
            lo=bar.low,
            c=bar.close,
            flow=self.ctx.flow(bar),
            prior=None if pd is None else (pd.high, pd.low, pd.close),
            subs=self._subs(bar),
        )

    def _trade(self, t: dict[str, Any]) -> TradeRecord:
        return TradeRecord(
            trade_id=f"{self.id}:{t['sig']}",
            engine_id=self.id,
            instrument_id=self.ctx.instrument.instrument_id,
            side="long" if t["side"] > 0 else "short",
            signal_bar_start=datetime.fromisoformat(t["sig"]),
            entry_time=datetime.fromisoformat(t["entry_t"]),
            entry_px=t["entry"],
            exit_time=datetime.fromisoformat(t["exit_t"]),
            exit_px=t["exit"],
            exit_reason=t["reason"],
            gross_pts=t["gross"],
            cost_pts=t["cost"],
            net_pts=t["net"],
            r_multiple=t["r"],
            mae_pts=t["mae"],
            mfe_pts=t["mfe"],
            bars_held=max(t["bars"], 1),
            execution_mode="conservative",
        )

    def _output(self, res: Out) -> EngineOutput:
        out = EngineOutput(plots=dict(res.plots))
        out.events = [Ev(kind, payload, "close") for kind, payload in res.events]
        out.overlay_ops = [
            OverlayElement(
                id=d["id"],
                ver=d["ver"],
                kind=d["kind"],
                t0=datetime.fromisoformat(d["t0"]),
                t1=datetime.fromisoformat(d["t1"]) if d["t1"] else None,
                p0=d["p0"],
                p1=d["p1"],
                style=d["style"],
                text=d["text"],
                meta=d["meta"],
            )
            for d in res.draws
        ]
        out.trades = [self._trade(t) for t in res.trades]
        return out

    # ---- Engine protocol --------------------------------------------------------------------
    def on_bar(self, bar: Bar) -> EngineOutput:
        if self.error is None:
            try:
                return self._output(self.core.step(self._bar_in(bar)))
            except Exception as e:  # noqa: BLE001  (see the module docstring)
                self.error = f"{type(e).__name__}: {e}"
        return EngineOutput(plots=dict.fromkeys(p.name for p in PLOTS))

    def on_provisional(self, bar: Bar) -> EngineOutput:
        return EngineOutput()

    def snapshot(self) -> dict[str, Any]:
        return {"v": SNAPSHOT_VERSION, "core": self.core.snapshot(), "error": self.error}

    def restore(self, snap: dict[str, Any]) -> None:
        if snap.get("v") != SNAPSHOT_VERSION:
            raise ValueError(f"unsupported scalp map snapshot version {snap.get('v')!r}")
        self.core.restore(snap["core"])
        self.error = snap["error"]

    def panel(self) -> dict[str, Any] | None:
        if self.error is not None:
            rows = [("Engine error (switched off)", self.error, "warn")]
        else:
            rows = self.core.panel()
        return {"rows": [{"label": a, "value": b, "role": r} for a, b, r in rows]}


register_engine(ScalpMapEngine, ready=True)

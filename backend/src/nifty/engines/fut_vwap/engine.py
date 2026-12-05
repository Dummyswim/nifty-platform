"""Engine `pine.fut_vwap` (C20, display only): session VWAP of the index weighted by NIFTY
futures volume minute by minute, and MVWAP = SMA of that VWAP.

Each 1m bar inside the chart bar adds its own hlc3 weighted by the same minute's futures volume
(`ctx.proxy_volume`; contract = the busiest stored NIFTY monthly future of the session). A minute
without futures volume is left out of the weighted sum; a session with no futures volume at all
falls back to TWAP, drawn as its own plot (`twap`) so it is never mistaken for a VWAP.
NVS keeps its own VWAP (whole chart bar weighted by the bar's futures volume); this engine does not
touch it.
"""

from typing import Any, Literal

from pydantic import Field

import nifty.engines.pinekit as pk
from nifty.contracts import Bar, EngineOutput, EngineParams, PlotSpec, UiParams
from nifty.engines.base import register_engine
from nifty.engines.context import EngineContext

NaN = pk.NaN
SESSION_OPEN_MIN, SESSION_CLOSE_MIN = 9 * 60 + 15, 15 * 60 + 30


class FutVwapUi(UiParams):
    show_vwap: bool = Field(default=True, title="Show VWAP (or TWAP fallback)")
    show_mvwap: bool = Field(default=True, title="Show MVWAP")
    show_panel: bool = Field(default=False, title="Show VWAP table")


class FutVwapParams(EngineParams):
    mvwap_len: int = Field(50, ge=1, title="MVWAP length (bars)")
    # which NIFTY future weights a session (nifty.db.fut_volume): volume = switch to next month
    # once it traded more the previous session; nearest = nearest expiry (as NVS)
    fut_roll: Literal["volume", "nearest"] = Field("volume", title="Futures roll rule")
    ui: FutVwapUi = Field(default_factory=FutVwapUi)


class FutVwap:
    id = "pine.fut_vwap"
    version = "1"
    default_timeframe = "5m"
    Params = FutVwapParams
    plots = [
        PlotSpec(name="vwap", kind="step", role="vwap", pane="overlay"),
        PlotSpec(name="twap", kind="step", role="neutral", pane="overlay"),
        PlotSpec(name="mvwap", kind="line", role="info", pane="overlay"),
    ]
    warmup_bars = 50

    def __init__(self, params: FutVwapParams, ctx: EngineContext) -> None:
        self.p, self.ctx = params, ctx
        self.vw = pk.SessionVwap()
        self.sma = pk.Sma(params.mvwap_len)
        self.session: str | None = None
        self.mv = NaN

    def _minutes(self, bar: Bar) -> list[Bar]:
        if self.ctx.timeframe == "1m":
            return [bar]
        return self.ctx.sub_bars(bar, "1m")

    def _step(self, bar: Bar) -> EngineOutput:
        start = pk.bar_minutes_ist(bar.bar_start_utc)
        if not SESSION_OPEN_MIN <= start < SESSION_CLOSE_MIN:
            return EngineOutput(plots={"vwap": NaN, "twap": NaN, "mvwap": NaN})
        sdate = self.ctx.calendar.session_date(bar.bar_start_utc).isoformat()
        if sdate != self.session:
            self.session = sdate
            self.vw.reset()
        mins = self._minutes(bar) or [bar]  # chart-tf input (no aux buffer): the bar itself
        for m in mins:
            self.vw.add((m.high + m.low + m.close) / 3, self.ctx.proxy_volume(m))
        v = self.vw.value
        self.mv = self.sma.update(v)
        w = self.vw.weighted
        return EngineOutput(
            plots={"vwap": v if w else NaN, "twap": NaN if w else v, "mvwap": self.mv}
        )

    # ---- Engine protocol ----------------------------------------------------------------------
    def on_bar(self, bar: Bar) -> EngineOutput:
        return self._step(bar)

    def on_provisional(self, bar: Bar) -> EngineOutput:
        tmp = FutVwap(self.p, self.ctx)
        tmp.restore(self.snapshot())
        return EngineOutput(plots=tmp._step(bar).plots)

    def snapshot(self) -> dict[str, Any]:
        return {"vw": self.vw.state(), "sma": self.sma.state(), "session": self.session,
                "mv": pk.enc([self.mv])[0]}  # fmt: skip

    def restore(self, snap: dict[str, Any]) -> None:
        self.vw.load(snap["vw"])
        self.sma.load(snap["sma"])
        self.session = snap["session"]
        self.mv = pk.dec([snap["mv"]])[0]

    def panel(self) -> dict[str, Any] | None:
        if self.session is None:
            return None
        vw = self.vw
        if vw.weighted:
            anchor = "VWAP (NIFTY fut vol, per minute)"
            role = "info"
        else:
            anchor, role = "TWAP (no futures volume today)", "warn"
        miss = f"{vw.miss} / {vw.n}" if vw.weighted else "n/a"
        rows = [
            ("Anchor", anchor, role),
            ("VWAP / TWAP", "n/a" if vw.n == 0 else f"{vw.value:.2f}", "neutral"),
            (f"MVWAP ({self.p.mvwap_len})", "n/a" if self.mv != self.mv else f"{self.mv:.2f}",
             "neutral"),
            ("Minutes without fut vol", miss, "neutral"),
        ]  # fmt: skip
        return {"rows": [{"label": a, "value": b, "role": c} for a, b, c in rows]}


register_engine(FutVwap, ready=True)

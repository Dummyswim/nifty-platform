"""Engine `research.ghost_map` (step 1a, the map; GHOST_MAP_BUILD_BRIEF.md): the GTI rules as one
chart: market state, readings, patterns and gap trendlines (docs/engines/ghost-map.md). Nothing in
it has a tested edge; every threshold is PROVISIONAL. Trades come in step 1b.

Live safety: the first exception switches the engine off (plots NaN) and shows it on the panel,
so a bug cannot stop the collector.
"""

from typing import Any

import nifty.engines.pinekit as pk
from nifty.contracts import Bar, EngineOutput, Ev, OverlayElement, PlotSpec
from nifty.engines.base import register_engine
from nifty.engines.context import EngineContext
from nifty.engines.ghost_map.core import PLOTS, BarIn, Draw, GhostCore
from nifty.engines.ghost_map.params import GhostParams
from nifty.engines.pinekit.session import bucket_start

NaN = pk.NaN
C07 = {  # C-07 classes with his claimed odds (claims to test, not priors)
    "struct_sr": "at its zone (~0.78 claim)",
    "opp_colour": "against its colour (~0.50)",
    "hammer_top": "hammer at supply (~0.33)",
    "with_colour": "with its colour (~0.25)",
}


def _fmt(x: float, nd: int = 1) -> str:
    return "n/a" if x != x else f"{x:.{nd}f}"


class GhostMap:
    id = "research.ghost_map"
    version = "1"
    default_timeframe = "3m"
    Params = GhostParams
    plots = [
        PlotSpec(name="gm_color", kind="color", role="neutral", pane="overlay"),
        PlotSpec(name="phase", role="hidden"),
        PlotSpec(name="score", role="hidden"),
        PlotSpec(name="bias", role="hidden"),
        PlotSpec(name="golden", role="hidden"),
    ]
    warmup_bars = 50
    warmup_sessions = 60  # the daily and weekly zone ATRs, as pine.ladder_zones
    uses_fut_flow = True

    def __init__(self, params: GhostParams, ctx: EngineContext) -> None:
        self.p, self.ctx = params, ctx
        self.core = GhostCore(params)
        self.error: str | None = None

    def _flow(self, bar: Bar) -> tuple[float, float] | None:
        """(buy, sell) futures volume: signed ticks, or 1m bars (a minute's futures volume goes to
        the side its index 1m bar closed on; a flat minute is split), as pine.zone_reader."""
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

    def _bar_in(self, bar: Bar) -> BarIn:
        cal = self.ctx.calendar
        d = cal.session_date(bar.bar_start_utc)
        return BarIn(
            t=bar.bar_start_utc, t_end=bar.bar_end_utc, day=d.isoformat(),
            sess_end=cal.session_bounds(d)[1],
            bucket4h=bucket_start("4h", bar.bar_start_utc, cal).isoformat(),
            o=bar.open, h=bar.high, lo=bar.low, c=bar.close, flow=self._flow(bar),
            vol=self.ctx.proxy_volume(bar),
        )  # fmt: skip

    @staticmethod
    def _overlay(d: Draw) -> OverlayElement:
        style: dict[str, Any] = {"role": d.role}
        if d.dashed:
            style |= {"dashed": True, "width": 1}
        return OverlayElement(id=d.id, kind=d.kind, t0=d.t0, t1=d.t1, p0=d.p0, p1=d.p1,  # type: ignore[arg-type]
                              text=d.text, style=style, meta={"rule": d.rule} | d.meta)  # fmt: skip

    def _step(self, bar: Bar) -> EngineOutput:
        o = self.core.step(self._bar_in(bar))
        return EngineOutput(
            plots=o.plots,
            overlay_ops=[self._overlay(d) for d in o.draws],
            events=[Ev(k, v, "close") for k, v in o.events],
        )

    # ---- Engine protocol --------------------------------------------------------------------
    def on_bar(self, bar: Bar) -> EngineOutput:
        if self.error is None:
            try:
                return self._step(bar)
            except Exception as e:  # noqa: BLE001  (see the module docstring)
                self.error = f"{type(e).__name__}: {e}"
        return EngineOutput(plots=dict.fromkeys(PLOTS, NaN))

    def on_provisional(self, bar: Bar) -> EngineOutput:
        return EngineOutput()

    def snapshot(self) -> dict[str, Any]:
        return {"core": self.core.state(), "error": self.error}

    def restore(self, snap: dict[str, Any]) -> None:
        self.core.load(snap["core"])
        self.error = snap["error"]

    def panel(self) -> dict[str, Any] | None:
        if self.error is not None:
            return {"rows": [{"label": "Engine error (switched off)", "value": self.error,
                              "role": "warn"}]}  # fmt: skip
        c, lt, p = self.core, self.core.last, self.p
        if not lt:
            return {"rows": [{"label": "Ghost Map", "value": "no bars yet", "role": "neutral"}]}
        rows: list[tuple[str, str, str]] = []
        if lt["atr_d"] != lt["atr_d"]:
            rows.append(("Zones", f"warming up ({lt['atr_n']}/{p.d_atr_len} sessions)", "warn"))
        comp = c.comp or {}
        ctext = (f"{comp['type']} ({comp['pair']})" if comp.get("on")
                 else "overlap, price away" if comp.get("type") else "none")  # fmt: skip
        gside = {1: "above", -1: "below", 0: "at"}[lt["side"]]
        rows += [
            ("Phase", lt["phase"], "info"),
            ("Day type", lt["dtype"], "neutral"),
            ("Compression (today)", ctext, "neutral"),
            ("Accumulation gap (daily ATR)", _fmt(lt["acc_gap"], 2), "neutral"),
            ("Zone timeframes", " ".join(lt["sets"]) or "none yet", "neutral"),
            ("Golden line", "n/a (first week)" if lt["golden"] != lt["golden"]
             else f"{lt['golden']:.1f} ({p.golden_src}); price {gside}; "
                  f"magnet {_fmt(lt['magnet'], 2)}", "neutral"),
            ("Structure", {1: "up (HH, HL)", -1: "down (LL, LH)", 0: "none"}[lt["structure"]],
             "neutral"),
            ("Last bar", f"read {lt['read']:+d}, {C07[lt['cls']]}"
             + (", unstructured" if lt["unstructured"] else ""), "neutral"),
            ("Colour source", "price proxy (no ticks)" if lt["proxy"] else "futures ticks",
             "neutral"),
        ]  # fmt: skip
        if "pattern" in lt:
            rows.append(("Last pattern", str(lt["pattern"][0]), "neutral"))
        if "gap" in lt:
            k, d, n = lt["gap"]
            rows.append(("Gaps", f"last: {k} {'up' if d > 0 else 'down'}"
                         + (f" #{n}" if n is not None else ""), "neutral"))  # fmt: skip
        rows.append(("Rules", "PROVISIONAL: no tested edge; trades come in step 1b", "warn"))
        return {"rows": [{"label": a, "value": b, "role": r} for a, b, r in rows]}


register_engine(GhostMap, ready=True)

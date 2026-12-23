"""Engine `research.ghost_map` (GHOST_MAP_BUILD_BRIEF.md): the GTI rules as one chart: market
state, readings, patterns and gap trendlines (step 1a), and named setups traded under his day rules
with a confirmation score and no-trade reasons (step 1b; docs/engines/ghost-map.md). Nothing in it
has a tested edge; every threshold is PROVISIONAL.

Live safety: the first exception switches the engine off (plots NaN) and shows it on the panel,
so a bug cannot stop the collector.
"""

from datetime import UTC, datetime, time
from typing import Any

import nifty.engines.pinekit as pk
from nifty.contracts import (
    TF_MINUTES,
    Bar,
    EngineOutput,
    Ev,
    OverlayElement,
    PlotSpec,
    TradeRecord,
)
from nifty.engines.base import register_engine
from nifty.engines.context import EngineContext
from nifty.engines.ghost_map.core import PLOTS, BarIn, Draw, GhostCore
from nifty.engines.ghost_map.params import GhostParams
from nifty.engines.ghost_map.risk import Sub
from nifty.engines.pinekit.session import bucket_start
from nifty.timeutil import IST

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
    version = "6"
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

    @staticmethod
    def needs_fut_oi(params: Any) -> bool:
        """Phase 3: load futures OI / ATM IV (batch runs) only when a switch uses them."""
        p = params if isinstance(params, GhostParams) else GhostParams.model_validate(params)
        return p.oi_score or p.use_t10 or p.use_t11 or p.use_s07

    @staticmethod
    def needs_stocks(params: Any) -> bool:
        """Phase 3 step 2: load heavyweight stock minutes (batch runs) only for X-10."""
        p = params if isinstance(params, GhostParams) else GhostParams.model_validate(params)
        return p.use_x10

    @staticmethod
    def needs_stock_flow(params: Any) -> bool:
        """True: every minute's heavyweight flow; False: only the last session's, for the panel."""
        p = params if isinstance(params, GhostParams) else GhostParams.model_validate(params)
        return p.stock_score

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

    def _subs(self, bar: Bar) -> tuple[Sub, ...]:
        if self.ctx.timeframe == "1m":
            return ()
        return tuple(Sub(m.bar_end_utc, m.open, m.high, m.low, m.close)
                     for m in self.ctx.sub_bars(bar, "1m"))  # fmt: skip

    def _bar_in(self, bar: Bar) -> BarIn:
        cal = self.ctx.calendar
        d = cal.session_date(bar.bar_start_utc)
        midnight = datetime.combine(d, time(0), tzinfo=IST).astimezone(UTC)
        return BarIn(
            t=bar.bar_start_utc, t_end=bar.bar_end_utc, day=d.isoformat(),
            sess_end=cal.session_bounds(d)[1],
            bucket4h=bucket_start("4h", bar.bar_start_utc, cal).isoformat(),
            o=bar.open, h=bar.high, lo=bar.low, c=bar.close, flow=self._flow(bar),
            vol=self.ctx.proxy_volume(bar), subs=self._subs(bar), midnight=midnight,
            tf_min=1440 if self.ctx.timeframe == "1d" else TF_MINUTES[self.ctx.timeframe],
            oi=self.ctx.oi(bar), atm_iv=self.ctx.atm_iv(bar), stocks=self.ctx.stocks_ohlc(bar),
            stock_flow=self.ctx.stock_flow(bar, self.p.stock_win),
        )  # fmt: skip

    @staticmethod
    def _overlay(d: Draw) -> OverlayElement:
        style: dict[str, Any] = {"role": d.role}
        if d.dashed:
            style |= {"dashed": True, "width": 1}
        return OverlayElement(id=d.id, kind=d.kind, t0=d.t0, t1=d.t1, p0=d.p0, p1=d.p1,  # type: ignore[arg-type]
                              text=d.text, style=style, meta={"rule": d.rule} | d.meta)  # fmt: skip

    def _trade(self, t: dict[str, Any]) -> TradeRecord:
        return TradeRecord(
            trade_id=f"{self.id}:{t['sig']}", engine_id=self.id,
            instrument_id=self.ctx.instrument.instrument_id,
            side="long" if t["d"] > 0 else "short",
            signal_bar_start=datetime.fromisoformat(t["sig"]), entry_time=t["entry_t"],
            entry_px=t["entry"], exit_time=t["exit_t"], exit_px=t["exit"],
            exit_reason=t["reason"], gross_pts=t["gross"], cost_pts=t["cost"],
            net_pts=t["net"], r_multiple=t["net"] / t["risk"] if t["risk"] > 0 else None,
            mae_pts=t["mae"], mfe_pts=t["mfe"], bars_held=max(t["bars"], 1),
            execution_mode="conservative",
            flags=[f"setup={t['setup']}", f"proxy={int(t['proxy'])}", f"score={t['score']}",
                   f"risk_pts={t['risk']:.2f}"],
        )  # fmt: skip

    def _step(self, bar: Bar) -> EngineOutput:
        o = self.core.step(self._bar_in(bar))
        return EngineOutput(
            plots=o.plots,
            overlay_ops=[self._overlay(d) for d in o.draws],
            events=[Ev(k, v, "close") for k, v in o.events],
            trades=[self._trade(t) for t in o.trades],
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
        if p.bb_phase or p.bb_score:
            rows.append(("Bollinger (15m)", lt.get("bb15") or "neither squeeze nor flat",
                         "neutral"))  # fmt: skip
        if p.vp_comp or p.show_profile or p.use_s09 or p.use_ir02 or p.mixed_full:
            vp = lt.get("vp")
            rows.append(("Value area (yesterday)", "n/a (no futures volume)" if vp is None
                         else f"VAL {vp['val']:,.0f} / POC {vp['poc']:,.0f} / VAH "
                              f"{vp['vah']:,.0f}" + (", tight" if vp["tight"] else ""),
                         "neutral"))  # fmt: skip
        if p.oi_score or p.use_t10 or p.use_t11:
            oi, od = lt.get("oi", [None, 0])
            rows.append((f"Futures OI ({p.oi_bars} bars)",
                         "n/a (no futures ticks)" if oi is None else f"{oi:,.0f}, "
                         + {1: "long build-up", -1: "short build-up", 0: "no build-up"}[od],
                         "neutral"))  # fmt: skip
        if p.use_s07:
            iv, tight, n = lt.get("iv", [None, None, 0])
            rows.append(("ATM IV (open, percentile)", "n/a (chart above 15m)"
                         if self.ctx.timeframe == "1d" or TF_MINUTES[self.ctx.timeframe] > 15
                         else "n/a (no option ticks)" if iv is None
                         else f"{iv:.1f}, " + (f"rank n/a ({n}/{p.iv_min} sessions)"
                                               if tight is None else "low: breakout day if quiet"
                                               if tight else "not low"), "neutral"))  # fmt: skip
        if p.use_x10:
            hw, lean = lt.get("x10", [None, False])
            rows.append(("Heavyweights at weekly resistance", "n/a (no stock data)" if hw is None
                         else (", ".join(hw) or "none") + ("; X-10 lean on" if lean else ""),
                         "neutral"))  # fmt: skip
        rows.append((f"Heavyweight orders ({p.stock_win} min)",
                     lt.get("stocks") or "n/a (no stock ticks)", "neutral"))  # fmt: skip
        if p.cal_on:
            bias, note = lt.get("moon", [0, None])
            rows.append(("Moon (computed)", f"bias {bias:+d}" + (f" ({note})" if note else "")
                         + ", tie-break only", "neutral"))  # fmt: skip
        if c.p2_flow:
            net, bias = lt.get("bub", [0, 0])
            rows.append(("Bubbles (session net)", f"{net:+d}, bias "
                         + {1: "buyers", -1: "sellers", 0: "none"}[bias], "neutral"))  # fmt: skip
        bk = c.book
        side = {1: "long", -1: "short", 0: "no side yet"}[bk.side]
        rows.append(("Today", f"{bk.trades} / {p.max_trades} trades, {side}"
                     + (", locked (big win)" if bk.locked else ""), "neutral"))  # fmt: skip
        if bk.pos is not None:
            ps = bk.pos
            pos = (f"{ps['setup']} {'long' if ps['d'] > 0 else 'short'} from {ps['entry']:,.2f},"
                   f" stop {ps['stop']:,.2f}, target {ps['target']:,.2f}")  # fmt: skip
        elif bk.pending:
            pos = "order waiting: " + ", ".join(o["setup"] for o in bk.pending)
        else:
            pos = "flat"
        rows += [("Position", pos, "info"), ("Last signal", lt.get("signal", "none"), "neutral")]
        if "no_trade" in lt:
            rows.append(("Last no-trade", lt["no_trade"], "neutral"))
        rows.append(("Rules", "PROVISIONAL: no tested edge; GTI day rules by default", "warn"))
        return {"rows": [{"label": a, "value": b, "role": r} for a, b, r in rows]}


register_engine(GhostMap, ready=True)

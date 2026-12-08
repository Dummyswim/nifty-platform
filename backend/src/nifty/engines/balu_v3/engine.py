"""Engine `research.balu_v3` (phase 1): liquidity sweep-and-reclaim at a Balu zone.

Runs Balu v2.2 (`pine.balu_zone`, unchanged) inside for its zones, and adds:
1. levels: yesterday's high/low from the first bar, opening-range high/low once the range is done,
   each with a lifecycle (levels.py) drawn as dotted lines;
2. sweep: a FRESH level traded through and closed back on its side on one bar, while that bar
   overlaps a live Balu zone of the matching side (demand under a swept low, supply over a swept
   high), using the zones as they stood BEFORE the bar;
3. confirm: the NEXT bar closes in the turn's direction (bullish: green, above the sweep bar's
   close, low above the wick; mirrored);
4. plan: stop = wick -/+ `stop_buf_pts`, target = the nearest level beyond the confirm close
   (fresh ones by default), kept only if (reward - cost) / risk >= `min_rr`.
A kept plan is a `signal` event (side BUY = buy CE, SELL = buy PE; entry at the next bar's open).
Every sweep that does not end as a signal is an `alert` with kind `no_trade` and a plain reason."""

import math
from datetime import datetime
from typing import Any

from nifty.contracts import TF_MINUTES, Bar, EngineOutput, Ev, OverlayElement, PlotSpec
from nifty.engines.balu.engine import BaluZoneEngine
from nifty.engines.balu.params import session_minutes
from nifty.engines.balu.session import or_bars
from nifty.engines.balu_v3.levels import EXPIRED, FRESH, NAMES, RECLAIMED, SWEPT, Level, step
from nifty.engines.balu_v3.params import BaluV3Params
from nifty.engines.base import register_engine
from nifty.engines.context import EngineContext
from nifty.engines.pinekit import bar_minutes_ist

SNAPSHOT_VERSION = 1
LEVEL_PLOTS = ("pdh", "pdl", "orh", "orl")
# line look per lifecycle state: (role, alpha)
LOOK = {
    FRESH: ("info", 0.9),
    SWEPT: ("warn", 0.55),
    RECLAIMED: ("neutral", 0.7),
    EXPIRED: ("neutral", 0.3),
}


def _f(x: float) -> str:
    return f"{x:,.0f}"


class BaluV3Engine:
    id = "research.balu_v3"
    version = "1"
    default_timeframe = "5m"
    Params = BaluV3Params
    plots = [PlotSpec(name=n, role="hidden", pane="overlay") for n in LEVEL_PLOTS]
    warmup_bars = BaluZoneEngine.warmup_bars

    def __init__(self, params: BaluV3Params, ctx: EngineContext) -> None:
        self.p, self.ctx = params, ctx
        self.inner = BaluZoneEngine(params.balu(), ctx)
        self.tf_min = 375.0 if ctx.timeframe == "1d" else float(TF_MINUTES[ctx.timeframe])
        self.levels: list[Level] = []
        self.day: str | None = None
        self.last_end: datetime | None = None
        self.pending: dict[str, Any] | None = None  # a sweep waiting for its confirm bar

    # ---- helpers --------------------------------------------------------------------------
    def _line(self, lv: Level, t1: datetime | None = None) -> OverlayElement:
        role, alpha = LOOK[lv.state]
        return OverlayElement(
            id=f"lv:{lv.day}:{lv.name}", ver=lv.ver, kind="hline", t0=lv.t0, t1=t1, p0=lv.px,
            style={"role": role, "dotted": True, "alpha": alpha, "width": 1},
            text=lv.name if lv.state == FRESH else f"{lv.name} {lv.state}",
            meta={"level": lv.name, "state": lv.state, "price": lv.px},
        )  # fmt: skip

    def _zone_hit(self, demand: bool, zones: list[tuple[float, float, bool]], bar: Bar) -> bool:
        return any(d == demand and bar.low <= top and bar.high >= bot for top, bot, d in zones)

    def _no_trade(self, out: EngineOutput, pend: dict[str, Any], reason: str) -> None:
        t0 = datetime.fromisoformat(pend["t"])
        long = pend["long"]
        out.events.append(Ev("alert", {
            "kind": "no_trade", "name": "NO TRADE", "reason": reason, "level": pend["level"],
            "side": "BUY" if long else "SELL", "sweep_bar": pend["t"],
        }, "close"))  # fmt: skip
        out.overlay_ops.append(OverlayElement(
            id=f"v3n:{pend['t']}", kind="marker", t0=t0, p0=pend["wick"],
            style={"role": "neutral"}, text="NO TRADE", meta={"reason": reason},
        ))  # fmt: skip

    # ---- bar loop -------------------------------------------------------------------------
    def on_bar(self, bar: Bar) -> EngineOutput:
        out = EngineOutput()
        book: Any = self.inner.slots["zones"]
        zones = [
            (z.top, z.bot, z.is_demand)
            for z in book.zones
            if not z.mitigated and (self.p.allow_projected_zones or not z.is_projected)
        ]  # the zones known before this bar
        inner = self.inner.on_bar(bar)
        out.overlay_ops += [o for o in inner.overlay_ops if o.kind == "zone"]
        lo, hi = session_minutes(self.p.session_str)
        if not lo <= bar_minutes_ist(bar.bar_start_utc) < hi:
            self._plots(out)
            return out
        day = self.ctx.calendar.session_date(bar.bar_start_utc).isoformat()
        if day != self.day:
            self._new_session(out, bar, day)

        if self.pending is not None:
            self._confirm(out, bar)
        sweeps: list[Level] = []
        for lv in self.levels:
            changed, sweep = step(lv, bar.high, bar.low, bar.close)
            if changed:
                lv.ver += 1
                out.overlay_ops.append(self._line(lv))
            if sweep:
                sweeps.append(lv)
        if sweeps:
            self._arm(out, bar, sweeps, zones)

        core: Any = self.inner.slots["core"]
        core = core.s
        if core.day_len == or_bars(self.p, self.tf_min) and not any(
            lv.name == "ORH" for lv in self.levels
        ):
            for name, px in (("ORH", core.or_high), ("ORL", core.or_low)):
                lv = Level(name, px, day, bar.bar_end_utc, bar.close > px)
                self.levels.append(lv)
                out.overlay_ops.append(self._line(lv))
        self.last_end = bar.bar_end_utc
        self._plots(out)
        return out

    def _new_session(self, out: EngineOutput, bar: Bar, day: str) -> None:
        if self.pending is not None:
            self._no_trade(out, self.pending, "The day ended before the next candle could confirm.")
            self.pending = None
        for lv in self.levels:
            lv.state, lv.ver = EXPIRED, lv.ver + 1
            out.overlay_ops.append(self._line(lv, self.last_end))
        self.levels, self.day = [], day
        pd = self.ctx.prior_day(bar)
        if pd is not None:
            for name, px in (("PDH", pd.high), ("PDL", pd.low)):
                lv = Level(name, px, day, bar.bar_start_utc, bar.open > px)
                self.levels.append(lv)
                out.overlay_ops.append(self._line(lv))

    def _arm(
        self,
        out: EngineOutput,
        bar: Bar,
        sweeps: list[Level],
        zones: list[tuple[float, float, bool]],
    ) -> None:
        longs = [lv for lv in sweeps if lv.above]  # swept from above: a low taken, closed back up
        shorts = [lv for lv in sweeps if not lv.above]
        t = bar.bar_start_utc.isoformat()
        for group, long in ((longs, True), (shorts, False)):
            if not group:
                continue
            lv = min(group, key=lambda x: x.px) if long else max(group, key=lambda x: x.px)
            pend = {"t": t, "long": long, "level": lv.name, "level_px": lv.px,
                    "wick": bar.low if long else bar.high, "close": bar.close}  # fmt: skip
            if longs and shorts:
                self._no_trade(
                    out, pend, "The candle swept levels on both sides: no clear direction."
                )
            elif not self._zone_hit(long, zones, bar):
                where = "demand (buy) zone" if long else "supply (sell) zone"
                self._no_trade(out, pend, f"{lv.name} was swept away from any Balu {where}.")
            else:
                self.pending = pend

    def _confirm(self, out: EngineOutput, bar: Bar) -> None:
        pend, self.pending = self.pending, None
        assert pend is not None
        long, s = pend["long"], 1.0 if pend["long"] else -1.0
        held = bar.low > pend["wick"] if long else bar.high < pend["wick"]
        turned = s * (bar.close - bar.open) > 0 and s * (bar.close - pend["close"]) > 0
        if not (held and turned):
            self._no_trade(out, pend, "The next candle did not confirm the turn.")
            return
        entry = bar.close
        stop = pend["wick"] - s * self.p.stop_buf_pts
        risk = s * (entry - stop)
        ok_states = (FRESH,) if self.p.target_fresh_only else (FRESH, SWEPT, RECLAIMED)
        beyond = [
            lv for lv in self.levels
            if lv.state in ok_states and lv.name != pend["level"] and s * (lv.px - entry) > 0
        ]  # fmt: skip
        if not beyond:
            self._no_trade(out, pend, "No untouched level left to aim for in that direction.")
            return
        tgt = min(beyond, key=lambda lv: s * (lv.px - entry))
        reward = s * (tgt.px - entry)
        rr = (reward - self.p.cost_pts) / risk if risk > 0 else -math.inf
        if rr < self.p.min_rr:
            self._no_trade(out, pend, (
                f"Target too close: {reward:.0f} points to {tgt.name} for {risk:.0f} points of "
                f"risk is {rr:.1f}R after the {self.p.cost_pts:g}-point cost "
                f"(needs {self.p.min_rr:g}R)."
            ))  # fmt: skip
            return
        opt = "CE" if long else "PE"
        why = (f"Nifty took out {NAMES[pend['level']]} ({_f(pend['level_px'])}) at a Balu "
               f"{'demand' if long else 'supply'} zone, closed back and the next candle "
               "confirmed.")  # fmt: skip
        out.events.append(Ev("signal", {
            "side": "BUY" if long else "SELL", "option": opt, "close": entry, "stop": stop,
            "target": tgt.px, "target_level": tgt.name, "risk_pts": risk, "reward_pts": reward,
            "rr_after_cost": rr, "level": pend["level"], "sweep_bar": pend["t"], "why": why,
            "text": f"Buy {opt}: stop {_f(stop)}, target {_f(tgt.px)} ({tgt.name}), "
                    f"{rr:.1f}R after cost",
        }, "close"))  # fmt: skip
        out.overlay_ops.append(OverlayElement(
            id=f"v3s:{pend['t']}", kind="marker", t0=datetime.fromisoformat(pend["t"]),
            p0=pend["wick"], style={"role": "buy" if long else "sell"}, text=f"⚡ Buy {opt}",
            meta={"stop": stop, "target": tgt.px, "rr_after_cost": rr},
        ))  # fmt: skip

    def _plots(self, out: EngineOutput) -> None:
        by = {lv.name.lower(): lv.px for lv in self.levels}
        out.plots.update({n: by.get(n) for n in LEVEL_PLOTS})

    # ---- contract -------------------------------------------------------------------------
    def on_provisional(self, bar: Bar) -> EngineOutput:
        return EngineOutput()

    def snapshot(self) -> dict[str, Any]:
        return {
            "v": SNAPSHOT_VERSION, "inner": self.inner.snapshot(),
            "levels": [lv.to_json() for lv in self.levels], "day": self.day,
            "last_end": self.last_end.isoformat() if self.last_end else None,
            "pending": self.pending,
        }  # fmt: skip

    def restore(self, snap: dict[str, Any]) -> None:
        if snap.get("v") != SNAPSHOT_VERSION:
            raise ValueError(f"unsupported balu v3 snapshot version {snap.get('v')!r}")
        self.inner.restore(snap["inner"])
        self.levels = [Level.from_json(d) for d in snap["levels"]]
        self.day = snap["day"]
        self.last_end = datetime.fromisoformat(snap["last_end"]) if snap["last_end"] else None
        self.pending = snap["pending"]

    def panel(self) -> dict[str, Any] | None:
        return None


register_engine(BaluV3Engine, ready=True)

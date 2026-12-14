"""Engine `pine.ladder_zones`: zone ladder (D, optional 4H / W), Daily POC and Weekly POC lines.

Zone-timeframe bars are built from the chart bars (every intraday chart timeframe divides the
09:15 / 13:15 4H buckets). A ladder is fixed at the first chart bar of its zone bar: anchor = that
bar's open, ATR from completed zone bars only, so nothing after the open can change it.

Daily POC = the previous session's (H+L+C)/3. Weekly POC = this week's open (the vendor's gold
line sits on it on both dated weeks, `docs/engines/ladder.md`); the previous week's (H+L+C)/3 is
kept as a second, grey line.
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

import nifty.engines.pinekit as pk
from nifty.contracts import Bar, EngineOutput, Ev, OverlayElement, PlotSpec
from nifty.engines.base import register_engine
from nifty.engines.context import EngineContext
from nifty.engines.ladder.params import LadderParams
from nifty.engines.ladder.zones import LABEL, ZONES, ZoneAtr, pivot, zone_ladder
from nifty.engines.pinekit.session import bucket_start

TAG = {"1d": "D", "4h": "4H", "1w": "W"}


@dataclass
class _Zbar:
    """One zone timeframe: the forming zone bar, its ATR over completed bars and today's ladder."""

    tf: str
    atr: ZoneAtr
    slope: float
    key: str | None = None
    start: str | None = None
    o: float = pk.NaN
    h: float = pk.NaN
    lo: float = pk.NaN
    c: float = pk.NaN
    prev_pivot: float = pk.NaN
    zones: dict[str, tuple[float, float]] | None = None
    sigma: float = pk.NaN
    touch: dict[str, list[Any]] = field(default_factory=dict)  # zone -> [inside, touches, beyond]
    whole: bool = True  # False for a week the run entered after its open

    def state(self) -> dict[str, Any]:
        e = pk.enc
        return {
            "key": self.key, "start": self.start, "ohlc": e([self.o, self.h, self.lo, self.c]),
            "pp": e([self.prev_pivot])[0], "sigma": e([self.sigma])[0], "whole": self.whole,
            "zones": None if self.zones is None else {k: list(v) for k, v in self.zones.items()},
            "touch": {k: list(v) for k, v in self.touch.items()}, "atr": self.atr.state(),
        }  # fmt: skip

    def load(self, st: dict[str, Any]) -> None:
        self.key, self.start = st["key"], st["start"]
        self.o, self.h, self.lo, self.c = pk.dec(st["ohlc"])
        self.prev_pivot, self.sigma = pk.dec([st["pp"]])[0], pk.dec([st["sigma"]])[0]
        self.whole = st["whole"]
        z = st["zones"]
        self.zones = None if z is None else {k: (v[0], v[1]) for k, v in z.items()}
        self.touch = {k: list(v) for k, v in st["touch"].items()}
        self.atr.load(st["atr"])


class LadderZones:
    id = "pine.ladder_zones"
    version = "2"  # 2: Weekly POC = the week's open; no weekly line from a week entered midway
    default_timeframe = "3m"
    Params = LadderParams
    plots = [
        PlotSpec(name="daily_pivot", kind="step", role="info", pane="overlay"),  # Daily POC
        PlotSpec(name="weekly_open", kind="step", role="warn", pane="overlay"),  # Weekly POC (gold)
        PlotSpec(name="weekly_pivot", kind="step", role="neutral", pane="overlay"),
    ]
    warmup_bars = 0  # warm-up is counted in sessions (ATR of completed daily bars)
    warmup_sessions = 60  # live replay: RMA(20) from 60 sessions is within ~3 pts of full history

    def __init__(self, params: LadderParams, ctx: EngineContext) -> None:
        self.p, self.ctx = params, ctx
        m = params.atr_method
        self.z = {
            "1d": _Zbar("1d", ZoneAtr(params.d_atr_len, m), params.d_slope),
            "4h": _Zbar("4h", ZoneAtr(params.h4_atr_len, m), params.h4_slope),
            "1w": _Zbar("1w", ZoneAtr(params.w_atr_len, m), params.w_slope),
        }
        self.drawn = {"1d": True, "4h": params.ladder_4h, "1w": params.ladder_weekly}

    # ---- zone-timeframe buckets ---------------------------------------------------------------
    def _key(self, tf: str, t: datetime) -> str:
        cal = self.ctx.calendar
        if tf == "4h":
            return bucket_start("4h", t, cal).isoformat()
        d = cal.session_date(t)
        if tf == "1w":
            y, w, _ = d.isocalendar()
            return f"{y}-W{w:02d}"
        return d.isoformat()

    def _end(self, tf: str, t: datetime) -> datetime:
        cal = self.ctx.calendar
        d = cal.session_date(t)
        close = cal.session_bounds(d)[1]
        if tf == "4h":
            return min(bucket_start("4h", t, cal) + timedelta(hours=4), close)
        if tf == "1w":
            wk, nxt = d.isocalendar()[:2], d + timedelta(days=1)
            while nxt.isocalendar()[:2] == wk:
                if cal.is_session_day(nxt):
                    d = nxt
                nxt += timedelta(days=1)
            return cal.session_bounds(d)[1]
        return close

    def _opens_week(self, bar: Bar) -> bool:
        """The session's first bar, with no earlier session day in the same ISO week."""
        cal = self.ctx.calendar
        d = cal.session_date(bar.bar_start_utc)
        if bar.bar_start_utc != cal.session_bounds(d)[0]:
            return False
        wk, prev = d.isocalendar()[:2], d - timedelta(days=1)
        while prev.isocalendar()[:2] == wk:
            if cal.is_session_day(prev):
                return False
            prev -= timedelta(days=1)
        return True

    def _roll(self, zb: _Zbar, bar: Bar, key: str, out: EngineOutput) -> None:
        first = zb.key is None
        if not first:
            zb.atr.update(zb.h, zb.lo, zb.c)
            zb.prev_pivot = pivot(zb.h, zb.lo, zb.c) if zb.whole else pk.NaN
        # a run that starts inside a week knows neither that week's open nor its full range
        zb.whole = not first or zb.tf != "1w" or self._opens_week(bar)
        zb.key, zb.start = key, bar.bar_start_utc.isoformat()
        zb.o, zb.h, zb.lo, zb.c = bar.open, bar.high, bar.low, bar.close
        zb.touch = {}
        a = zb.atr.value
        if zb.tf == "4h" and self.p.h4_daily_atr:
            a = self.z["1d"].atr.value
        if a != a:
            zb.zones, zb.sigma = None, pk.NaN
            return
        zb.zones, zb.sigma = zone_ladder(bar.open, a, zb.slope), zb.slope * a
        if not self.drawn[zb.tf]:
            return
        tag, t1 = TAG[zb.tf], self._end(zb.tf, bar.bar_start_utc)
        out.events.append(
            Ev("ladder", {"tf": zb.tf, "anchor_pts": bar.open, "atr_pts": a, "sigma_pts": zb.sigma,
                          "zones": {k: list(v) for k, v in zb.zones.items()}}, "open")
        )  # fmt: skip
        for k in ZONES:
            bot, top = zb.zones[k]
            out.overlay_ops.append(
                OverlayElement(
                    id=f"ladder:{zb.tf}:{zb.start}:{k}",
                    kind="zone",
                    t0=bar.bar_start_utc,
                    t1=t1,
                    p0=top,
                    p1=bot,
                    text=f"{tag} {LABEL[k]}",
                    style={
                        "role": "supply" if k.startswith("supply") else "demand",
                        "dashed": k.endswith("target"),
                    },
                    meta={
                        "status": "active",
                        "tier": 2 if k.endswith("target") else 1,
                        "top": top,
                        "bot": bot,
                        "tf": zb.tf,
                    },
                )  # fmt: skip
            )

    def _touches(self, zb: _Zbar, bar: Bar, out: EngineOutput) -> None:
        if zb.zones is None or not self.drawn[zb.tf]:
            return
        for k in ZONES:
            bot, top = zb.zones[k]
            st = zb.touch.setdefault(k, [False, 0, False])
            inside = bar.low <= top and bar.high >= bot
            supply = k.startswith("supply")
            if inside and not st[0]:
                side = "supply" if supply else "demand"
                out.events.append(
                    Ev("zone_touch", {"tf": zb.tf, "zone": k, "side": side,
                                      "first_touch": st[1] == 0, "bot": bot, "top": top}, "close")
                )  # fmt: skip
                st[1] += 1
            st[0] = inside
            beyond = bar.close > top if supply else bar.close < bot
            if beyond and not st[2]:
                st[2] = True
                out.events.append(
                    Ev("zone_close_beyond", {"tf": zb.tf, "zone": k, "close": bar.close,
                                             "edge": top if supply else bot}, "close")
                )  # fmt: skip

    def _step(self, bar: Bar) -> EngineOutput:
        out = EngineOutput()
        for tf, zb in self.z.items():
            key = self._key(tf, bar.bar_start_utc)
            if key != zb.key:
                self._roll(zb, bar, key, out)
            else:
                zb.h, zb.lo, zb.c = max(zb.h, bar.high), min(zb.lo, bar.low), bar.close
            self._touches(zb, bar, out)
        d, w = self.z["1d"].prev_pivot, self.z["1w"].prev_pivot
        out.plots = {
            "daily_pivot": None if d != d else d,
            "weekly_pivot": None if w != w else w,
            "weekly_open": self.z["1w"].o if self.z["1w"].whole else None,
        }
        return out

    # ---- Engine protocol ----------------------------------------------------------------------
    def on_bar(self, bar: Bar) -> EngineOutput:
        return self._step(bar)

    def on_provisional(self, bar: Bar) -> EngineOutput:
        tmp = LadderZones(self.p, self.ctx)
        tmp.restore(self.snapshot())
        return EngineOutput(plots=tmp._step(bar).plots)

    def snapshot(self) -> dict[str, Any]:
        return {tf: zb.state() for tf, zb in self.z.items()}

    def restore(self, snap: dict[str, Any]) -> None:
        for tf, zb in self.z.items():
            zb.load(snap[tf])

    def panel(self) -> dict[str, Any] | None:
        d = self.z["1d"]
        if d.key is None:
            return None

        def f(x: float) -> str:
            return "n/a" if x != x else f"{x:.1f}"

        rows: list[tuple[str, str, str]] = []
        for tf, zb in self.z.items():
            if not self.drawn[tf]:
                continue
            tag = TAG[tf]
            if zb.zones is None:
                src = self.z["1d"] if tf == "4h" and self.p.h4_daily_atr else zb
                need = {"1d": self.p.d_atr_len, "4h": self.p.h4_atr_len, "1w": self.p.w_atr_len}[tf]
                if src is not zb:
                    need = self.p.d_atr_len
                rows.append((f"{tag} ladder", f"warming up ({src.atr.n}/{need} bars)", "neutral"))
                continue
            rows.append((f"{tag} anchor (open)", f(zb.o), "neutral"))
            rows.append((f"{tag} ATR / sigma", f"{f(zb.atr.value)} / {f(zb.sigma)}", "neutral"))
            for k in ZONES:
                bot, top = zb.zones[k]
                role = "supply" if k.startswith("supply") else "demand"
                rows.append((f"{tag} {LABEL[k]}", f"{f(bot)} - {f(top)}", role))
        w = self.z["1w"]
        rows.append(("Daily POC", f(d.prev_pivot), "info"))
        rows.append(("Weekly POC (week open)", f(w.o if w.whole else pk.NaN), "warn"))
        rows.append(("Previous week pivot", f(w.prev_pivot), "neutral"))
        return {"rows": [{"label": a, "value": b, "role": c} for a, b, c in rows]}


register_engine(LadderZones, ready=True)

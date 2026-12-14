"""Engine pine.zone_reader (display only): reads candles against the daily ladder zones.

It works the four daily zones out itself, with the ladder's formula and settings, and draws none
of them (switch pine.ladder_zones on to see them). Buy / sell volume is that of the NIFTY future,
as in pine.flow_candles. Per chart bar it
  * colours the candle by who was active, whichever way it closed (plot flow_color: the flow
    candles' codes and colour settings); a bar without a range is left alone;
  * reads a doji, hammer or shooting star at a zone by what happened inside it;
  * writes a short reading on every coloured candle (the vendor's stated rule for that colour);
  * marks an M or W once a bar closes through its neckline.
No events and no trades. Every threshold is PROVISIONAL: the vendor's rules are unknown and nothing
here has a tested edge (docs/engines/zone-reader.md).

The live collector stores each 1m bar in the same transaction that runs the engines, so a failure
here must not escape: the first error switches the engine off and shows on the panel.
"""

from datetime import datetime
from itertools import pairwise
from typing import Any, Literal

from pydantic import Field

import nifty.engines.pinekit as pk
from nifty.contracts import Bar, EngineOutput, EngineParams, OverlayElement, PlotSpec, UiParams
from nifty.engines.base import register_engine
from nifty.engines.context import EngineContext
from nifty.engines.ladder.zones import LABEL, ZONES, ZoneAtr, zone_ladder
from nifty.engines.zone_reader.patterns import Found, Patterns
from nifty.engines.zone_reader.rules import (
    BUY,
    EXHAUST,
    NAMES,
    OPERATOR,
    SELL,
    base_color,
    candle_shape,
    read,
)

NaN = pk.NaN
SNAPSHOT_VERSION = 1
PLOTS = ("flow_color", "delta", "delta_z", "vol_z")
# the web colours an overlay by ui.color_<role>, so a reading takes its candle's colour
ROLE = {BUY: "strong_buy", SELL: "strong_sell", OPERATOR: "operator", EXHAUST: "exhaustion"}


class ReaderUi(UiParams):
    show_colors: bool = Field(default=True, title="Colour candles")
    show_labels: bool = Field(default=True, title="Show the reading on coloured candles")
    show_patterns: bool = Field(default=True, title="Show M and W patterns")
    show_panel: bool = Field(default=True, title="Show the reader card")
    color_strong_buy: str = Field(default="#2962ff", title="Major buyer candle (blue)")
    color_strong_sell: str = Field(default="#e040fb", title="Major seller candle (magenta)")
    color_operator: str = Field(default="#ffd600", title="Unusual activity candle (yellow)")
    color_exhaustion: str = Field(default="#76ff03", title="Exhausted buying candle (parrot green)")


class ReaderParams(EngineParams):
    fut_roll: Literal["volume", "nearest"] = Field("volume", title="Futures roll rule")
    delta_src: Literal["ticks", "bars"] = Field(
        "ticks", title="Buy / sell volume: futures ticks, or 1m bars (volume x direction)"
    )
    z_len: int = Field(50, ge=5, title="z-score window (bars with flow) [PROVISIONAL]")
    z_min: int = Field(20, ge=2, title="Bars needed before z-scores [PROVISIONAL]")
    k: float = Field(2.0, gt=0, title="Strong / unusual threshold k (z) [PROVISIONAL]")
    atr_method: Literal["rma", "sma"] = Field("rma", title="Daily zones: ATR method (as ladder)")
    d_atr_len: int = Field(20, ge=1, title="Daily zones: ATR length (as ladder)")
    d_slope: float = Field(0.69, gt=0, title="Daily zones: ATR slope (as ladder)")
    doji_body: float = Field(0.1, ge=0, le=1, title="Doji: largest body (of range) [PROVISIONAL]")
    wick_frac: float = Field(
        0.5, gt=0, le=1, title="Hammer / shooting star: smallest wick (of range) [PROVISIONAL]"
    )
    close_frac: float = Field(
        0.6, ge=0, le=1, title="Hammer / shooting star: close this far from the wick end (of range)"
    )
    swing_len: int = Field(3, ge=1, le=10, title="M / W: swing bars on each side [PROVISIONAL]")
    pat_atr_len: int = Field(14, ge=2, le=100, title="M / W: ATR length")
    pat_tol_atr: float = Field(0.5, gt=0, le=5, title="M / W: tops this close (ATR) [PROVISIONAL]")
    pat_depth_atr: float = Field(
        1.0, gt=0, le=10, title="M / W: smallest pullback between the tops (ATR) [PROVISIONAL]"
    )
    pat_max_bars: int = Field(
        40, ge=5, le=300, title="M / W: most bars between the tops [PROVISIONAL]"
    )
    ui: ReaderUi = Field(default_factory=ReaderUi)


def _hhmm(ts: datetime) -> str:
    m = pk.bar_minutes_ist(ts)
    return f"{m // 60:02d}:{m % 60:02d}"


class ZoneReader:
    id = "pine.zone_reader"
    version = "1"
    default_timeframe = "3m"
    Params = ReaderParams
    plots = [
        PlotSpec(name="flow_color", kind="color", role="neutral", pane="overlay"),
        PlotSpec(name="delta", role="hidden"),
        PlotSpec(name="delta_z", role="hidden"),
        PlotSpec(name="vol_z", role="hidden"),
    ]
    warmup_bars = 50
    warmup_sessions = 60  # the daily ATR, as pine.ladder_zones
    uses_fut_flow = True  # runners load ticks-derived flow only for engines that ask

    def __init__(self, params: ReaderParams, ctx: EngineContext) -> None:
        if params.z_min > params.z_len:
            raise ValueError("z_min <= z_len")
        self.p, self.ctx = params, ctx
        self.zd = pk.ZScore(params.z_len, params.z_min)
        self.zv = pk.ZScore(params.z_len, params.z_min)
        self.atr = pk.AtrSess(params.pat_atr_len)
        self.pat = Patterns(
            params.swing_len, params.pat_tol_atr, params.pat_depth_atr, params.pat_max_bars
        )
        # the daily zones, built as the ladder builds them
        self.datr = ZoneAtr(params.d_atr_len, params.atr_method)
        self.day: str | None = None
        self.dh = self.dl = self.dc = NaN
        self.zones: dict[str, tuple[float, float]] | None = None
        self.touch: dict[str, list[Any]] = {}  # zone -> [inside, visits today]
        self.counts = dict.fromkeys(NAMES.values(), 0)
        self.last: dict[str, Any] = {}  # panel facts
        self.error: str | None = None

    # ---- daily zones ------------------------------------------------------------------------
    def _new_day(self, bar: Bar, day: str) -> None:
        if self.day is not None:
            self.datr.update(self.dh, self.dl, self.dc)
        self.day, self.dh, self.dl, self.dc = day, bar.high, bar.low, bar.close
        a = self.datr.value
        self.zones = None if a != a else zone_ladder(bar.open, a, self.p.d_slope)
        self.touch = {}
        self.counts = dict.fromkeys(NAMES.values(), 0)
        self.last.pop("read", None)
        self.last.pop("pattern", None)
        self.pat.reset()

    def _touch(self, bar: Bar) -> tuple[str | None, str | None, bool]:
        """(side, zone, first visit today) of the daily zone the bar overlaps; no side when it
        overlaps none, or zones on both sides."""
        if self.zones is None:
            return None, None, False
        hit = []
        for z in ZONES:
            bot, top = self.zones[z]
            st = self.touch.setdefault(z, [False, 0])
            inside = bar.low <= top and bar.high >= bot
            if inside and not st[0]:
                st[1] += 1
            st[0] = inside
            if inside:
                hit.append(z)
        if len({z.split("_")[0] for z in hit}) != 1:
            return None, None, False
        side = hit[0].split("_")[0]
        zone = hit[0] if side == "supply" else hit[-1]  # the outer zone when a bar spans two
        return side, zone, self.touch[zone][1] == 1

    # ---- buy / sell volume ------------------------------------------------------------------
    def _flow(self, bar: Bar) -> tuple[float, float] | None:
        """(buy, sell) futures volume of the bar: each trade signed (as pine.flow_candles), or
        built from 1m bars, where a minute's futures volume goes to the side its index 1m bar
        closed on (a flat minute is split). None when a minute is missing."""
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

    # ---- per bar ----------------------------------------------------------------------------
    def _step(self, bar: Bar) -> EngineOutput:
        plots: dict[str, float | None] = dict.fromkeys(PLOTS, NaN)
        out = EngineOutput(plots=plots)
        day = self.ctx.calendar.session_date(bar.bar_start_utc).isoformat()
        new_day = day != self.day
        if new_day:
            self._new_day(bar, day)
        else:
            self.dh, self.dl, self.dc = max(self.dh, bar.high), min(self.dl, bar.low), bar.close
        atr = self.atr.update(bar.high, bar.low, bar.close, new_session=new_day)
        side, zone, first = self._touch(bar)
        t = bar.bar_start_utc.isoformat()
        f = self._flow(bar)
        self.last["flow"] = f is not None
        if f is not None:
            delta, k = f[0] - f[1], self.p.k
            zd, zv = self.zd.update(delta), self.zv.update(f[0] + f[1])
            shape = candle_shape(
                bar.open, bar.high, bar.low, bar.close,
                self.p.doji_body, self.p.wick_frac, self.p.close_frac,
            )  # fmt: skip
            code, text = read(base_color(zd, zv, k), delta, zv, k, shape, side, first)
            if bar.high <= bar.low:
                code = 0  # a minute the index did not move (a frozen feed): nothing to read
            plots.update(flow_color=float(code) if code else NaN, delta=delta, delta_z=zd, vol_z=zv)
            self.last["z"] = pk.enc([zd, zv])
            if code:
                self.counts[NAMES[code]] += 1
                self.last["read"] = [_hhmm(bar.bar_start_utc), NAMES[code], text]
                out.overlay_ops.append(
                    OverlayElement(
                        id=f"zr:read:{t}",
                        kind="label",
                        t0=bar.bar_start_utc,
                        p0=bar.high,
                        text=text,
                        style={"role": ROLE[code]},
                        meta={"code": code, "zone": zone, "shape": shape, "first_touch": first},
                    )
                )
        for found in self.pat.step(t, bar.high, bar.low, bar.close, atr):
            self._draw(out, found, bar)
        return out

    def _draw(self, out: EngineOutput, f: Found, bar: Bar) -> None:
        name, role = ("M", "bear") if f.top else ("W", "bull")
        zone = None
        if self.zones is not None:
            for lo, h in reversed(f.ends):  # the second top (bottom) first
                for z in ZONES:
                    bot, top = self.zones[z]
                    if zone is None and z.startswith("supply") == f.top and lo <= top and h >= bot:
                        zone = z
        text = f"{name} at {LABEL[zone]}" if zone else name
        (t_first, _), (t_second, p_second), (t_break, _) = f.pts[-4], f.pts[-2], f.pts[-1]
        base = f"zr:pat:{t_second}:{name}"
        for i, ((t0, p0), (t1, p1)) in enumerate(pairwise(f.pts)):
            out.overlay_ops.append(
                OverlayElement(
                    id=f"{base}:leg{i}",
                    kind="line",
                    t0=datetime.fromisoformat(t0),
                    t1=datetime.fromisoformat(t1),
                    p0=p0,
                    p1=p1,
                    style={"role": role},
                )
            )
        out.overlay_ops.append(
            OverlayElement(
                id=f"{base}:neck",
                kind="hline",
                t0=datetime.fromisoformat(t_first),
                t1=datetime.fromisoformat(t_break),
                p0=f.neck,
                style={"role": role, "dashed": True, "width": 1},
            )
        )
        out.overlay_ops.append(
            OverlayElement(
                id=f"{base}:tag",
                kind="marker",
                t0=datetime.fromisoformat(t_second),
                p0=p_second,
                text=text,
                style={"role": role},
                meta={"pattern": name, "zone": zone},
            )
        )
        self.last["pattern"] = [_hhmm(bar.bar_start_utc), text, f.neck]

    # ---- Engine protocol --------------------------------------------------------------------
    def on_bar(self, bar: Bar) -> EngineOutput:
        if self.error is None:
            try:
                return self._step(bar)
            except Exception as e:  # noqa: BLE001  (see the module docstring)
                self.error = f"{type(e).__name__}: {e}"
        plots: dict[str, float | None] = dict.fromkeys(PLOTS, NaN)
        return EngineOutput(plots=plots)

    def on_provisional(self, bar: Bar) -> EngineOutput:
        return EngineOutput()

    def snapshot(self) -> dict[str, Any]:
        return {
            "v": SNAPSHOT_VERSION,
            "zd": self.zd.state(),
            "zv": self.zv.state(),
            "atr": self.atr.state(),
            "pat": self.pat.state(),
            "datr": self.datr.state(),
            "day": self.day,
            "dhlc": pk.enc([self.dh, self.dl, self.dc]),
            "zones": None if self.zones is None else {z: list(v) for z, v in self.zones.items()},
            "touch": {z: list(v) for z, v in self.touch.items()},
            "counts": dict(self.counts),
            "last": dict(self.last),
            "error": self.error,
        }

    def restore(self, snap: dict[str, Any]) -> None:
        if snap.get("v") != SNAPSHOT_VERSION:
            raise ValueError(f"unsupported zone reader snapshot version {snap.get('v')!r}")
        self.zd.load(snap["zd"])
        self.zv.load(snap["zv"])
        self.atr.load(snap["atr"])
        self.pat.load(snap["pat"])
        self.datr.load(snap["datr"])
        self.day = snap["day"]
        self.dh, self.dl, self.dc = pk.dec(snap["dhlc"])
        z = snap["zones"]
        self.zones = None if z is None else {k: (v[0], v[1]) for k, v in z.items()}
        self.touch = {k: list(v) for k, v in snap["touch"].items()}
        self.counts = dict(snap["counts"])
        self.last = dict(snap["last"])
        self.error = snap["error"]

    def panel(self) -> dict[str, Any] | None:
        if self.error is not None:
            rows = [("Engine error (switched off)", self.error, "warn")]
        elif self.day is None:
            return None
        else:
            rows = self._rows()
        return {"rows": [{"label": a, "value": b, "role": r} for a, b, r in rows]}

    def _rows(self) -> list[tuple[str, str, str]]:
        lt, c = self.last, self.counts
        if self.zones is None:
            zones = f"warming up ({self.datr.n}/{self.p.d_atr_len} sessions)"
        else:
            (s_bot, s_top), (d_bot, d_top) = self.zones["supply"], self.zones["demand"]
            zones = f"Supply {s_bot:.1f} - {s_top:.1f}, Demand {d_bot:.1f} - {d_top:.1f}"
        src = "futures ticks" if self.p.delta_src == "ticks" else "futures 1m volume x index 1m bar"
        rows = [("Daily zones", zones, "neutral")]
        if lt.get("flow"):
            zd, zv = pk.dec(lt["z"])
            z = " / ".join("n/a" if x != x else f"{x:.1f}" for x in (zd, zv))
            rows += [("Buy / sell volume", src, "neutral"), ("Delta z / volume z", z, "neutral")]
        else:
            rows.append(("Buy / sell volume", f"none for the last bar ({src})", "warn"))
        rows += [
            ("Today blue / magenta / yellow / green",
             f"{c['blue']} / {c['magenta']} / {c['yellow']} / {c['green']}", "info"),
            ("Last reading", "{} {}: {}".format(*lt["read"]) if "read" in lt else "none today",
             "neutral"),
            ("Last pattern",
             "{} {}, neckline {:.1f}".format(*lt["pattern"]) if "pattern" in lt else "none today",
             "neutral"),
            ("Rules", "PROVISIONAL (vendor rules unknown, no tested edge)", "warn"),
        ]  # fmt: skip
        return rows


register_engine(ZoneReader, ready=True)

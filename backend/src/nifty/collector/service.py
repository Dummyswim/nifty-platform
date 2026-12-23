"""Live pipeline: ticks -> 1m bars -> engines -> DB (one transaction) -> Redis (best effort).

`Pipeline` is shared by the Kite collector (`python -m nifty.collector`) and `demo-replay`.
Order per finalized bar: DB first (bar + engine outputs commit together), then Redis. The API
serves clients from the DB (cursor polling) and uses Redis only as a wake-up and for provisional
bars, so a Redis outage degrades latency, never correctness."""

import json
import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import Connection, Engine, text

from nifty.collector.bars import BarBuilder, Throttle, Watchdog
from nifty.collector.packets import PacketTick
from nifty.contracts import Bar, Instrument
from nifty.db.bars import read_bars, upsert_bars
from nifty.db.fut_flow import fut_flow_1m
from nifty.db.fut_volume import ROLLS, Roll, fut_volume_1m, roll_of
from nifty.db.live import (
    append_delta,
    clear_live_outputs,
    ensure_live_run,
    insert_ticks,
    write_status,
)
from nifty.db.stock_flow import stock_flow_1m
from nifty.engines.base import get_engine, load_builtin_engines
from nifty.engines.live import LiveDelta, LiveRun, live_timeframes, run_label
from nifty.marketdata.flow import FlowClassifier, FlowTick
from nifty.marketdata.stock_flow import StockFlowBook, StockMinutes, book_imbalance
from nifty.timeutil import Calendar, utcnow

log = logging.getLogger("nifty.collector")
WARMUP_SESSIONS = 5
STALE_AFTER_S = 15.0
# an index bar waits at most this long for the same minute's futures bar (its VWAP weight)
FUT_HOLD_S = 2.0


class Publisher:
    """Redis pub/sub, best effort: any failure is swallowed (the DB is the source of truth)."""

    def __init__(self, url: str | None) -> None:
        self._r: Any = None
        self.ok = False
        if url:
            try:
                import redis

                self._r = redis.Redis.from_url(url, socket_timeout=0.5, socket_connect_timeout=0.5)
                self._r.ping()
                self.ok = True
            except Exception:  # noqa: BLE001
                log.warning("redis unavailable: live updates fall back to DB polling")

    def publish(self, channel: str, msg: dict[str, Any]) -> None:
        if self._r is None:
            return
        try:
            self._r.publish(channel, json.dumps(msg, default=str))
            self.ok = True
        except Exception:  # noqa: BLE001
            self.ok = False


def bar_json(b: Bar) -> dict[str, Any]:
    return {"t": int(b.bar_start_utc.timestamp()), "o": b.open, "h": b.high, "l": b.low,
            "c": b.close, "v": b.volume, "final": b.finalized}  # fmt: skip


@dataclass
class Feed:
    instrument: Instrument
    builder: BarBuilder
    runs: list[LiveRun] = field(default_factory=list)
    run_ids: dict[str, str] = field(default_factory=dict)
    # run label (engine@tf) -> True for the default timeframe (the only run doing early alerts)
    default_tf: dict[str, bool] = field(default_factory=dict)
    # per feed: a shared throttle let the index starve option feeds of forming-bar updates
    throttle: Throttle = field(default_factory=lambda: Throttle(0.25))
    keep_ticks: bool = True  # False: 1m bars only, no tick / depth rows
    stock: bool = False  # heavyweight stock: its ticks also feed the shared stock flow


class Pipeline:
    def __init__(
        self,
        db: Engine,
        publisher: Publisher | None = None,
        calendar: Calendar | None = None,
        clock: Callable[[], float] = time.monotonic,
        provider: str = "kite",
    ) -> None:
        self.db, self.pub = db, publisher or Publisher(None)
        self.cal = calendar or Calendar.load()
        self.clock, self.provider = clock, provider
        self.feeds: dict[str, Feed] = {}
        self.watchdog = Watchdog(STALE_AFTER_S)
        self._ticks: list[tuple[str, PacketTick, datetime]] = []
        self._last_flush = clock()
        self.state: dict[str, Any] = {"connected": False, "auth_expired": False, "reconnects": 0,
                                      "bad_packets": 0, "detail": ""}  # fmt: skip
        self.n_ticks = 0
        # NIFTY futures 1m volume per roll rule (nifty.db.fut_volume), shared by reference with
        # the index runs using that rule (VWAP weight); `fut_ids` = today's contract per rule
        self.fut_vols: dict[Roll, dict[datetime, float]] = {r: {} for r in ROLLS}
        self.fut_ids: dict[Roll, str] = {}
        # buy/sell volume per minute from the live ticks (C21 flow candles), shared the same way
        self.fut_flows: dict[Roll, dict[datetime, tuple[float, float]]] = {r: {} for r in ROLLS}
        self._flows: dict[str, FlowClassifier] = {}  # per contract
        self.stock_flow = StockFlowBook()  # heavyweights, shared with every index run
        self._fut_last: dict[str, datetime] = {}  # per contract: its last 1m bar
        self._rolls: set[Roll] = {"nearest"}  # rules some index run uses
        self._held: list[tuple[Feed, Bar, float]] = []
        # an engine rebuild runs in a worker thread: bars that close meanwhile wait in the backlog
        # (the socket keeps being read), then go through process_bar in order
        self._lock = threading.RLock()
        self._rebuilding = 0
        self._backlog: list[tuple[Feed, Bar]] = []

    def use_fut_volume(self, ins: Instrument, roll: Roll = "nearest") -> None:
        """Today's weighting future for `roll`. Index bars wait (up to FUT_HOLD_S) for the same
        minute of every weighting future in use. A rule never set falls back to `nearest`."""
        self.fut_ids[roll] = ins.instrument_id

    def _live_id(self, roll: Roll) -> str | None:
        return self.fut_ids.get(roll) or self.fut_ids.get("nearest")

    @property
    def fut_id(self) -> str | None:
        return self._live_id("nearest")

    @property
    def fut_vol(self) -> dict[datetime, float]:
        return self.fut_vols["nearest"]

    @property
    def fut_flow(self) -> dict[datetime, tuple[float, float]]:
        return self.fut_flows["nearest"]

    def _tracked(self) -> set[str]:
        """Weighting futures the index bars wait for."""
        return {i for r in self._rolls if (i := self._live_id(r)) is not None}

    # ---- setup ---------------------------------------------------------------------------------
    def add_feed(
        self,
        ins: Instrument,
        engines: dict[str, dict[str, Any]] | None = None,
        ticks: bool = True,
        stock: bool = False,
    ) -> Feed:
        """`engines` = {engine_id: params}; each gets a LiveRun rebuilt by replaying stored bars.
        `ticks=False` stores the feed's 1m bars only, no tick rows."""
        load_builtin_engines()
        is_index = ins.instrument_type == "INDEX"
        feed = Feed(ins, BarBuilder(ins.instrument_id, is_index, self.cal, self.provider))
        feed.keep_ticks, feed.stock = ticks, stock
        for eid, params in (engines or {}).items():
            spec = get_engine(eid)  # unknown / unready engine: fail at startup, not mid-session
            roll = roll_of(spec.cls.Params.model_validate(params or {}))
            if is_index:
                self._rolls.add(roll)
            for tf in live_timeframes(eid, spec.cls.default_timeframe):
                feed.runs.append(
                    LiveRun(eid, params, ins, tf, self.cal, None, self._fut(ins, roll),
                            self._ff(ins, roll), self._sf(ins))
                )  # fmt: skip
                feed.default_tf[run_label(eid, tf)] = tf == spec.cls.default_timeframe
        self.feeds[ins.instrument_id] = feed
        self.rebuild_runs(feed)
        return feed

    def _fut(self, ins: Instrument, roll: Roll) -> dict[datetime, float] | None:
        return self.fut_vols[roll] if ins.instrument_type == "INDEX" else None

    def _ff(self, ins: Instrument, roll: Roll) -> dict[datetime, tuple[float, float]] | None:
        return self.fut_flows[roll] if ins.instrument_type == "INDEX" else None

    def _sf(self, ins: Instrument) -> StockMinutes | None:
        return self.stock_flow.minutes if ins.instrument_type == "INDEX" else None

    @staticmethod
    def _roll(run: LiveRun) -> Roll:
        return roll_of(run.params)

    def rebuild_for(self, instrument_id: str) -> None:
        """Stored bars of `instrument_id` changed: rebuild its runs, and every index's if it is the
        weighting future."""
        # runs in a worker thread while the event loop may add option feeds: iterate a snapshot
        for feed in list(self.feeds.values()):
            iid = feed.instrument.instrument_id
            if iid == instrument_id or (
                instrument_id in self._tracked() and feed.instrument.instrument_type == "INDEX"
            ):
                self.rebuild_runs(feed)

    def rebuild_engines(self) -> None:
        """Rebuild every feed that runs engines (after a backfill or a corrected minute)."""
        for feed in list(self.feeds.values()):
            self.rebuild_runs(feed)

    def rebuild_runs(self, feed: Feed) -> None:
        """Restart/resync (D14): fresh runners replay the stored 1m bars of the last sessions and
        replace the run's stored outputs (the window slides, so they would not merge cleanly)."""
        if not feed.runs:
            return
        with self._lock:
            self._rebuilding += 1
        try:
            self._rebuild(feed)
        finally:
            with self._lock:
                self._rebuilding -= 1

    def _rebuild(self, feed: Feed) -> None:
        with self.db.begin() as c:
            last = c.execute(
                text(
                    "SELECT max(bar_start_utc) FROM bars "
                    "WHERE instrument_id = :i AND timeframe = '1m'"
                ),
                {"i": feed.instrument.instrument_id},
            ).scalar()
            bars: list[Bar] = []
            # an engine may need more sessions than the default (class attr `warmup_sessions`)
            need = {
                r.engine_id: max(
                    WARMUP_SESSIONS,
                    getattr(get_engine(r.engine_id, allow_unready=True).cls, "warmup_sessions", 0),
                )
                for r in feed.runs
            }
            starts: dict[int, datetime] = {}
            if last is not None:
                first_day = self.cal.session_date(last)
                for n in range(1, max(need.values(), default=WARMUP_SESSIONS) + 1):
                    starts[n] = self.cal.session_bounds(first_day)[0]
                    first_day -= timedelta(days=1)
                    while not self.cal.is_session_day(first_day):
                        first_day -= timedelta(days=1)
                lo = starts[max(starts)]
                bars = read_bars(c, feed.instrument.instrument_id, "1m", lo)
                if feed.instrument.instrument_type == "INDEX":
                    for roll in {self._roll(r) for r in feed.runs}:
                        self.fut_vols[roll].update(fut_volume_1m(c, lo, None, self.cal, roll))
                        # minutes classified live win: the DB lags the tick buffer by up to 1 s
                        for m, f in fut_flow_1m(c, lo, None, self.cal, roll).items():
                            self.fut_flows[roll].setdefault(m, f)
                    self._load_stock_flow(c, last)
            fresh = [
                LiveRun(
                    r.engine_id,
                    r.params,
                    feed.instrument,
                    r.timeframe,
                    self.cal,
                    None,
                    self._fut(feed.instrument, self._roll(r)),
                    self._ff(feed.instrument, self._roll(r)),
                    self._sf(feed.instrument),
                )  # fmt: skip
                for r in feed.runs
            ]
            for run in fresh:
                rid = ensure_live_run(c, run, feed.instrument.instrument_id)
                feed.run_ids[run_label(run.engine_id, run.timeframe)] = rid
                clear_live_outputs(c, rid)
                since = starts.get(need[run.engine_id])
                # one write per run: per-bar writes re-counted the run's plot points every bar
                merged = LiveDelta()
                for b in bars:
                    if since is None or b.bar_start_utc >= since:
                        d = run.feed(b)
                        merged.plots += d.plots
                        merged.events += d.events
                        merged.overlays += d.overlays
                        if d.panel is not None:
                            merged.panel = d.panel
                append_delta(c, rid, merged)
            feed.runs = fresh
        log.info(
            "engines rebuilt for %s from %d stored 1m bars",
            feed.instrument.instrument_id,
            len(bars),
        )

    def _load_stock_flow(self, c: Connection, last: datetime) -> None:
        """The last session's stored stock minutes (engines that trade on them see older ones only
        in batch runs); minutes read live win, as for the futures flow."""
        syms = [f.instrument.tradingsymbol for f in list(self.feeds.values()) if f.stock]
        if not syms:
            return
        start = self.cal.session_bounds(self.cal.session_date(last))[0]
        for m, by in stock_flow_1m(c, syms, start, last + timedelta(minutes=1)).items():
            now = self.stock_flow.minutes.setdefault(m, {})
            for sym, x in by.items():
                now.setdefault(sym, x)

    # ---- hot path ------------------------------------------------------------------------------
    def _classify(self, iid: str, tick: PacketTick, recv: datetime) -> None:
        ts = tick.exchange_ts or tick.last_ts or recv  # the time insert_ticks stores
        fc = self._flows.setdefault(iid, FlowClassifier())
        fc.add(FlowTick(ts, tick.ltp, tick.volume, tick.bid, tick.ask))
        m = ts.replace(second=0, microsecond=0)
        f = fc.minutes.get(m)
        if f is not None:
            for r in ROLLS:
                if self._live_id(r) == iid:
                    self.fut_flows[r][m] = (f[0], f[1])

    def handle_tick(
        self, instrument_id: str, tick: PacketTick, received: datetime | None = None
    ) -> None:
        now = self.clock()
        recv = received or utcnow()
        self.watchdog.beat(now)
        self.n_ticks += 1
        if self._backlog and not self._rebuilding:
            self._drain_backlog()
        if self._held:
            self.release_held()
        feed = self.feeds[instrument_id]
        if feed.keep_ticks:
            self._ticks.append((instrument_id, tick, recv))
        if instrument_id in self._tracked():
            self._classify(instrument_id, tick, recv)
        if feed.stock:
            ts = tick.exchange_ts or tick.last_ts or recv
            book = None
            if tick.depth is not None:
                book = book_imbalance([x[1] if x else None for x in tick.depth.bids],
                                      [x[1] if x else None for x in tick.depth.asks])  # fmt: skip
            ft = FlowTick(ts, tick.ltp, tick.volume, tick.bid, tick.ask)
            self.stock_flow.add(feed.instrument.tradingsymbol, ft, book)
        for bar in feed.builder.on_tick(tick, recv):
            self.process_bar(feed, bar)
        if feed.throttle.ok(now):
            prov = feed.builder.provisional()
            if prov is not None:
                msg: dict[str, Any] = {"type": "provisional", "bar": bar_json(prov)}
                for run in feed.runs:
                    # every timeframe's forming-bar plots (live VWAP/EMA lines on any chart), keyed
                    # by run label; early alerts come from the default-timeframe run only
                    label = run_label(run.engine_id, run.timeframe)
                    p = run.provisional(prov)
                    if p is None:
                        continue
                    entry: dict[str, Any] = {
                        "t": int(p["bar_start_utc"].timestamp()),
                        "plots": p["plots"],
                    }
                    if feed.default_tf[label]:
                        entry["events"] = [e.model_dump(mode="json") for e in p["events"]]
                    msg.setdefault("engines", {})[label] = entry
                self.pub.publish(f"live:{instrument_id}", msg)
        if len(self._ticks) >= 500 or now - self._last_flush >= 1.0:
            self.flush_ticks()

    def process_bar(self, feed: Feed, bar: Bar) -> None:
        with self._lock:
            if self._rebuilding or self._backlog:
                self._backlog.append((feed, bar))
                return
            self._route_bar(feed, bar)

    def _drain_backlog(self) -> None:
        with self._lock:
            todo, self._backlog = self._backlog, []
            for feed, bar in todo:
                self._route_bar(feed, bar)

    def _route_bar(self, feed: Feed, bar: Bar) -> None:
        iid = feed.instrument.instrument_id
        tracked = self._tracked()
        if iid in tracked:
            for r in ROLLS:
                if self._live_id(r) == iid:
                    self.fut_vols[r][bar.bar_start_utc] = bar.volume
            last = self._fut_last.get(iid)
            self._fut_last[iid] = max(last or bar.bar_start_utc, bar.bar_start_utc)
        elif (
            feed.runs
            and tracked
            and (
                not self._fut_in(bar)
                or any(f is feed for f, _, _ in self._held)  # keep this feed's bars in order
            )
        ):
            self._held.append((feed, bar, self.clock()))
            return
        self._commit_bar(feed, bar)
        if iid in tracked and self._held:
            self.release_held()

    def _fut_in(self, bar: Bar) -> bool:
        """Every weighting future in use has its bar of this minute."""
        return all(
            (t := self._fut_last.get(i)) is not None and bar.bar_start_utc <= t
            for i in self._tracked()
        )

    def release_held(self, force: bool = False) -> None:
        """Run held index bars whose futures minute has arrived or that waited FUT_HOLD_S."""
        with self._lock:
            self._release_held(force)

    def _release_held(self, force: bool) -> None:
        now, keep = self.clock(), []
        for feed, bar, t in self._held:
            if force or self._fut_in(bar) or now - t >= FUT_HOLD_S:
                self._commit_bar(feed, bar)
            else:
                keep.append((feed, bar, t))
        self._held = keep

    def _commit_bar(self, feed: Feed, bar: Bar) -> None:
        """DB first (bar + engine outputs in one transaction), then Redis."""
        deltas = []
        with self.db.begin() as c:
            upsert_bars(c, [bar])
            for run in feed.runs:
                d = run.feed(bar)
                append_delta(c, feed.run_ids[run_label(run.engine_id, run.timeframe)], d)
                deltas.append(d)
        self.pub.publish(
            f"live:{feed.instrument.instrument_id}", {"type": "wake", "bar": bar_json(bar)}
        )

    def flush_ticks(self) -> None:
        rows, self._ticks, self._last_flush = self._ticks, [], self.clock()
        if rows:
            with self.db.begin() as c:
                insert_ticks(c, rows)

    # ---- status --------------------------------------------------------------------------------
    def status(self) -> dict[str, Any]:
        now = self.clock()
        age = self.watchdog.age(now)
        feeds = dict(self.feeds)  # called from a worker thread (write_status): snapshot
        return {
            **self.state, "provider": self.provider, "stale": self.watchdog.stale(now),
            "last_tick_age_s": None if age is None else round(age, 1),
            "instruments": sorted(feeds), "ticks": self.n_ticks,
            "late_ticks": sum(f.builder.late_ticks for f in feeds.values()),
            "redis": self.pub.ok,
        }  # fmt: skip

    def write_status(self) -> None:
        s = self.status()
        with self.db.begin() as c:
            write_status(c, s)
        self.pub.publish("live:status", s)

    def finish(self) -> None:
        for feed in self.feeds.values():
            b = feed.builder.flush()
            if b is not None:
                self.process_bar(feed, b)
        self._drain_backlog()
        self.release_held(force=True)
        self.flush_ticks()

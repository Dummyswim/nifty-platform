"""`python -m nifty.collector`: Kite live collector (needs a stored token and market hours)."""

import asyncio
import logging
import signal
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import Engine, text

from nifty.collector.bars import minute_floor
from nifty.collector.packets import FrameResult
from nifty.collector.reconcile import plan_reconcile
from nifty.collector.service import Pipeline, Publisher
from nifty.collector.ws import KiteStream
from nifty.config import Settings, get_settings
from nifty.contracts import Instrument
from nifty.db.bars import read_bars, upsert_bars
from nifty.db.fut_volume import live_contract
from nifty.db.instruments import option_instruments
from nifty.db.kite import kite_instruments, load_token
from nifty.db.session import get_engine
from nifty.db.session_closes import upsert_closes
from nifty.marketdata.base import ProviderError
from nifty.marketdata.kite.client import KiteClient
from nifty.marketdata.kite.master import front_month_future, index_of, next_month_future
from nifty.marketdata.kite.provider import KiteProvider
from nifty.marketdata.validation import validate_bars
from nifty.options.bs import effective_today
from nifty.options.chain import EXPIRY_KINDS, expiry_kinds
from nifty.options.window import WindowPlanner
from nifty.timeutil import IST, Calendar, utcnow
from nifty.underlyings import UNDERLYINGS, Underlying

log = logging.getLogger("nifty.collector")
RECONCILE_AFTER = (15, 35)  # IST
VIX_SYMBOL = "INDIA VIX"
MORNING_FROM = (8, 0)  # IST: from then on, re-fetch the previous session once a day
# the minute a (re)connect happened in is re-fetched this long after it closes (Kite needs a moment)
HEAL_AFTER_S = 60.0
CLOSES_BACKFILL_DAYS = 400  # calendar days of official closes fetched at start (50-day average)


def vix_index(ins: list[Instrument]) -> Instrument | None:
    return next(
        (
            i
            for i in ins
            if i.instrument_type == "INDEX"
            and i.exchange == "NSE"
            and i.tradingsymbol == VIX_SYMBOL
            and i.provider_token is not None
        ),
        None,
    )


def heavyweight_feeds(ins: list[Instrument], symbols: Sequence[str]) -> list[Instrument]:
    """The NSE equity rows of `symbols` (in that order) that have a token; a missing one is logged
    and skipped, never fatal."""
    by = {
        i.tradingsymbol: i
        for i in ins
        if i.instrument_type == "EQ" and i.exchange == "NSE" and i.provider_token is not None
    }
    for sym in symbols:
        if sym not in by:
            log.warning("heavyweight %s not in the instrument master (or no token); skipped", sym)
    return [by[s] for s in symbols if s in by]


def enabled_engines(prefs: dict[str, Any], u: Underlying) -> dict[str, dict[str, Any]]:
    """Engines the UI has switched on for `u` (NVS by default) with their params: the
    underlying's engine overrides, then its saved params on top."""
    saved = prefs.get(u.prefs_key) or {}
    ids = {k for k, v in saved.items() if isinstance(v, dict) and v.get("enabled")}
    if "pine.nvs_scalper" not in saved:
        ids.add("pine.nvs_scalper")
    return {
        i: {**u.engine_overrides.get(i, {}), **((saved.get(i) or {}).get("params") or {})}
        for i in sorted(ids)
    }


def make_planner(
    prefs: dict[str, Any], options: list[Instrument], now: datetime
) -> WindowPlanner | None:
    """ATM +- `options.window_steps` (default 5), CE and PE, for the expiry kinds in
    `options.record_kinds` (default all three); `options.record = false` turns recording off.
    `options` must hold one underlying's contracts only."""
    if prefs.get("options.record", True) is False or not options:
        return None
    kinds = prefs.get("options.record_kinds") or list(EXPIRY_KINDS)
    listed = expiry_kinds([o.expiry for o in options if o.expiry], effective_today(now))
    exps = sorted({d for k in kinds if (d := listed.get(k)) is not None})
    if not exps:
        return None
    return WindowPlanner(options, exps, int(prefs.get("options.window_steps", 5)))


@dataclass
class FeedPlan:
    """What the collector records for one underlying."""

    u: Underlying
    index: Instrument
    future: Instrument | None
    engines: dict[str, dict[str, Any]]
    planner: WindowPlanner | None
    # NIFTY only: next month's future, recorded for the volume roll (C21b); NVS never uses it
    next_future: Instrument | None = None


def plan_feeds(
    ins: list[Instrument], options: list[Instrument], prefs: dict[str, Any], now: datetime
) -> list[FeedPlan]:
    """One plan per registry underlying whose index (with a token) is in the master; a missing
    one is logged and skipped. Each planner holds only its own underlying's options."""
    plans = []
    for u in UNDERLYINGS.values():
        idx = index_of(ins, u)
        if idx is None or idx.provider_token is None:
            log.warning("%s index not in master; not recording it", u.index_symbol)
            continue
        own = [o for o in options if o.underlying == u.name]
        plans.append(
            FeedPlan(
                u,
                idx,
                front_month_future(ins, now.date(), u),
                enabled_engines(prefs, u),
                make_planner(prefs, own, now),
                next_month_future(ins, now.date(), u) if u.name == "NIFTY" else None,
            )
        )
    return plans


def backfill_gap(pipe: Pipeline, client: KiteClient, ins: Instrument, cal: Calendar) -> int:
    """Fill [last stored 1m bar + 1m, start of the current minute) from Kite historical (1m only).
    The forming minute is left out: Kite returns it half-built, and it would be stored as final.
    The caller rebuilds the engines once for all feeds."""
    now = utcnow()
    day = cal.session_date(now)
    if not cal.is_session_day(day):
        return 0
    lo, hi = cal.session_bounds(day)
    with pipe.db.connect() as c:
        have = read_bars(c, ins.instrument_id, "1m", lo, hi, last_n=1)
    start = have[-1].bar_start_utc + timedelta(minutes=1) if have else lo
    end = min(minute_floor(now), hi)
    if start >= end:
        return 0
    bars = list(KiteProvider(client).historical(ins, "1m", start, end))
    ok, _ = validate_bars(bars, cal)
    with pipe.db.begin() as c:
        upsert_bars(c, ok)
    return len(ok)


def reconcile_range(
    pipe: Pipeline, client: KiteClient, ins: Instrument, cal: Calendar, lo: datetime, hi: datetime
) -> int:  # fmt: skip
    """Store Kite's 1m bars in [lo, hi) where they differ from (or are missing in) the DB."""
    fetched = list(KiteProvider(client).historical(ins, "1m", lo, hi))
    ok, _ = validate_bars(fetched, cal)
    with pipe.db.begin() as c:
        changes = plan_reconcile(read_bars(c, ins.instrument_id, "1m", lo, hi), ok)
        if changes:
            upsert_bars(c, changes)
    return len(changes)


def reconcile_day(
    pipe: Pipeline, client: KiteClient, ins: Instrument, cal: Calendar, day: date | None = None
) -> int:  # fmt: skip
    """Re-fetch one session's 1m bars (default today) and store what Kite has corrected or the
    collector missed. A past day's changes rebuild the engines, whose state it feeds."""
    day = day or cal.session_date(utcnow())
    n = reconcile_range(pipe, client, ins, cal, *cal.session_bounds(day))
    if n and day < cal.session_date(utcnow()):
        pipe.rebuild_for(ins.instrument_id)
    return n


def previous_session(cal: Calendar, day: date) -> date:
    d = day - timedelta(days=1)
    while not cal.is_session_day(d):
        d -= timedelta(days=1)
    return d


def store_session_closes(
    db: Engine, client: KiteClient, ins: Instrument, cal: Calendar, days: int
) -> int:  # fmt: skip
    """Official closes from Kite day candles for the last `days` calendar days. Today's candle is
    still forming during the session, so it is stored only once the session has ended."""
    if ins.provider_token is None:
        return 0
    now = utcnow()
    today = cal.session_date(now)
    ended = not cal.is_session_day(today) or now >= cal.session_bounds(today)[1]
    rows = []
    for c in client.historical(ins.provider_token, "day", now - timedelta(days=days), now):
        d = datetime.fromisoformat(str(c[0])).astimezone(IST).date()
        if d < today or (ended and d == today):
            rows.append((d, float(c[4])))
    with db.begin() as conn:
        return upsert_closes(conn, ins.instrument_id, "kite", rows)


async def run(settings: Settings | None = None) -> int:
    s = settings or get_settings()
    db = get_engine()
    with db.connect() as c:
        token = load_token(c, s.app_secret_key)
        ins = kite_instruments(c)
        option_list = [o for u in UNDERLYINGS for o in option_instruments(c, u)]
        prefs = {
            r[0]: r[1] for r in c.execute(text("SELECT key, value FROM prefs WHERE user_id = 1"))
        }
    if not (s.kite_api_key and token):
        print("Kite is not connected: Settings -> Connect Kite, then start the collector again.")
        return 2
    plans = plan_feeds(ins, option_list, prefs, utcnow())
    vix = vix_index(ins)
    if vix is None:
        log.warning("INDIA VIX not in master; recording without it")
    if not plans:
        print("instrument master missing every index: Settings -> Refresh instruments.")
        return 2
    cal = Calendar.load()
    pipe = Pipeline(db, Publisher(s.redis_url), cal, provider="kite")
    tokens: dict[int, str] = {}
    for p in plans:
        pipe.add_feed(p.index, p.engines)
        if p.index.provider_token is not None:  # always true: plan_feeds skips token-less ones
            tokens[p.index.provider_token] = p.index.instrument_id
        if p.future is not None and p.future.provider_token is not None:
            pipe.add_feed(p.future)  # front-month future: proxy volume for the index (D10/D20)
            tokens[p.future.provider_token] = p.future.instrument_id
            if p.u.name == "NIFTY":
                pipe.use_fut_volume(p.future)  # every index's VWAP weight, SENSEX's too
                nxt = p.next_future
                if nxt is not None and nxt.provider_token is not None:
                    pipe.add_feed(nxt)  # bars + ticks only (FULL mode, like every token)
                    tokens[nxt.provider_token] = nxt.instrument_id
                with db.connect() as c:
                    today = cal.session_date(utcnow())
                    cands = [p.future, *([nxt] if nxt else [])]
                    pick = live_contract(c, cands, today, cal, "volume")
                if pick is not None:
                    pipe.use_fut_volume(pick, "volume")  # pine.fut_vwap / pine.flow_candles
    if vix is not None and vix.provider_token is not None:
        pipe.add_feed(vix)  # India VIX: 1m bars only, no engines (one feed for all underlyings)
        tokens[vix.provider_token] = vix.instrument_id
    stocks = heavyweight_feeds(ins, s.heavyweight_list)
    for st in stocks:
        pipe.add_feed(st, ticks=False)  # heavyweight stock: 1m bars only (Ghost Map X-10 input)
        tokens[st.provider_token] = st.instrument_id  # type: ignore[index]
    # futures, indices, then VIX: the (re)connect backfill and EOD reconcile set. Futures first so
    # an index's engines rebuild with that minute range's futures volume already stored
    history_feeds = [f for p in plans for f in (p.future, p.next_future) if f is not None]
    history_feeds += [p.index for p in plans]
    if vix is not None:
        history_feeds.append(vix)
    history_feeds += stocks
    planners = {p.index.instrument_id: p.planner for p in plans if p.planner is not None}
    client = KiteClient(s.kite_api_key, s.kite_api_secret, token)
    # official closes (previous close for quotes and context): indices and VIX, not the futures
    close_feeds = [p.index for p in plans] + ([vix] if vix is not None else [])

    async def store_closes(days: int) -> None:
        for i in close_feeds:
            try:
                n = await asyncio.to_thread(store_session_closes, db, client, i, cal, days)
                log.info("official closes for %s: %d days", i.instrument_id, n)
            except ProviderError as e:
                log.warning("official closes failed for %s: %s", i.instrument_id, e)

    await store_closes(CLOSES_BACKFILL_DAYS)
    stop = asyncio.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        asyncio.get_running_loop().add_signal_handler(sig, stop.set)

    async def apply_window(add: list[Instrument], remove: list[Instrument]) -> None:
        for o in add:
            if o.instrument_id not in pipe.feeds and o.provider_token is not None:
                pipe.add_feed(o)  # option 1m bars from ticks; no engines
            if o.provider_token is not None:
                tokens[o.provider_token] = o.instrument_id
        try:
            await stream.update(
                [o.provider_token for o in add if o.provider_token is not None],
                [o.provider_token for o in remove if o.provider_token is not None],
            )
        except ProviderError as e:
            log.warning("option window update failed: %s", e)
        for o in remove:  # unsubscribed: keep the recorded data, stop mapping ticks
            tokens.pop(o.provider_token or -1, None)
        log.info("option window: +%d -%d contracts", len(add), len(remove))

    def on_frame(res: FrameResult) -> None:
        if res.heartbeat:
            pipe.watchdog.beat(pipe.clock())
        pipe.state["bad_packets"] += len(res.errors)
        for t in res.ticks:
            iid = tokens.get(t.token)
            if iid is not None:
                pipe.handle_tick(iid, t)
                planner = planners.get(iid)  # each window follows its own index's spot
                if planner is not None:
                    delta = planner.update(t.ltp)  # re-centre when the ATM strike moves
                    if delta is not None:
                        asyncio.get_running_loop().create_task(apply_window(*delta))

    async def on_status(state: str, detail: str) -> None:
        pipe.state.update(connected=state == "connected", detail=detail)
        if state == "auth_expired":
            pipe.state["auth_expired"] = True
            stop.set()
        if state == "connected" and not catch_up_task:  # one catch-up at a time
            # in the background: awaiting it here kept the socket unread for the whole backfill and
            # rebuild, Kite dropped the connection, and every reconnect started it again
            catch_up_task.add(asyncio.get_running_loop().create_task(catch_up(utcnow())))
        pipe.write_status()

    catch_up_task: set[asyncio.Task[None]] = set()

    async def catch_up(connected_at: datetime) -> None:
        """(Re)connect: fill the gap from historical 1m and rebuild the engines once; then re-fetch
        the minute the connection opened in (its live bar only has the ticks after the connect)."""
        try:
            filled = 0
            for i in history_feeds:
                try:
                    n = await asyncio.to_thread(backfill_gap, pipe, client, i, cal)
                    log.info("backfilled %d bars for %s", n, i.instrument_id)
                    filled += n
                except ProviderError as e:
                    log.warning("backfill failed: %s", e)
            if filled:
                await asyncio.to_thread(pipe.rebuild_engines)
            m = minute_floor(connected_at)
            wait = (m + timedelta(minutes=1) - utcnow()).total_seconds() + HEAL_AFTER_S
            await asyncio.sleep(max(wait, 0.0))
            healed = 0
            for i in history_feeds:
                try:
                    lo = max(m, cal.session_bounds(cal.session_date(m))[0])
                    hi = m + timedelta(minutes=1)
                    if lo < hi:
                        healed += await asyncio.to_thread(
                            reconcile_range, pipe, client, i, cal, lo, hi
                        )
                except ProviderError as e:
                    log.warning("re-fetch of the connect minute failed: %s", e)
            if healed:
                log.info("connect minute %s re-fetched: %d bars corrected", m, healed)
                await asyncio.to_thread(pipe.rebuild_engines)
        finally:
            catch_up_task.clear()

    stream = KiteStream(s.kite_api_key, token, list(tokens), on_frame, on_status)
    reconciled_day = None
    morning_day = None

    async def ticker() -> None:
        nonlocal reconciled_day, morning_day
        while not stop.is_set():
            pipe.state["reconnects"] = stream.reconnects
            await asyncio.to_thread(pipe.write_status)
            local: datetime = utcnow().astimezone(IST)
            today = local.date()
            if (local.hour, local.minute) >= MORNING_FROM and morning_day != today:
                # the previous session once more: Kite may have corrected its history overnight
                morning_day = today
                prev = previous_session(cal, today)
                for i in history_feeds:
                    try:
                        n = await asyncio.to_thread(reconcile_day, pipe, client, i, cal, prev)
                        log.info(
                            "morning reconcile %s %s: %d revised bars", i.instrument_id, prev, n
                        )
                    except ProviderError as e:
                        log.warning("morning reconcile failed: %s", e)
            if (local.hour, local.minute) >= RECONCILE_AFTER and reconciled_day != local.date():
                reconciled_day = local.date()
                for i in history_feeds:
                    try:
                        n = await asyncio.to_thread(reconcile_day, pipe, client, i, cal)
                        log.info("EOD reconcile %s: %d revised bars", i.instrument_id, n)
                    except ProviderError as e:
                        log.warning("reconcile failed: %s", e)
                await store_closes(7)
            try:
                await asyncio.wait_for(stop.wait(), 2.0)
            except TimeoutError:
                pass

    log.info("collector started: %s", sorted(tokens.values()))
    await asyncio.gather(stream.run(stop), ticker())
    pipe.finish()
    pipe.write_status()
    return 3 if pipe.state["auth_expired"] else 0

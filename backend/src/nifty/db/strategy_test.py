"""Runs the strategy test over the stored 1m bars of an index (see `nifty.analytics.strategy_test`)."""

from collections.abc import Callable, Sequence
from datetime import timedelta
from functools import partial
from typing import Any

from sqlalchemy import Connection

from nifty.analytics.research import split_sessions
from nifty.analytics.strategy_test import (
    EXITS,
    FIXED_HOLD,
    SWING_HOLD,
    ZONE_FILTERS,
    Buffer,
    Ladder,
    Signal,
    atr_series,
    candle_twin,
    filter_row,
    ghost_map_trades,
    judge,
    keep_days,
    label_candidates,
    ladder_scalp_trades,
    ladder_trades,
    ladder_twin,
    orb_vwap_signals,
    prev_day_signals,
    random_expectancies,
    rescore_row,
    scalp_map_trades,
    scalp_stats,
    scorecard,
    sessions_index,
    simulate,
    vwap_pullback_signals,
    weighted_sessions,
    zone_ok,
    zone_signals,
)
from nifty.contracts import TradeRecord
from nifty.db.bars import read_bars
from nifty.db.fut_flow import fut_flow_for
from nifty.db.fut_oi import oi_iv_for
from nifty.db.fut_volume import fut_volume_for
from nifty.db.instruments import find_instrument
from nifty.db.stocks import stock_days, stocks_for
from nifty.engines.base import load_builtin_engines
from nifty.engines.ladder.parity import zone_accuracy
from nifty.engines.runner import run_batch
from nifty.marketdata.resample import resample
from nifty.marketdata.validation import validate_bars
from nifty.timeutil import Calendar
from nifty.underlyings import of_instrument

TF_MIN = {"1m": 1, "3m": 3, "5m": 5, "10m": 10, "15m": 15, "30m": 30, "1h": 60}


def _twin(
    sim: Callable[[Signal, str, str], TradeRecord | None], rule: str, s: Signal, _r: TradeRecord
) -> TradeRecord | None:
    """A random trade with the same exit rule as the strategy it is compared with."""
    return sim(s, rule, "random")


def run(
    conn: Connection, symbol: str, tf: str, cost: float, seed: int = 7,
    nvs_params: dict[str, Any] | None = None, collect: dict[str, Any] | None = None,
    min_stop: float | None = None,
) -> dict[str, Any]:  # fmt: skip
    """`nvs_params` override NVS settings on top of the underlying's (e.g. {"use_rsi": false}).
    `collect` (optional) receives `bars`, `sess`, each strategy's trades under `trades` and its
    skip counts under `skips`. `min_stop` (C18): computed stops tighter than it are skipped (NVS's
    own trades too, by their initial stop), the fixed stop is widened to it."""
    load_builtin_engines()
    cal = Calendar.load()
    ins = find_instrument(conn, symbol)
    if ins is None:
        raise ValueError(f"unknown symbol {symbol!r}")
    ok, _ = validate_bars(read_bars(conn, ins.instrument_id, "1m", None, None), cal)
    ov = of_instrument(ins).engine_overrides
    nvs = run_batch(
        "pine.nvs_scalper",
        {**ov.get("pine.nvs_scalper", {}), **(nvs_params or {})},
        ok,
        tf,
        instrument=ins,
        calendar=cal,
        proxy_volume_1m=fut_volume_for(conn, ins, ok, cal),
    )
    balu = run_batch(
        "pine.balu_zone", ov.get("pine.balu_zone", {}), ok, tf, instrument=ins, calendar=cal
    )
    bars = nvs.bars
    assert [b.bar_start_utc for b in bars] == [b.bar_start_utc for b in balu.bars]
    sess = sessions_index(bars, cal.session_date)
    atr = atr_series(bars)
    at = {b.bar_start_utc: i for i, b in enumerate(bars)}
    iid = ins.instrument_id
    bar = timedelta(minutes=TF_MIN[tf])

    def sim(
        sig: Signal, rule: str, eid: str, hold: int = 1, skips: dict[str, int] | None = None
    ) -> TradeRecord | None:
        return simulate(bars, sess, sig, rule, atr, cost, eid, iid, hold, min_stop, skips)  # type: ignore[arg-type]

    results = []
    if collect is not None:
        collect.update(bars=bars, sess=sess, ok=ok, ins=ins, cal=cal, trades={}, skips={})
    # NVS with its own exits; its random twin holds each random trade as long as the real one
    # NVS's initial stop is its `nvs:<signal>:stop` overlay; R = net / (entry - initial stop)
    init_stop = {o.id: o.p0 for o in nvs.overlays if o.id.endswith(":stop") and o.p0 is not None}
    own: list[TradeRecord] = []
    own_skips: dict[str, int] = {}
    for nt in nvs.trades:
        sl = init_stop.get(f"nvs:{(nt.signal_bar_start or nt.entry_time).isoformat()}:stop")
        risk = abs(nt.entry_px - sl) if sl is not None else None
        if min_stop is not None and risk is not None and risk < min_stop:
            own_skips["min_stop"] = own_skips.get("min_stop", 0) + 1
            continue
        net = nt.gross_pts - cost
        own.append(nt.model_copy(update={
            "cost_pts": cost, "net_pts": net,
            "r_multiple": net / risk if risk else None,
            "flags": [*nt.flags, f"risk_pts={risk:.2f}"] if risk else nt.flags,
        }))  # fmt: skip
    rand = random_expectancies(
        own, bars, sess, cal.session_date, lambda s, r: sim(s, "hold", "random", r.bars_held), seed
    )
    results.append(
        judge("nvs (own exits)", own, bars, sess, cal.session_date, bar * 40, rand, seed)
    )
    if collect is not None:
        collect["trades"]["nvs (own exits)"] = (own, bar * 40)
        collect["skips"]["nvs (own exits)"] = own_skips
    nvs_sig = [
        Signal(at[t.signal_bar_start], t.side) for t in nvs.trades if t.signal_bar_start in at
    ]
    zone_sig = zone_signals(bars, dict(balu.plots))
    for name, sigs, eid in (
        ("nvs entries", nvs_sig, "pine.nvs_scalper"),
        ("balu zone held", zone_sig, "pine.balu_zone"),
    ):
        for rule in EXITS:
            sk: dict[str, int] = {}
            trades = [t for s in sigs if (t := sim(s, rule, eid, 1, sk)) is not None]
            rand = random_expectancies(
                trades,
                bars,
                sess,
                cal.session_date,
                partial(_twin, sim, rule),
                seed,
            )
            hold = FIXED_HOLD if rule == "fixed" else SWING_HOLD
            if collect is not None:
                collect["trades"][f"{name} + {rule} exit"] = (trades, bar * hold)
                collect["skips"][f"{name} + {rule} exit"] = sk
            results.append(
                judge(
                    f"{name} + {rule} exit",
                    trades,
                    bars,
                    sess,
                    cal.session_date,
                    bar * hold,
                    rand,
                    seed,
                )
            )
    days = sorted(set(sess))
    return {
        "symbol": ins.tradingsymbol,
        "nvs_params": nvs_params or {},
        "instrument_id": iid,
        "timeframe": tf,
        "cost_pts": cost,
        "seed": seed,
        "sessions": len(days),
        "first": days[0].isoformat() if days else None,
        "last": days[-1].isoformat() if days else None,
        "bars": len(bars),
        "strategies": results,
    }


LADDER_VARIANTS: list[tuple[str, dict[str, Any]]] = [
    ("ladder D, target 1.7R", {}),
    ("ladder D, target next level", {"target": "next"}),
    ("ladder D, target zone to zone (GTI F29)", {"target": "zone"}),
    ("ladder D + 4H, target 1.7R", {"tfs": ("1d", "4h")}),
    ("ladder D, entries from 09:20, 1.7R", {"first_entry_min": 5}),
    ("ladder D Supply/Demand only, 1.7R", {"zones": ("supply", "demand")}),
    ("ladder D Targets only, 1.7R", {"zones": ("supply_target", "demand_target")}),
]


def run_ladder(
    conn: Connection, symbol: str, cost: float, seed: int = 7, tf: str = "3m",
    min_stop: float | None = None,
) -> dict[str, Any]:  # fmt: skip
    """Vendor zone rules on the ladder engine (`pine.ladder_zones`), see `ladder_trades`."""
    load_builtin_engines()
    cal = Calendar.load()
    ins = find_instrument(conn, symbol)
    if ins is None:
        raise ValueError(f"unknown symbol {symbol!r}")
    ok, _ = validate_bars(read_bars(conn, ins.instrument_id, "1m", None, None), cal)
    eid = "pine.ladder_zones"
    res = run_batch(eid, {"ladder_4h": True}, ok, tf, instrument=ins, calendar=cal)
    bars = res.bars
    sess = sessions_index(bars, cal.session_date)
    ladders = [
        Ladder(
            e.bar_start_utc,
            e.payload["tf"],
            e.payload["anchor_pts"],
            {k: (v[0], v[1]) for k, v in e.payload["zones"].items()},
        )
        for e in res.events
        if e.event_type == "ladder"
    ]
    iid = ins.instrument_id
    ohlc: dict[str, list[float]] = {}
    for b, d in zip(bars, sess, strict=True):
        k = d.isoformat()
        x = ohlc.get(k)
        if x is None:
            ohlc[k] = [b.open, b.high, b.low, b.close]
        else:
            x[1], x[2], x[3] = max(x[1], b.high), min(x[2], b.low), b.close
    gate = zone_accuracy(sorted(ohlc), ohlc)

    def opened(d: Any) -> Any:
        return cal.session_bounds(d)[0]

    results = []
    for name, kw in LADDER_VARIANTS:
        sk: dict[str, int] = {}
        trades = ladder_trades(
            bars, sess, ladders, cost, eid, iid, session_open=opened, tag=name,
            min_stop=min_stop, skips=sk, **kw,
        )  # fmt: skip
        rand = random_expectancies(
            trades, bars, sess, cal.session_date,
            lambda s, r: ladder_twin(bars, sess, s, r, cost, iid), seed,
        )  # fmt: skip
        res_j = judge(name, trades, bars, sess, cal.session_date, timedelta(hours=7), rand, seed)
        res_j["scorecard"] = scorecard(
            trades, sess, cal.session_date, res_j["random_share_at_least_as_good"], gate["passed"]
        )
        res_j.update(trades=trades, skips=sk, sess=sess)
        results.append(res_j)
    days = sorted(set(sess))
    with_ladder = len({cal.session_date(x.start) for x in ladders if x.tf == "1d"})
    return {
        "symbol": ins.tradingsymbol,
        "instrument_id": iid,
        "timeframe": tf,
        "cost_pts": cost,
        "seed": seed,
        "sessions": len(days),
        "first": days[0].isoformat() if days else None,
        "last": days[-1].isoformat() if days else None,
        "bars": len(bars),
        "note": (
            f"Ladder: {with_ladder} sessions have a daily ladder (the first ~20 sessions warm up "
            "the ATR). Benchmark: +1.5R per trade after the 3-point cost. **Avg R** is net points "
            "divided by the initial risk (entry to the zone's far edge)."
        ),
        "zone_accuracy": gate,
        "strategies": results,
    }


def run_zone_filter(
    conn: Connection, symbol: str, tf: str, cost: float, seed: int = 7
) -> dict[str, Any]:
    """NVS / Balu strategy-test trades filtered by the daily ladder (`zone_ok`)."""
    c: dict[str, Any] = {}
    run(conn, symbol, tf, cost, seed, collect=c)
    bars, sess, cal = c["bars"], c["sess"], c["cal"]
    lad = run_batch("pine.ladder_zones", {}, c["ok"], tf, instrument=c["ins"], calendar=cal).events
    by_day = {
        cal.session_date(e.bar_start_utc): Ladder(
            e.bar_start_utc, "1d", e.payload["anchor_pts"],
            {k: (v[0], v[1]) for k, v in e.payload["zones"].items()},
        )
        for e in lad
        if e.event_type == "ladder" and e.payload["tf"] == "1d"
    }  # fmt: skip
    at = {b.bar_start_utc: i for i, b in enumerate(bars)}
    days = sorted(by_day)
    assign = split_sessions(days)

    def heldout(t: TradeRecord) -> bool:
        return assign.get(cal.session_date(t.entry_time)) == "eval"

    rows = []
    for name, (trades, _hold) in c["trades"].items():
        base = [
            t for t in trades
            if t.signal_bar_start in at and sess[at[t.signal_bar_start]] in by_day
        ]  # fmt: skip
        for mode in ZONE_FILTERS:
            kept = [
                t for t in base
                if zone_ok(bars, sess, at[t.signal_bar_start], t.side,
                           by_day[sess[at[t.signal_bar_start]]], mode)
            ]  # fmt: skip
            rows.append(filter_row(name, mode, base, kept, heldout, seed))
    return {
        "symbol": c["ins"].tradingsymbol, "timeframe": tf, "cost_pts": cost,
        "sessions": len(days), "first": days[0].isoformat() if days else None,
        "last": days[-1].isoformat() if days else None, "rows": rows,
    }  # fmt: skip


SCALP_TFS = ("1m", "3m")
SCALP_ZONES = {
    "inner": ("supply", "demand"),
    "all": ("supply_target", "supply", "demand", "demand_target"),
}


def run_ladder_scalp(
    conn: Connection,
    symbol: str,
    cost: float,
    seed: int = 7,
    *,
    tfs: tuple[str, ...] = SCALP_TFS,
    triggers: tuple[str, ...] = ("touch", "reject"),
    targets: tuple[str, ...] = ("r1", "r2"),
    zones: tuple[str, ...] = ("inner", "all"),
    bufs: tuple[Buffer, ...] = (Buffer(2.0), Buffer(1.0), Buffer(0.0, 0.5)),
    min_stop: float | None = None,
) -> list[dict[str, Any]]:
    """C16b grid: one row per tf x trigger x target x zones x buffer; the first buffer is the main
    one, the others are sensitivity rows. One result per timeframe."""
    load_builtin_engines()
    cal = Calendar.load()
    ins = find_instrument(conn, symbol)
    if ins is None:
        raise ValueError(f"unknown symbol {symbol!r}")
    ok, _ = validate_bars(read_bars(conn, ins.instrument_id, "1m", None, None), cal)
    eid, iid = "pine.ladder_zones", ins.instrument_id
    runs = []
    for tf in tfs:
        res = run_batch(eid, {}, ok, tf, instrument=ins, calendar=cal)
        bars = res.bars
        sess = sessions_index(bars, cal.session_date)
        atr = atr_series(bars)
        ladders = [
            Ladder(e.bar_start_utc, e.payload["tf"], e.payload["anchor_pts"],
                   {k: (v[0], v[1]) for k, v in e.payload["zones"].items()})
            for e in res.events if e.event_type == "ladder"
        ]  # fmt: skip
        rows = []
        for trig in triggers:
            for tgt in targets:
                for zs in zones:
                    for bi, buf in enumerate(bufs):
                        name = f"{trig} / {tgt} / {zs} / buf {buf.label}"
                        trades, skips = ladder_scalp_trades(
                            bars, sess, ladders, atr, cost, eid, iid, trigger=trig,  # type: ignore[arg-type]
                            target=tgt, zones=SCALP_ZONES[zs], buf=buf, tag=name,  # type: ignore[arg-type]
                            min_stop=min_stop,
                        )  # fmt: skip
                        rand = random_expectancies(
                            trades, bars, sess, cal.session_date,
                            partial(_scalp_twin, bars, sess, atr, buf, tgt, cost, iid, min_stop),
                            seed,
                        )  # fmt: skip
                        j = judge(name, trades, bars, sess, cal.session_date,
                                  timedelta(hours=7), rand, seed)  # fmt: skip
                        share = j["random_share_at_least_as_good"]
                        rows.append({
                            "name": name, "key": (trig, tgt, zs), "buf": buf.label,
                            "sensitivity": bi > 0, "n_trades": len(trades), "skips": skips,
                            "random_share": share, "random_avg_pts": j["random_avg_pts"],
                            "scorecard": scorecard(trades, sess, cal.session_date, share),
                            "stats": scalp_stats(trades), "trades": trades, "sess": sess,
                        })  # fmt: skip
        days = sorted(set(sess))
        runs.append({
            "symbol": ins.tradingsymbol, "timeframe": tf, "cost_pts": cost,
            "sessions": len(days), "first": days[0].isoformat(), "last": days[-1].isoformat(),
            "rows": rows,
        })  # fmt: skip
    _confirm(runs)
    return runs


def _scalp_twin(
    bars: Any, sess: Any, atr: Any, buf: Buffer, tgt: str, cost: float, iid: str,
    min_stop: float | None, s: Signal, r: TradeRecord,
) -> TradeRecord | None:  # fmt: skip
    return candle_twin(bars, sess, s, r, atr, buf, tgt, cost, iid, min_stop)


def _confirm(runs: list[dict[str, Any]]) -> None:
    """A pass is confirmed when a neighbour (same version on another timeframe, or the same row
    with another buffer) has a positive average net."""
    rows = [(r["timeframe"], x) for r in runs for x in r["rows"]]
    for tf, x in rows:
        x["confirmed"] = any(
            y["key"] == x["key"]
            and ((t != tf) == (y["buf"] == x["buf"]))  # other tf + same buf, or same tf + other buf
            and (y["scorecard"]["avg_net_pts"] or 0) > 0
            for t, y in rows
        )


RESCORE_TFS = ("3m", "5m", "15m")
MIN_STOP_SWEEP = (10.0, 15.0, 20.0)


def _adjacent(seq: Sequence[Any], a: Any, b: Any) -> bool:
    return a in seq and b in seq and abs(seq.index(a) - seq.index(b)) == 1


def run_rescore(
    conn: Connection, symbol: str, cost: float, seed: int = 7, *,
    tfs: tuple[str, ...] = RESCORE_TFS, min_stops: tuple[float, ...] = MIN_STOP_SWEEP,
    ladder_min_stop: float = 15.0, ladder: bool = True,
) -> dict[str, Any]:  # fmt: skip
    """C18: NVS / Balu strategies x timeframe x min-stop under v1 and v2, plus the C16 / C16b
    ladder rows at `ladder_min_stop`. One table per timeframe, then the ladder table."""
    tables, nvs_rows, meta = [], [], {}
    for tf in tfs:
        rows = []
        for ms in min_stops:
            c: dict[str, Any] = {}
            res = run(conn, symbol, tf, cost, seed, collect=c, min_stop=ms)
            share = {x["name"]: x["random_share_at_least_as_good"] for x in res["strategies"]}
            meta = res
            for strat, (trades, _hold) in c["trades"].items():
                rows.append(rescore_row(
                    f"{strat} · min-stop {ms:g}", trades, c["skips"].get(strat, {}), c["sess"],
                    c["cal"].session_date, share[strat], cost, strat=strat, tf=tf, min_stop=ms,
                ))  # fmt: skip
        rows.sort(key=lambda x: (x["strat"], x["min_stop"]))
        nvs_rows += rows
        tables.append({"title": f"NVS and Balu, {tf}", "first_col": "Strategy", "rows": rows})
    ms_sorted, tf_list = sorted(min_stops), list(tfs)
    label_candidates(
        nvs_rows,
        lambda x, y: y["strat"] == x["strat"]
        and ((y["min_stop"] == x["min_stop"] and _adjacent(tf_list, x["tf"], y["tf"]))
             or (y["tf"] == x["tf"] and _adjacent(ms_sorted, x["min_stop"], y["min_stop"]))),
    )  # fmt: skip
    if ladder:
        tables.append(_ladder_rescore(conn, symbol, cost, seed, ladder_min_stop))
    return {
        "symbol": meta["symbol"], "cost_pts": cost, "sessions": meta["sessions"],
        "first": meta["first"], "last": meta["last"], "tables": tables,
    }  # fmt: skip


def _ladder_rescore(
    conn: Connection, symbol: str, cost: float, seed: int, ms: float
) -> dict[str, Any]:
    """C16 (3m, zone stop) and C16b main rows (1m/3m, candle stop, 2-pt buffer) at one min-stop."""
    cal = Calendar.load()
    rows = []
    c16 = run_ladder(conn, symbol, cost, seed, min_stop=ms)
    for s in c16["strategies"]:
        rows.append(rescore_row(
            f"C16 {s['name']} (3m)", s["trades"], s["skips"], s["sess"], cal.session_date,
            s["random_share_at_least_as_good"], cost, key=None, tf="3m",
        ))  # fmt: skip
    for r in run_ladder_scalp(conn, symbol, cost, seed, bufs=(Buffer(2.0),), min_stop=ms):
        for x in r["rows"]:
            rows.append(rescore_row(
                f"C16b {x['name']} ({r['timeframe']})", x["trades"], x["skips"], x["sess"],
                cal.session_date, x["random_share"], cost, key=x["key"], tf=r["timeframe"],
            ))  # fmt: skip
    label_candidates(rows, lambda x, y: x["key"] is not None and y["key"] == x["key"])
    return {"title": f"GTI ladder (C16 / C16b), min-stop {ms:g}", "first_col": "Version",
            "rows": rows}  # fmt: skip


CLASSIC = ("orb15 + vwap", "prev day break", "prev day reject", "vwap pullback")


def run_classic(
    conn: Connection, symbol: str, cost: float, seed: int = 7, *,
    tfs: tuple[str, ...] = RESCORE_TFS, min_stops: tuple[float, ...] = MIN_STOP_SWEEP,
) -> dict[str, Any]:  # fmt: skip
    """C19: classic Nifty setups x EXITS x timeframe x min-stop, judged by v1 and v2 (same cost,
    random twin and report as C18)."""
    cal = Calendar.load()
    ins = find_instrument(conn, symbol)
    if ins is None:
        raise ValueError(f"unknown symbol {symbol!r}")
    ok, _ = validate_bars(read_bars(conn, ins.instrument_id, "1m", None, None), cal)
    iid = ins.instrument_id
    fut = fut_volume_for(conn, ins, ok, cal) or {}
    tables, all_rows, days = [], [], []
    n_weighted = 0
    for tf in tfs:
        bars = [b for b in resample(ok, tf, cal) if b.finalized] if tf != "1m" else list(ok)
        sess = sessions_index(bars, cal.session_date)
        days = sorted(set(sess))
        atr = atr_series(bars)
        sigs = {
            "orb15 + vwap": orb_vwap_signals(
                bars, sess, lambda d: cal.session_bounds(d)[0], fut_1m=fut
            ),
            "prev day break": prev_day_signals(bars, sess, "break"),
            "prev day reject": prev_day_signals(bars, sess, "reject"),
            "vwap pullback": vwap_pullback_signals(bars, sess, fut),
        }
        n_weighted = weighted_sessions(bars, sess, fut)
        rows = []
        for setup in CLASSIC:
            for rule in EXITS:
                for ms in min_stops:
                    sim = partial(_classic_sim, bars, sess, atr, rule, ms, cost, iid)
                    sk: dict[str, int] = {}
                    trades = [t for x in sigs[setup] if (t := sim(x, setup, sk)) is not None]
                    rand = random_expectancies(
                        trades, bars, sess, cal.session_date, partial(_classic_twin, sim), seed
                    )
                    hold = FIXED_HOLD if rule == "fixed" else SWING_HOLD
                    j = judge(setup, trades, bars, sess, cal.session_date,
                              timedelta(minutes=TF_MIN[tf] * hold), rand, seed)  # fmt: skip
                    rows.append(rescore_row(
                        f"{setup} + {rule} exit · min-stop {ms:g}", trades, sk, sess,
                        cal.session_date, j["random_share_at_least_as_good"], cost,
                        strat=f"{setup} + {rule}", tf=tf, min_stop=ms,
                    ))  # fmt: skip
        all_rows += rows
        tables.append({"title": f"Classic setups, {tf}", "first_col": "Strategy", "rows": rows})
    ms_sorted, tf_list = sorted(min_stops), list(tfs)
    label_candidates(
        all_rows,
        lambda x, y: y["strat"] == x["strat"]
        and ((y["min_stop"] == x["min_stop"] and _adjacent(tf_list, x["tf"], y["tf"]))
             or (y["tf"] == x["tf"] and _adjacent(ms_sorted, x["min_stop"], y["min_stop"]))),
    )  # fmt: skip
    return {
        "symbol": ins.tradingsymbol, "cost_pts": cost, "sessions": len(days),
        "first": days[0].isoformat() if days else None,
        "last": days[-1].isoformat() if days else None, "tables": tables,
        "note": f"VWAP: weighted by NIFTY futures volume on {n_weighted} of {len(days)} sessions "
                "(the only ones with stored futures minutes); TWAP on the rest, as NVS does.",
    }  # fmt: skip


def _classic_sim(
    bars: Any, sess: Any, atr: Any, rule: str, ms: float, cost: float, iid: str,
    sig: Signal, eid: str, sk: dict[str, int] | None = None,
) -> TradeRecord | None:  # fmt: skip
    return simulate(bars, sess, sig, rule, atr, cost, eid, iid, 1, ms, sk)  # type: ignore[arg-type]


def _classic_twin(
    sim: Callable[..., TradeRecord | None], s: Signal, _r: TradeRecord
) -> TradeRecord | None:
    return sim(s, "random")


def run_balu_v3(
    conn: Connection, symbol: str, cost: float, tf: str = "5m", seed: int = 7
) -> dict[str, Any]:
    """Balu v3 (phase 1) variants and Balu v2.2 signals under one yardstick (`balu_v3_test`)."""
    from collections import Counter

    from nifty.analytics.balu_v3_test import fixed_r_trades, row, v3_trades

    load_builtin_engines()
    cal = Calendar.load()
    ins = find_instrument(conn, symbol)
    if ins is None:
        raise ValueError(f"unknown symbol {symbol!r}")
    ok, _ = validate_bars(read_bars(conn, ins.instrument_id, "1m", None, None), cal)
    ov = of_instrument(ins).engine_overrides.get("pine.balu_zone", {})
    iid = ins.instrument_id
    v2 = run_batch("pine.balu_zone", ov, ok, tf, instrument=ins, calendar=cal)
    bars = v2.bars
    sess = sessions_index(bars, cal.session_date)
    atr = atr_series(bars)
    at = {b.bar_start_utc: i for i, b in enumerate(bars)}
    rows: list[dict[str, Any]] = []
    no_trade: Counter[str] = Counter()
    for name, extra in (
        ("v3: sweep + reclaim at a zone, target next fresh level", {}),
        ("v3, target any level on the chart", {"target_fresh_only": False}),
        ("v3, projected zones allowed too", {"allow_projected_zones": True}),
    ):
        res = run_batch("research.balu_v3", {**ov, **extra}, ok, tf, instrument=ins, calendar=cal)
        assert [b.bar_start_utc for b in res.bars] == [b.bar_start_utc for b in bars]
        trades, sk = v3_trades(bars, sess, res.events, cost, "research.balu_v3", iid)
        rows.append(row(name, trades, sk, bars, sess, cal.session_date, cost, seed))
        if not extra:
            no_trade.update(
                e.payload["reason"].split(":")[0] if e.payload["reason"].startswith("Target")
                else e.payload["reason"].replace(e.payload["level"], "<level>")
                for e in res.events if e.payload.get("kind") == "no_trade"
            )  # fmt: skip

    def ev_sigs(kinds: dict[str, str]) -> list[Signal]:
        return [
            Signal(at[e.bar_start_utc], kinds[e.payload["kind"]])  # type: ignore[arg-type]
            for e in v2.events
            if e.event_type == "alert" and e.payload.get("kind") in kinds
        ]

    for name, sigs in (
        ("v2.2 zone held", zone_signals(bars, dict(v2.plots))),
        ("v2.2 confirmed zone sweep", ev_sigs({"sweep_demand": "long", "sweep_supply": "short"})),
        ("v2.2 buy/sell pressure (today's badge)",
         ev_sigs({"press_buy": "long", "press_sell": "short"})),
    ):  # fmt: skip
        trades, sk = fixed_r_trades(bars, sess, sigs, atr, cost, "pine.balu_zone", iid, name)
        rows.append(row(name, trades, sk, bars, sess, cal.session_date, cost, seed))
    days = sorted(set(sess))
    return {
        "symbol": ins.tradingsymbol, "timeframe": tf, "cost_pts": cost, "seed": seed,
        "sessions": len(days), "first": days[0].isoformat(), "last": days[-1].isoformat(),
        "rows": rows, "no_trade": no_trade.most_common(),
    }  # fmt: skip


def _hold_twin(
    bars: Any, sess: Any, atr: Any, cost: float, iid: str, s: Signal, r: TradeRecord
) -> TradeRecord | None:
    """Random twin of an engine trade: random bar and side, held as many bars as the real one."""
    return simulate(bars, sess, s, "hold", atr, cost, "random", iid, r.bars_held)


def run_scalp_map(
    conn: Connection, symbol: str, cost: float, sets: Sequence[tuple[str, dict[str, Any]]],
    tf: str = "3m", seed: int = 7,
) -> dict[str, Any]:  # fmt: skip
    """research.scalp_map at its defaults and per switch set, each twice: price only (every
    session, no futures flow) and with futures flow (only the sessions that have it)."""
    from collections import Counter

    from nifty.engines.scalp_map.engine import ScalpMapParams

    load_builtin_engines()
    runs = [("defaults", {}), *sets]
    for _, params in runs:
        ScalpMapParams.model_validate(params)  # an unknown setting fails before any run
    cal = Calendar.load()
    ins = find_instrument(conn, symbol)
    if ins is None:
        raise ValueError(f"unknown symbol {symbol!r}")
    ok, _ = validate_bars(read_bars(conn, ins.instrument_id, "1m", None, None), cal)
    flow = fut_flow_for(conn, ins, ok, cal, "volume") or {}
    flow_days = {cal.session_date(m) for m in flow}
    eid, iid = "research.scalp_map", ins.instrument_id
    rows: list[dict[str, Any]] = []
    for name, params in runs:
        for mode, ff in (("price only", None), ("futures flow", flow)):
            if ff is not None and not flow_days:
                continue
            # every session runs (real previous days, warmed zones); flow rows judge flow days only
            res = run_batch(eid, params, ok, tf, instrument=ins, calendar=cal, fut_flow_1m=ff)
            bars, sess = res.bars, sessions_index(res.bars, cal.session_date)
            trades = scalp_map_trades(res.trades, res.events, cost)
            if ff is not None:
                bars, sess, trades = keep_days(bars, sess, trades, flow_days, cal.session_date)
            atr = atr_series(bars)
            rand = random_expectancies(trades, bars, sess, cal.session_date,
                                       partial(_hold_twin, bars, sess, atr, cost, iid), seed)  # fmt: skip
            j = judge(f"{name} ({mode})", trades, bars, sess, cal.session_date,
                      timedelta(minutes=60), rand, seed)  # fmt: skip
            j["scorecard"] = scorecard(
                trades, sess, cal.session_date, j["random_share_at_least_as_good"]
            )
            setups = Counter(f.split("=", 1)[1] for t in trades for f in t.flags
                             if f.startswith("setup="))  # fmt: skip
            j.update(set=name, mode=mode, params=params, sessions=len(set(sess)),
                     setups=dict(setups))  # fmt: skip
            rows.append(j)
    days = sorted({cal.session_date(b.bar_start_utc) for b in ok})
    return {
        "symbol": ins.tradingsymbol, "timeframe": tf, "cost_pts": cost, "seed": seed,
        "sessions": len(days), "first": days[0].isoformat() if days else None,
        "last": days[-1].isoformat() if days else None, "flow_sessions": len(flow_days),
        "rows": rows,
    }  # fmt: skip


# Ghost Map's "each setup" run: the day rules that let one setup's trade block another's are off
# (one side, the two-trade cap, the big-win lock); one position at a time stays.
EACH_SETUP: dict[str, Any] = {"one_side": False, "max_trades": 99, "big_win_opt": 1e9,
                              "big_win_r": 1e9}  # fmt: skip


def run_ghost_map(
    conn: Connection, symbol: str, cost: float, sets: Sequence[tuple[str, dict[str, Any]]],
    tf: str = "3m", seed: int = 7,
) -> dict[str, Any]:  # fmt: skip
    """research.ghost_map at its defaults (GTI's day rules), as "each setup" (one side per day and
    the two-trade cap off, so every setup gets its trades) and per switch set, each twice: price
    only (every session, proxy colours) and with futures flow (judged on the sessions that have
    it). The "each setup" run is also judged setup by setup."""
    from collections import Counter

    from nifty.engines.ghost_map.engine import GhostMap
    from nifty.engines.ghost_map.params import GhostParams

    load_builtin_engines()
    runs = [("defaults", {}), ("each setup", EACH_SETUP), *sets]
    for _, params in runs:
        GhostParams.model_validate(params)  # an unknown setting fails before any run
    cal = Calendar.load()
    ins = find_instrument(conn, symbol)
    if ins is None:
        raise ValueError(f"unknown symbol {symbol!r}")
    ok, _ = validate_bars(read_bars(conn, ins.instrument_id, "1m", None, None), cal)
    flow = fut_flow_for(conn, ins, ok, cal, "volume") or {}
    flow_days = {cal.session_date(m) for m in flow}
    eid, iid = "research.ghost_map", ins.instrument_id
    # OI / IV exist only where ticks were recorded: load them for those sessions only
    tick_bars = [b for b in ok if cal.session_date(b.bar_start_utc) in flow_days]
    oi_iv = oi_iv_for(conn, ins, tick_bars, cal, "volume")
    # heavyweight stock minutes (X-10): loaded once, only if a run switches X-10 on
    st = stocks_for(conn, ins, ok) if any(GhostMap.needs_stocks(q) for _, q in runs) else {}
    st_days = stock_days(st.get("stocks"), cal.session_date)

    def judged(name: str, mode: str, params: dict[str, Any], trades: list[TradeRecord],
               bars: list[Any], sess: list[Any], setup: str | None = None) -> dict[str, Any]:  # fmt: skip
        atr = atr_series(bars)
        rand = random_expectancies(trades, bars, sess, cal.session_date,
                                   partial(_hold_twin, bars, sess, atr, cost, iid), seed)  # fmt: skip
        j = judge(f"{name} ({mode})", trades, bars, sess, cal.session_date,
                  timedelta(minutes=60), rand, seed)  # fmt: skip
        j["scorecard"] = scorecard(trades, sess, cal.session_date,
                                   j["random_share_at_least_as_good"])  # fmt: skip
        setups = Counter(f.split("=", 1)[1] for t in trades for f in t.flags
                         if f.startswith("setup="))  # fmt: skip
        j.update(set=name, mode=mode, params=params, sessions=len(set(sess)),
                 setups=dict(setups), setup=setup)  # fmt: skip
        return j

    rows: list[dict[str, Any]] = []
    per_setup: list[dict[str, Any]] = []
    for name, params in runs:
        for mode, ff in (("price only", None), ("futures flow", flow)):
            if ff is not None and not flow_days:
                continue
            res = run_batch(eid, params, ok, tf, instrument=ins, calendar=cal, fut_flow_1m=ff,
                            **(oi_iv if ff is not None else {}),
                            **(st if GhostMap.needs_stocks(params) else {}))  # fmt: skip
            bars, sess = res.bars, sessions_index(res.bars, cal.session_date)
            trades = ghost_map_trades(res.trades, cost)
            if ff is not None:
                bars, sess, trades = keep_days(bars, sess, trades, flow_days, cal.session_date)
            if GhostMap.needs_stocks(params):  # X-10 can only arm where stock data exists
                bars, sess, trades = keep_days(bars, sess, trades, st_days, cal.session_date)
            j = judged(name, mode, params, trades, bars, sess)
            rows.append(j)
            if name == "each setup":
                for su in sorted(j["setups"]):
                    sub = [t for t in trades if f"setup={su}" in t.flags]
                    per_setup.append(judged(name, mode, params, sub, bars, sess, su))
    days = sorted({cal.session_date(b.bar_start_utc) for b in ok})
    return {
        "symbol": ins.tradingsymbol, "timeframe": tf, "cost_pts": cost, "seed": seed,
        "sessions": len(days), "first": days[0].isoformat() if days else None,
        "last": days[-1].isoformat() if days else None, "flow_sessions": len(flow_days),
        "rows": rows, "per_setup": per_setup,
    }  # fmt: skip

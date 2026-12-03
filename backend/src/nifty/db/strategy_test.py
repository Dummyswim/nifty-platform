"""Runs the strategy test over the stored 1m bars of an index (see `nifty.analytics.strategy_test`)."""

from collections.abc import Callable
from datetime import timedelta
from functools import partial
from typing import Any

from sqlalchemy import Connection

from nifty.analytics.strategy_test import (
    EXITS,
    FIXED_HOLD,
    SWING_HOLD,
    Signal,
    atr_series,
    judge,
    random_expectancies,
    sessions_index,
    simulate,
    zone_signals,
)
from nifty.contracts import TradeRecord
from nifty.db.bars import read_bars
from nifty.db.fut_volume import fut_volume_for
from nifty.db.instruments import find_instrument
from nifty.engines.base import load_builtin_engines
from nifty.engines.runner import run_batch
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
    nvs_params: dict[str, Any] | None = None,
) -> dict[str, Any]:  # fmt: skip
    """`nvs_params` override NVS settings on top of the underlying's (e.g. {"use_rsi": false})."""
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

    def sim(sig: Signal, rule: str, eid: str, hold: int = 1) -> TradeRecord | None:
        return simulate(bars, sess, sig, rule, atr, cost, eid, iid, hold)  # type: ignore[arg-type]

    results = []
    # NVS with its own exits; its random twin holds each random trade as long as the real one
    own = [
        t.model_copy(update={"cost_pts": cost, "net_pts": t.gross_pts - cost}) for t in nvs.trades
    ]
    rand = random_expectancies(
        own, bars, sess, cal.session_date, lambda s, r: sim(s, "hold", "random", r.bars_held), seed
    )
    results.append(
        judge("nvs (own exits)", own, bars, sess, cal.session_date, bar * 40, rand, seed)
    )
    nvs_sig = [
        Signal(at[t.signal_bar_start], t.side) for t in nvs.trades if t.signal_bar_start in at
    ]
    zone_sig = zone_signals(bars, dict(balu.plots))
    for name, sigs, eid in (
        ("nvs entries", nvs_sig, "pine.nvs_scalper"),
        ("balu zone held", zone_sig, "pine.balu_zone"),
    ):
        for rule in EXITS:
            trades = [t for s in sigs if (t := sim(s, rule, eid)) is not None]
            rand = random_expectancies(
                trades,
                bars,
                sess,
                cal.session_date,
                partial(_twin, sim, rule),
                seed,
            )
            hold = FIXED_HOLD if rule == "fixed" else SWING_HOLD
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

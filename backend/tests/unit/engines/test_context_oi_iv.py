"""Engine context: optional futures OI and ATM IV per minute (Ghost Map Phase 3). A chart bar reads
the latest minute inside it that has a value; none: None. The runner passes both through."""

from datetime import datetime, timedelta

from nifty.contracts import Bar
from nifty.engines.context import EngineContext
from nifty.engines.runner import run_batch
from tests.helpers import CAL, bar
from tests.unit.engines.ghost_map.test_engine import INDEX, market

T0 = datetime.fromisoformat("2026-12-01T03:45:00+00:00")  # 09:15 IST


def ctx(oi: dict[datetime, float] | None, iv: dict[datetime, float] | None) -> EngineContext:
    return EngineContext(INDEX, "3m", CAL, fut_oi_1m=oi, atm_iv_1m=iv)


def chart(start: datetime) -> Bar:
    b = bar(start, tf="3m")
    return b.model_copy(update={"bar_end_utc": start + timedelta(minutes=3)})


def test_oi_reads_the_bars_latest_minute() -> None:
    m = [T0 + timedelta(minutes=k) for k in range(4)]
    c = ctx({m[0]: 10.0, m[1]: 12.0, m[3]: 99.0}, {m[2]: 14.5})
    assert c.oi(chart(T0)) == 12.0  # minute 2 has none: minute 1 is the latest
    assert c.atm_iv(chart(T0)) == 14.5


def test_missing_is_none() -> None:
    assert ctx(None, None).oi(chart(T0)) is None
    assert ctx({}, {}).atm_iv(chart(T0)) is None


def test_runner_passes_oi_and_iv() -> None:
    bars, _ = market(3, seed=5)
    oi = {b.bar_start_utc: 1000.0 + i for i, b in enumerate(bars)}
    iv = {b.bar_start_utc: 12.0 for b in bars}
    r = run_batch("research.ghost_map", {}, bars, "3m", instrument=INDEX, calendar=CAL,
                  fut_oi_1m=oi, atm_iv_1m=iv)  # fmt: skip
    assert r.trades == run_batch("research.ghost_map", {}, bars, "3m", instrument=INDEX,
                                 calendar=CAL).trades  # fmt: skip

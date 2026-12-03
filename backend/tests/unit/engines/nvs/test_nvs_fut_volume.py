"""NVS VWAP weighted by NIFTY futures 1m volume on an index (no volume of its own), TWAP fallback."""

from datetime import date, datetime, timedelta
from typing import Any

import pytest

import nifty.engines.nvs  # noqa: F401
from nifty.contracts import Bar, Instrument
from nifty.engines.runner import RunResult, run_batch
from tests.helpers import CAL, bar

INDEX = Instrument(
    instrument_id="csv:T", provider="csv", tradingsymbol="T", tick_size=0.05,
    instrument_type="INDEX",
)  # fmt: skip
OPEN = CAL.session_bounds(date(2026, 11, 2))[0]
N5 = 6  # 5m bars


def index_1m() -> list[Bar]:
    out = []
    for i in range(N5 * 5):
        c = 25000 + 3 * i
        out.append(
            bar(OPEN + timedelta(minutes=i), c - 1, c + 2, c - 2, c, 0.0, volume_kind="absent")
        )
    return out


def heavy_open() -> dict[datetime, float]:
    """Busy first 5 minutes, quiet afterwards."""
    return {OPEN + timedelta(minutes=i): 1000.0 if i < 5 else 10.0 for i in range(N5 * 5)}


def run(proxy: dict[datetime, float] | None, **params: Any) -> RunResult:
    return run_batch(
        "pine.nvs_scalper", params, index_1m(), "5m", instrument=INDEX, calendar=CAL,
        proxy_volume_1m=proxy,
    )  # fmt: skip


def hlc3(b: Bar) -> float:
    return (b.high + b.low + b.close) / 3


def last_vwap(r: RunResult) -> float:
    v = r.plots[-1][1]["vwap"]
    assert v is not None
    return float(v)


def title(r: RunResult) -> str:
    assert r.panel is not None
    return str(r.panel["rows"][0]["value"])


def test_no_futures_data_is_twap() -> None:
    r = run(None)
    assert last_vwap(r) == pytest.approx(sum(hlc3(b) for b in r.bars) / len(r.bars))
    assert title(r) == "TWAP"


def test_futures_volume_weights_the_index_typical_price() -> None:
    proxy = heavy_open()
    r = run(proxy)
    w = [sum(proxy[b.bar_start_utc + timedelta(minutes=k)] for k in range(5)) for b in r.bars]
    want = sum(hlc3(b) * x for b, x in zip(r.bars, w, strict=True)) / sum(w)
    assert last_vwap(r) == pytest.approx(want)
    assert last_vwap(r) < last_vwap(run(None))  # pulled toward the busy (lower) opening bars
    assert title(r) == "VWAP (NIFTY fut vol)"


def test_switch_off_ignores_futures_volume() -> None:
    r = run(heavy_open(), vwap_fut_volume=False)
    assert last_vwap(r) == pytest.approx(last_vwap(run(None)))
    assert title(r) == "TWAP"


def test_bar_with_a_missing_futures_minute_is_left_out_and_counted() -> None:
    proxy = heavy_open()
    gap = OPEN + timedelta(minutes=12)  # inside the 3rd 5m bar
    del proxy[gap]
    r = run(proxy)
    kept = [b for b in r.bars if not (b.bar_start_utc <= gap < b.bar_end_utc)]
    w = [sum(proxy[b.bar_start_utc + timedelta(minutes=k)] for k in range(5)) for b in kept]
    want = sum(hlc3(b) * x for b, x in zip(kept, w, strict=True)) / sum(w)
    assert last_vwap(r) == pytest.approx(want)
    assert title(r) == "VWAP (NIFTY fut vol) (1 bars no fut data)"

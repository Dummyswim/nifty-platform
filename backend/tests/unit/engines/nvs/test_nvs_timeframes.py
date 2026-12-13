"""NVS on 1m..1h charts (`tf_adapt`, `vwap_source`): bar counts per timeframe, 5m unchanged,
one VWAP on every chart, the 15:15-15:30 stub bar, restart equivalence."""

from datetime import date
from typing import Any

import pytest

from nifty.contracts import Instrument
from nifty.engines.context import ConfigError, EngineContext
from nifty.engines.nvs import NvsParams, NvsScalper
from nifty.engines.nvs.timeframe import resolve_bars
from nifty.engines.runner import RunResult, _strip, run_batch, run_incremental, run_with_restart
from nifty.marketdata.importer import parse_csv
from nifty.marketdata.resample import resample
from nifty.marketdata.validation import validate_bars
from tests.helpers import CAL, ORACLE

INST = Instrument(
    instrument_id="csv:NIFTY 50", provider="csv", tradingsymbol="NIFTY 50", tick_size=0.05
)
KW: dict[str, Any] = dict(instrument=INST, calendar=CAL)


@pytest.fixture(scope="module")
def bars():  # type: ignore[no-untyped-def]
    ok, _ = validate_bars(parse_csv(ORACLE, instrument_id=INST.instrument_id), CAL)
    return ok


def params(**kw: Any) -> NvsParams:
    return NvsParams(**kw)


def view(r: RunResult) -> dict[str, object]:
    """Everything but the ids that embed the config hash."""
    return {
        "plots": r.plots, "panel": r.panel, "trades": r.trades,
        "events": [(e.event_type, e.bar_start_utc, e.payload) for e in r.events],
    }  # fmt: skip


@pytest.mark.parametrize(
    ("tf", "want"),
    [  # warmup, min_sess, cooldown, max_hold, chop, speed, rsi_cross
        ("1m", (150, 25, 10, 75, 100, 3, 3)),
        ("3m", (50, 9, 4, 25, 34, 3, 3)),
        ("5m", (30, 5, 2, 15, 20, 3, 3)),
        ("15m", (21, 2, 1, 5, 7, 1, 1)),
        ("1h", (21, 1, 1, 2, 3, 1, 1)),
    ],
)
def test_bar_counts_keep_their_5m_minutes(tf: str, want: tuple[int, ...]) -> None:
    nb = resolve_bars(params(), tf)
    got = (nb.warmup, nb.min_sess, nb.cooldown, nb.max_hold, nb.chop, nb.speed, nb.rsi_cross)
    assert got == want
    raw = resolve_bars(params(tf_adapt=False), tf)
    assert (raw.max_hold, raw.speed) == (15, 3)  # off: chart bars, as Pine


def test_unsupported_timeframe_needs_tf_adapt_off() -> None:
    with pytest.raises(ConfigError):
        resolve_bars(params(), "2h")
    assert resolve_bars(params(tf_adapt=False), "2h").max_hold == 15


def test_5m_is_unchanged_by_the_adaptation(bars) -> None:  # type: ignore[no-untyped-def]
    on = run_batch("pine.nvs_scalper", {}, bars, "5m", **KW)
    off = run_batch(
        "pine.nvs_scalper", {"tf_adapt": False, "vwap_source": "chart"}, bars, "5m", **KW
    )
    assert len(on.trades) == 15 and view(on) == view(off)


def test_1m_vwap_is_the_same_on_every_chart(bars) -> None:  # type: ignore[no-untyped-def]
    sub = [b for b in bars if CAL.session_date(b.bar_start_utc) == date(2026, 11, 9)]
    by_end: dict[str, dict[Any, float | None]] = {}
    for tf in ("3m", "5m", "15m", "1h"):
        r = run_batch("pine.nvs_scalper", {"vwap_source": "1m"}, sub, tf, **KW)
        by_end[tf] = {b.bar_end_utc: p["vwap"] for b, (_, p) in zip(r.bars, r.plots, strict=True)}
    shared = set(by_end["1h"]) & set(by_end["15m"]) & set(by_end["5m"]) & set(by_end["3m"])
    assert len(shared) >= 5
    for t in shared:
        assert by_end["3m"][t] is not None
        assert by_end["3m"][t] == by_end["5m"][t] == by_end["15m"][t] == by_end["1h"][t]


def state(e: NvsScalper) -> str:
    return repr([vars(x) for x in (e.atr_ind, e.rsi_ind, e.ema_f, e.ema_s, e.rsi_h, e.dev_h)])


def test_stub_bar_never_enters_indicators_or_entries(bars) -> None:  # type: ignore[no-untyped-def]
    ctx = EngineContext(INST, "1h", CAL)
    e = NvsScalper(params(entry_end_hm=1530, flat_hm=1530), ctx)
    sub = [b for b in bars if CAL.session_date(b.bar_start_utc) <= date(2026, 10, 27)]
    i, stubs = 0, 0
    for cb in [_strip(b) for b in resample(sub, "1h", CAL) if b.finalized]:
        while i < len(sub) and sub[i].bar_start_utc < cb.bar_end_utc:
            ctx.append_1m(sub[i])
            i += 1
        before = state(e)
        out = e.on_bar(cb)
        after = state(e)
        if (cb.bar_end_utc - cb.bar_start_utc).total_seconds() == 900:
            stubs += 1
            assert after == before
            assert not [ev for ev in out.events if ev.event_type == "signal"]
        else:
            assert after != before
    assert stubs == 4


@pytest.mark.parametrize("tf", ["3m", "15m", "1h"])
def test_restart_and_forming_bars_equal_batch_on_other_charts(bars, tf: str) -> None:  # type: ignore[no-untyped-def]
    sub = [b for b in bars if CAL.session_date(b.bar_start_utc) <= date(2026, 11, 2)]
    batch = run_batch("pine.nvs_scalper", {}, sub, tf, **KW)
    assert batch.panel is not None and batch.panel["rows"][0]["label"] == f"NVS Scalper {tf}"
    for cut in (5, len(batch.bars) // 2):
        assert view(run_with_restart("pine.nvs_scalper", {}, sub, tf, cut=cut, **KW)) == view(batch)
    prov = run_incremental("pine.nvs_scalper", {}, sub, tf, provisional=True, **KW)
    assert view(prov) == view(batch)
    assert not [e for p in prov.provisional for e in p["events"] if e.event_type == "signal"]

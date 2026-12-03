"""The live stream merges the forming 1m bar into the chart-timeframe candle (3m/5m move per tick)."""

from datetime import date, timedelta

from nifty.api.stream import Session
from tests.helpers import CAL

OPEN = CAL.session_bounds(date(2026, 12, 2))[0]


def ts(minute: int) -> int:
    return int((OPEN + timedelta(minutes=minute)).timestamp())


def m1(minute: int, o: float, h: float, lo: float, c: float, v: float = 5.0) -> dict[str, object]:
    return {"t": ts(minute), "o": o, "h": h, "l": lo, "c": c, "v": v, "final": False}


def sess(tf: str) -> Session:
    return Session("csv:T", "T", tf, [], None)


def test_forming_minute_extends_the_open_5m_bucket() -> None:
    s = sess("5m")
    s.last_bucket = (ts(0), 100.0, 104.0, 99.0, 103.0, 40.0, False)  # 09:15-09:18 closed
    got = s.forming(m1(4, 103.0, 106.0, 102.0, 105.5))
    assert got == {"t": ts(0), "o": 100.0, "h": 106.0, "l": 99.0, "c": 105.5, "v": 45.0,
                   "final": False}  # fmt: skip


def test_forming_minute_opens_a_new_bucket() -> None:
    s = sess("3m")
    s.last_bucket = (ts(0), 100.0, 104.0, 99.0, 103.0, 40.0, True)
    got = s.forming(m1(4, 103.0, 106.0, 102.0, 105.5))  # 09:19 is in the 09:18 3m bucket
    assert got is not None and got["t"] == ts(3) and got["o"] == 103.0 and got["v"] == 5.0


def test_stale_minute_is_dropped_and_1m_passes_through() -> None:
    s = sess("5m")
    s.last_bucket = (ts(5), 100.0, 104.0, 99.0, 103.0, 40.0, False)
    assert s.forming(m1(2, 1.0, 1.0, 1.0, 1.0)) is None
    one = m1(7, 1.0, 2.0, 0.5, 1.5)
    assert sess("1m").forming(one) is one


def test_forming_plots_of_the_chart_timeframe_run_only() -> None:
    import nifty.engines.nvs  # noqa: F401
    from nifty.engines.live import run_label

    eid = "pine.nvs_scalper"
    t = ts(5)
    engines = {
        run_label(eid, "5m"): {"t": t, "plots": {"vwap": 25600.5}},
        run_label(eid, "1m"): {"t": ts(9), "plots": {"vwap": 1.0}},
    }
    s = Session("csv:T", "T", "5m", [eid], None)
    assert s.forming_plots(engines, t) == {eid: {"vwap": 25600.5}}
    assert s.forming_plots(engines, ts(10)) == {}  # another bucket: stale
    assert Session("csv:T", "T", "1d", [eid], None).forming_plots(engines, t) == {}

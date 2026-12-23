"""EngineContext: instrument facts plus the causal aux API backed by an append-only 1m buffer.

Every query is bounded by the bar it is asked about (its own end, or earlier sessions), never by
"the end of the buffer", so appending future bars cannot change an answer.
"""

from bisect import bisect_left
from dataclasses import dataclass
from datetime import date, datetime, timedelta

import numpy as np

from nifty.contracts import TF_MINUTES, Bar, Instrument
from nifty.engines.pinekit.session import bucket_start
from nifty.marketdata.resample import resample
from nifty.marketdata.stock_flow import WIN_MIN, BasketRead, StockMinutes, basket_read
from nifty.timeutil import Calendar

_MIN = timedelta(minutes=1)


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class PriorDay:
    date: date  # the previous session present in the data (not the calendar's previous weekday)
    high: float
    low: float
    close: float


@dataclass(frozen=True)
class StockSeries:
    """One stock's 1m bars as arrays (minute starts in epoch seconds, ascending): compact enough for
    years of minutes (Ghost Map X-10, batch runs)."""

    t: np.ndarray
    o: np.ndarray
    h: np.ndarray
    l: np.ndarray  # noqa: E741
    c: np.ndarray

    def count(self, start: datetime, end: datetime) -> int:
        """Minutes in [start, end)."""
        i, j = np.searchsorted(self.t, [int(start.timestamp()), int(end.timestamp())])
        return int(j - i)

    def ohlc(self, start: datetime, end: datetime) -> tuple[float, float, float, float] | None:
        """The minutes in [start, end): first open, max high, min low, last close; None if none."""
        i, j = np.searchsorted(self.t, [int(start.timestamp()), int(end.timestamp())])
        if i >= j:
            return None
        return (float(self.o[i]), float(self.h[i:j].max()), float(self.l[i:j].min()),
                float(self.c[j - 1]))  # fmt: skip


@dataclass(frozen=True)
class HtfStep:
    new_bar: bool
    completed: Bar | None


class EngineContext:
    def __init__(
        self,
        instrument: Instrument,
        timeframe: str,
        calendar: Calendar,
        proxy_volume_1m: dict[datetime, float] | None = None,
        fut_flow_1m: dict[datetime, tuple[float, float]] | None = None,
        fut_oi_1m: dict[datetime, float] | None = None,
        atm_iv_1m: dict[datetime, float] | None = None,
        stocks: dict[str, StockSeries] | None = None,
        stock_flow_1m: StockMinutes | None = None,
    ) -> None:
        self.instrument = instrument
        self.timeframe = timeframe
        self.calendar = calendar
        self.provisional = False  # set by the runner while calling on_provisional
        # kept by reference: the live collector adds futures minutes to the same dict
        self._proxy = {} if proxy_volume_1m is None else proxy_volume_1m
        # NIFTY futures buy/sell volume per minute (C21), also shared by reference live
        self._flow = {} if fut_flow_1m is None else fut_flow_1m
        # futures OI and ATM IV per minute (Ghost Map Phase 3, batch runs only)
        self._oi = {} if fut_oi_1m is None else fut_oi_1m
        self._iv = {} if atm_iv_1m is None else atm_iv_1m
        self._stocks = {} if stocks is None else stocks  # heavyweights (Ghost Map X-10, batch)
        # heavyweights' signed volume and book per minute, shared by reference live
        self._stock_flow = {} if stock_flow_1m is None else stock_flow_1m
        self._bars: list[Bar] = []
        self._starts: list[datetime] = []
        self._sess_dates: list[date] = []
        self._sess: dict[date, list[float]] = {}  # date -> [high, low, close]
        self._htf: dict[str, dict[datetime, list[Bar]]] = {}
        self._htf_order: dict[str, list[datetime]] = {}  # bucket starts, ascending

    @property
    def mintick(self) -> float:
        if self.instrument.tick_size is None:
            raise ConfigError("instrument has no tick_size; never invented")
        return self.instrument.tick_size

    # ---- buffer (runner only) -------------------------------------------------------------
    def append_1m(self, bar: Bar) -> None:
        if bar.timeframe != "1m":
            raise ValueError("aux buffer takes 1m bars")
        if self._starts and bar.bar_start_utc <= self._starts[-1]:
            raise ValueError("1m bars must be appended in strictly increasing time order")
        self._bars.append(bar)
        self._starts.append(bar.bar_start_utc)
        d = self.calendar.session_date(bar.bar_start_utc)
        s = self._sess.get(d)
        if s is None:
            self._sess[d] = [bar.high, bar.low, bar.close]
            self._sess_dates.append(d)
        else:
            s[0], s[1], s[2] = max(s[0], bar.high), min(s[1], bar.low), bar.close
        for res, buckets in self._htf.items():
            self._add_htf(res, buckets, bar)

    # ---- aux API ----------------------------------------------------------------------------
    def stocks_ohlc(self, bar: Bar) -> dict[str, tuple[float, float, float, float]]:
        """Each heavyweight's OHLC from its minutes inside the bar. A stock with none, or with fewer
        minutes than the index has in the bar (a halt or a gap), is absent: never a partial bar."""
        a, b = bar.bar_start_utc, bar.bar_end_utc
        n_idx = bisect_left(self._starts, b) - bisect_left(self._starts, a)
        out = {}
        for sym, s in self._stocks.items():
            x = s.ohlc(a, b)
            if x is not None and s.count(a, b) >= n_idx:
                out[sym] = x
        return out

    def prior_day(self, bar: Bar) -> PriorDay | None:
        d = self.calendar.session_date(bar.bar_start_utc)
        i = bisect_left(self._sess_dates, d)  # sessions strictly before d only
        if i == 0:
            return None
        pd = self._sess_dates[i - 1]
        h, lo, c = self._sess[pd]
        return PriorDay(pd, h, lo, c)

    def htf(self, bar: Bar, res: str) -> HtfStep:
        buckets = self._htf_buckets(res)
        key = self._bucket_start(res, bar.bar_start_utc)
        members = buckets.get(key)
        new_bar = members is not None and members[0].bar_start_utc >= bar.bar_start_utc
        if not new_bar:
            return HtfStep(False, None)
        order = self._htf_order[res]
        i = bisect_left(order, key)
        if i == 0:
            return HtfStep(True, None)
        done = resample(buckets[order[i - 1]], res, self.calendar)[0]
        return HtfStep(True, done.model_copy(update={"quality_flags": (), "finalized": True}))

    def sub_bars(self, bar: Bar, res: str) -> list[Bar]:
        chart = self._tf_minutes(self.timeframe)
        r = TF_MINUTES.get(res)
        if r is None or r >= chart or chart % r:
            raise ConfigError(f"sub_bars({res}) must be shorter than and divide {self.timeframe}")
        lo = bisect_left(self._starts, bar.bar_start_utc)
        hi = bisect_left(self._starts, bar.bar_end_utc)  # never past the bar's own end
        window = self._bars[lo:hi]
        if res == "1m":
            return list(window)
        out = resample(window, res, self.calendar) if window else []
        return out if self.provisional else [b for b in out if b.finalized]

    def proxy_volume(self, bar: Bar) -> float | None:
        lo = bisect_left(self._starts, bar.bar_start_utc)
        hi = bisect_left(self._starts, bar.bar_end_utc)
        total = 0.0
        for s in self._starts[lo:hi]:
            v = self._proxy.get(s)
            if v is None:
                return None
            total += v
        return total if hi > lo else None

    def flow(self, bar: Bar) -> tuple[float, float] | None:
        """(buy, sell) futures volume over the bar's 1m minutes; None if any minute is missing."""
        lo = bisect_left(self._starts, bar.bar_start_utc)
        hi = bisect_left(self._starts, bar.bar_end_utc)
        buy = sell = 0.0
        for s in self._starts[lo:hi]:
            f = self._flow.get(s)
            if f is None:
                return None
            buy, sell = buy + f[0], sell + f[1]
        return (buy, sell) if hi > lo else None

    def stock_flow(self, bar: Bar, win: int = WIN_MIN) -> BasketRead | None:
        """The heavyweights' buying / selling over the `win` minutes ending with the bar."""
        return basket_read(self._stock_flow, bar.bar_end_utc, win)

    def oi(self, bar: Bar) -> float | None:
        """Futures OI at the latest minute inside the bar that has one; None if none has."""
        return self._latest(self._oi, bar)

    def atm_iv(self, bar: Bar) -> float | None:
        """ATM IV (vol points) at the latest minute inside the bar that has one; None if none."""
        return self._latest(self._iv, bar)

    @staticmethod
    def _latest(src: dict[datetime, float], bar: Bar) -> float | None:
        if not src:
            return None
        m = bar.bar_end_utc - timedelta(minutes=1)
        while m >= bar.bar_start_utc:
            v = src.get(m)
            if v is not None:
                return v
            m -= timedelta(minutes=1)
        return None

    # ---- helpers ----------------------------------------------------------------------------
    @staticmethod
    def _tf_minutes(tf: str) -> int:
        return 375 if tf == "1d" else TF_MINUTES[tf]

    def _bucket_start(self, res: str, t: datetime) -> datetime:
        return bucket_start(res, t, self.calendar)

    def _htf_buckets(self, res: str) -> dict[datetime, list[Bar]]:
        if res != "1d" and res not in TF_MINUTES:
            raise ConfigError(f"unknown timeframe {res}")
        if res not in self._htf:
            self._htf[res] = {}
            self._htf_order[res] = []
            for b in self._bars:
                self._add_htf(res, self._htf[res], b)
        return self._htf[res]

    def _add_htf(self, res: str, buckets: dict[datetime, list[Bar]], bar: Bar) -> None:
        key = self._bucket_start(res, bar.bar_start_utc)
        if key not in buckets:
            self._htf_order[res].append(key)
            buckets[key] = []
        buckets[key].append(bar)

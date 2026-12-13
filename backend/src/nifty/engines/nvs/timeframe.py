"""Chart-timeframe adaptation of the NVS bar counts (user decision; Pine counts chart bars).

The Pine inputs were tuned on 5m. On another chart, with `tf_adapt`:
- clock counts (warm-up, bars into the session, cooldown, max hold, chop window) last as many
  minutes as on 5m, rounded up to whole bars;
- recency windows (speed, fresh RSI cross) last as many minutes as on 5m but never more bars than
  on 5m, so a 1m chart still compares 3 bars and a 60m chart compares 1;
- indicator lengths (EMA, RSI, ATR) and the ATR/R/bps thresholds stay as they are: they describe
  the chart's own bars.
"""

from dataclasses import dataclass

from nifty.contracts import TF_MINUTES
from nifty.engines.context import ConfigError
from nifty.engines.nvs.params import NvsParams

REF_MIN = 5  # the chart the Pine defaults were tuned on
MAX_MIN = 60  # NVS is intraday: with 2h+ bars there are 3 or fewer bars per session


@dataclass(frozen=True)
class NvsBars:
    tf_min: int
    warmup: int
    min_sess: int
    cooldown: int
    max_hold: int
    chop: int
    speed: int
    rsi_cross: int


def keep_minutes(n: int, tf_min: int) -> int:
    """Bars of `tf_min` lasting at least as long as `n` 5m bars."""
    return -(-n * REF_MIN // tf_min)


def resolve_bars(p: NvsParams, timeframe: str) -> NvsBars:
    tf_min = TF_MINUTES.get(timeframe, 0)
    if not p.tf_adapt or tf_min == REF_MIN:
        return NvsBars(
            tf_min, p.warmup_bars, p.min_sess_bars, p.cooldown_bars, p.max_hold_bars,
            p.chop_bars, p.speed_bars, p.rsi_cross_bars,
        )  # fmt: skip
    if not 1 <= tf_min <= MAX_MIN:
        raise ConfigError(
            f"pine.nvs_scalper adapts to 1m..1h charts, not {timeframe}; set tf_adapt=false"
        )

    def k(n: int) -> int:
        return keep_minutes(n, tf_min)

    return NvsBars(
        tf_min,
        warmup=max(k(p.warmup_bars), min(p.warmup_bars, p.ema_slow_len)),
        min_sess=max(1, k(p.min_sess_bars)),
        cooldown=k(p.cooldown_bars),
        max_hold=max(1, k(p.max_hold_bars)),
        chop=max(3, k(p.chop_bars)),
        speed=max(1, min(p.speed_bars, k(p.speed_bars))),
        rsi_cross=max(1, min(p.rsi_cross_bars, k(p.rsi_cross_bars))),
    )

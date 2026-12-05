"""Ladder params. Defaults: the open "Ghost Zones" script (D 20/0.69, W 5/0.68); 4H assumed = D."""

from typing import Literal

from pydantic import Field

from nifty.contracts import EngineParams


class LadderParams(EngineParams):
    # rma fits the dated measurements within 6 pts, sma misses by up to 30 (docs/engines/ladder.md)
    atr_method: Literal["rma", "sma"] = "rma"
    d_atr_len: int = Field(20, ge=1, title="Daily ATR length")
    d_slope: float = Field(0.69, gt=0, title="Daily ATR slope")
    ladder_4h: bool = Field(False, title="4H ladder")
    # the one dated 4H ladder (15 Oct 13:15) fits sigma from the DAILY ATR (u 73 vs 74 measured);
    # a 4H ATR(20) gives u 55. Off = ATR of completed 4H bars with the lengths below.
    h4_daily_atr: bool = Field(True, title="4H ladder uses the daily ATR")
    h4_atr_len: int = Field(20, ge=1, title="4H ATR length (assumed)")
    h4_slope: float = Field(0.69, gt=0, title="4H ATR slope (assumed)")
    ladder_weekly: bool = Field(False, title="Weekly ladder")
    w_atr_len: int = Field(5, ge=1, title="Weekly ATR length")
    w_slope: float = Field(0.68, gt=0, title="Weekly ATR slope")

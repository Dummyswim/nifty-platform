"""Ladder params. Defaults: the open "Ghost Zones" script (D 20/0.69, W 5/0.68); 4H assumed = D."""

from typing import Literal

from pydantic import Field

from nifty.contracts import EngineParams, UiParams


class LadderUi(UiParams):
    show_daily_pivot: bool = Field(default=True, title="Show Daily POC (blue step)")
    show_weekly_open: bool = Field(default=True, title="Show Weekly POC (gold line: week open)")
    show_weekly_pivot: bool = Field(default=True, title="Show previous week pivot (grey line)")
    show_panel: bool = Field(default=True, title="Show ladder table")


class LadderParams(EngineParams):
    # rma fits the dated measurements within 6 pts, sma misses by up to 30 (docs/engines/ladder.md)
    atr_method: Literal["rma", "sma"] = "rma"
    d_atr_len: int = Field(20, ge=1, title="Daily ATR length")
    d_slope: float = Field(0.69, gt=0, title="Daily ATR slope")
    ladder_4h: bool = Field(False, title="4H ladder")
    # the one dated 4H ladder (15 Oct 13:15) fits sigma from the DAILY ATR (u 73 vs 74 measured);
    # a 4H ATR(20) gives u 55. Off = ATR of completed 4H bars with the lengths below.
    h4_daily_atr: bool = Field(default=True, title="4H ladder uses the daily ATR")
    h4_atr_len: int = Field(20, ge=1, title="4H ATR length (assumed)")
    h4_slope: float = Field(0.69, gt=0, title="4H ATR slope (assumed)")
    ladder_weekly: bool = Field(False, title="Weekly ladder")
    w_atr_len: int = Field(5, ge=1, title="Weekly ATR length")
    w_slope: float = Field(0.68, gt=0, title="Weekly ATR slope")
    # GTI (docs/engines/ladder.md): every switch off by default. [S] stated by GTI, [I] our
    # reading of him, [G] our guess; all PROVISIONAL.
    show_battlefield: bool = Field(False, title="[S] Battlefield box: Demand top to Supply bottom")
    show_state: bool = Field(
        False, title="[I] Cross-timeframe compression / accumulation (hidden plot, panel row)"
    )
    acc_atr: float = Field(
        1.0, gt=0, le=20, title="[G] Accumulation: zones this many daily ATRs apart"
    )
    level_r: float = Field(
        0.25, gt=0, le=5, title="[G] Compression LEVEL: overlap below this share"
    )
    zone_r: float = Field(1.0, gt=0, le=10, title="[G] Compression ZONE: overlap up to this share")
    area_span: float = Field(2.0, gt=0, le=20, title="[G] Compression AREA: zones span widths")
    area_count: int = Field(3, ge=2, le=12, title="[G] Compression AREA: zones stacked")
    golden_src: Literal["week_open", "fut_vwap_week", "vp_poc_week"] = Field(
        "week_open", title="[I] Golden line: week open / futures-volume VWAP / volume POC (proxy)"
    )
    vp_bin_pts: float = Field(5.0, gt=0, le=100, title="[G] Weekly volume profile bin, pts")
    ui: LadderUi = Field(default_factory=LadderUi)

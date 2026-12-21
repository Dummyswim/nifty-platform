"""Ghost Map settings. Every number is the Part B value; [S] his, [H] the host's, [I] his structure
with our threshold, [G] our guess. [G]/[I] numbers are PROVISIONAL (nothing here has a tested
edge)."""

from typing import Literal

from pydantic import Field

from nifty.contracts import EngineParams, UiParams


class GhostUi(UiParams):
    show_panel: bool = Field(default=True, title="Show the Ghost Map card")
    color_strong_buy: str = Field(default="#2962ff", title="Institutional buying candle (blue)")
    color_strong_sell: str = Field(
        default="#e040fb", title="Institutional selling candle (magenta)"
    )
    color_operator: str = Field(default="#ffd600", title="Operator candle (yellow)")
    color_exhaustion: str = Field(default="#76ff03", title="Exhaustion candle (parrot green)")


class GhostParams(EngineParams):
    # display (switches)
    show_states: bool = Field(True, title="Battlefield, compression box, golden line")
    show_patterns: bool = Field(True, title="GTI patterns (M / W with FAKE, flags, double trap)")
    show_candles: bool = Field(False, title="Candle readings (hammer, pin, dojis, belan)")
    show_gaps: bool = Field(True, title="Gaps and gap trendlines with touch counts")
    show_colors: bool = Field(False, title="Colour candles (off: other engines colour them)")
    # flow and colour (A3)
    fut_roll: Literal["volume", "nearest"] = Field("volume", title="Futures roll rule")
    delta_src: Literal["ticks", "bars"] = Field(
        "ticks", title="Buy / sell volume: futures ticks, or 1m bars (volume x direction)"
    )
    z_len: int = Field(50, ge=5, le=500, title="z-score window (bars with flow) [PROVISIONAL]")
    z_min: int = Field(20, ge=2, le=500, title="Bars needed before z-scores [PROVISIONAL]")
    k: float = Field(2.0, title="Colour threshold k (z) [G] [PROVISIONAL]", gt=0, le=10)
    proxy_size: float = Field(
        1.5, title="Proxy blue / black: range vs median of 20 [G] [PROVISIONAL]", ge=0
    )
    proxy_bf: float = Field(
        0.6, title="Proxy blue / black: body of range [G] [PROVISIONAL]", ge=0, le=1
    )
    proxy_yellow: float = Field(
        2.0, title="Proxy yellow: range vs median of 20 [G] [PROVISIONAL]", ge=0
    )
    proxy_yellow_bf: float = Field(
        0.3, title="Proxy yellow: body at most [G] [PROVISIONAL]", ge=0, le=1
    )
    # primitives (A1, A2, A5)
    atr_len: int = Field(14, ge=2, le=100, title="Chart ATR length")
    eps_atr: float = Field(0.05, title="Price tolerance (ATR) [G] [PROVISIONAL]", ge=0, le=5)
    read_wick: float = Field(
        0.3, title="Read: wick difference (of range) [I] [PROVISIONAL]", ge=0, le=1
    )
    money_bf: float = Field(
        0.6, title="Read: money candle body (of range) [I] [PROVISIONAL]", ge=0, le=1
    )
    swing_len: int = Field(3, ge=1, le=10, title="Swing pivot bars on each side")
    # zones (A4, S-01..S-05, B-01, B-02)
    atr_method: Literal["rma", "sma"] = Field("rma", title="Zones: ATR method (as ladder)")
    d_atr_len: int = Field(20, ge=1, le=200, title="Daily zones: ATR length (as ladder)")
    d_slope: float = Field(0.69, title="Daily zones: ATR slope (as ladder)", gt=0)
    w_atr_len: int = Field(5, ge=1, le=100, title="Weekly zones: ATR length (as ladder)")
    w_slope: float = Field(0.68, title="Weekly zones: ATR slope (as ladder)", gt=0)
    h4_slope: float = Field(0.69, title="4H zones: slope on the daily ATR (as ladder)", gt=0)
    vp_bin_pts: float = Field(5.0, title="Golden VP bin (index points)", gt=0)
    golden_src: Literal["week_open", "fut_vwap_week", "vp_poc_week"] = Field(
        "week_open", title="Golden line: week open | futures-volume VWAP | volume POC"
    )
    k_mag: float = Field(1.5, title="Golden magnet distance (daily ATR) [G] [PROVISIONAL]", gt=0)
    comp_atr: float = Field(
        0.5, title="Compression: first bar within the overlap +/- (ATR) [I] [PROVISIONAL]", ge=0
    )
    level_r: float = Field(
        0.25, title="Compression LEVEL below (overlap / width) [G] [PROVISIONAL]", ge=0
    )
    zone_r: float = Field(
        1.0, title="Compression ZONE up to (overlap / width) [G] [PROVISIONAL]", ge=0
    )
    area_span: float = Field(
        2.0, title="Compression AREA: span above (widths) [G] [PROVISIONAL]", ge=0
    )
    area_count: int = Field(
        3, ge=2, le=12, title="Compression AREA: zones stacked [G] [PROVISIONAL]"
    )
    acc_atr: float = Field(
        1.0, title="Accumulation gap at least (daily ATR) [G] [PROVISIONAL]", ge=0
    )
    # phase and day type (P-03, P-04)
    sweep_bars: int = Field(
        5, ge=1, le=50, title="Manipulation: sweep within bars [G] [PROVISIONAL]"
    )
    yellow_min: int = Field(90, ge=1, le=375, title="Manipulation: yellow within minutes [S]")
    dist_bars: int = Field(
        10, ge=2, le=100, title="Distribution: leg bars / window [G] [PROVISIONAL]"
    )
    dist_range: float = Field(
        0.3, title="Distribution: range at most (daily ATR) [G] [PROVISIONAL]", ge=0
    )
    corr_lo: float = Field(0.38, title="Correction: retrace from [G] [PROVISIONAL]", ge=0, le=1)
    corr_hi: float = Field(0.62, title="Correction: retrace to [G] [PROVISIONAL]", ge=0, le=1)
    dir_atr: float = Field(
        0.6, title="Directional day: move from open (daily ATR) [G] [PROVISIONAL]", ge=0
    )
    # candles (C-01, C-03..C-07)
    pin_size: float = Field(
        1.5, title="Pin: range vs median of last 5 [G] [PROVISIONAL]", ge=0, le=10
    )
    pin_wick: float = Field(
        0.5, title="Pin / hammer: long wick at least (of range) [G] [PROVISIONAL]", ge=0, le=1
    )
    pin_wick_max: float = Field(
        0.85, title="Pin: longest wick (of range) [G] [PROVISIONAL]", gt=0, le=1
    )
    close_frac: float = Field(0.6, title="Hammer: close above the low (of range) [S]", ge=0, le=1)
    opp_wick_max: float = Field(
        0.15, title="Hammer: other wick at most (of range) [G] [PROVISIONAL]", ge=0, le=1
    )
    doji_body: float = Field(
        0.1, title="Doji: body at most (of range) [G] [PROVISIONAL]", ge=0, le=1
    )
    strong_atr: float = Field(
        1.0, title="Strong doji: range at least (ATR) [G] [PROVISIONAL]", ge=0
    )
    strong_zv: float = Field(1.0, title="Strong doji: volume z at least [G] [PROVISIONAL]", le=10)
    master_atr: float = Field(0.5, title="Master doji: range at most (ATR) [G] [PROVISIONAL]", ge=0)
    master_run: int = Field(
        3, ge=1, le=20, title="Master doji: bars in one direction [G] [PROVISIONAL]"
    )
    belan_diff: float = Field(
        0.2, title="Belan: wick difference at most [G] [PROVISIONAL]", ge=0, le=1
    )
    belan_min_wick: float = Field(
        0.25, title="Belan: both wicks at least [G] [PROVISIONAL]", ge=0, le=1
    )
    belan_bf_max: float = Field(0.5, title="Belan: body at most [G] [PROVISIONAL]", ge=0, le=1)
    # patterns (T-01..T-03, T-05, T-06, T-08, T-09)
    mw_swing: int = Field(1, ge=1, le=5, title="M / W: swing bars on each side [G] [PROVISIONAL]")
    m_max_bars: int = Field(8, ge=3, le=60, title="M: most bars [I] [PROVISIONAL]")
    m_ratio: float = Field(
        1.5, title="M: second swing / first at least [G] [PROVISIONAL]", gt=0, le=10
    )
    equal_atr: float = Field(
        0.2, title="M / W: tops this close = FAKE (ATR) [G] [PROVISIONAL]", ge=0
    )
    w_max_bars: int = Field(12, ge=3, le=120, title="W: most bars [G] [PROVISIONAL]")
    w_touch_atr: float = Field(
        0.15, title="W: attempts this close to the low (ATR) [G] [PROVISIONAL]", ge=0
    )
    w_attempts: int = Field(3, ge=2, le=10, title="W: attempts at the low [S]")
    shark_lookback: int = Field(20, ge=2, le=200, title="W shark: bars before [G] [PROVISIONAL]")
    flag_bf: float = Field(0.5, title="3-flag: body at least [G] [PROVISIONAL]", ge=0, le=1)
    flag_wait: int = Field(
        5, ge=1, le=50, title="3-flag: bars to wait for the turn [G] [PROVISIONAL]"
    )
    flag_cv: float = Field(0.25, title="4-flag: range variation at most [G] [PROVISIONAL]", ge=0)
    trap_bars: int = Field(20, ge=1, le=200, title="Double trap: bars between [G] [PROVISIONAL]")
    trap_pivots: bool = Field(False, title="Double trap: also sweeps of the last swing")
    equal_body: float = Field(
        0.1, title="Stall: equal bodies within (of range) [G] [PROVISIONAL]", ge=0
    )
    # gaps (G-01..G-05)
    gap_touch_atr: float = Field(0.15, title="Gap line: touch within (ATR) [G] [PROVISIONAL]", ge=0)
    gap_valid_pts: float = Field(300.0, title="Gap line valid for (index points, NIFTY) [S]", gt=0)
    ui: GhostUi = Field(default_factory=GhostUi)

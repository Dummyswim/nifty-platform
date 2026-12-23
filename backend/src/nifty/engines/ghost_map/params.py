"""Ghost Map settings. Every number is the Part B value; [S] his, [H] the host's, [I] his structure
with our threshold, [G] our guess. [G]/[I] numbers are PROVISIONAL (nothing here has a tested
edge)."""

from typing import Literal

from pydantic import Field, model_validator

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
    # ---- step 1b: trades -----------------------------------------------------------------------
    show_trades: bool = Field(True, title="Signals and trades on the chart")
    # setups (price rules on, tick rules off)
    use_x01: bool = Field(True, title="X-01 first 3m candle breakout in compression, long")
    use_x02: bool = Field(True, title="X-02 first 3m candle breakdown in compression, short")
    use_x03: bool = Field(True, title="X-03 zone to zone")
    use_x05: bool = Field(True, title="X-05 double trap (T-09)")
    use_x06: bool = Field(True, title="X-06 strong, weak, failed break (C-09)")
    use_x09: bool = Field(True, title="X-09 hammer at support on the CPR")
    use_x11: bool = Field(True, title="X-11 manipulation: trade the trap after a stop-out")
    use_c05: bool = Field(True, title="C-05 strong doji: break either way")
    use_c08: bool = Field(True, title="C-08 money candle: limit at its 50 %")
    use_c10: bool = Field(True, title="C-10 red bullish pin into support (and mirror)")
    use_c11: bool = Field(True, title="C-11 three bullish money candles at support (and mirror)")
    use_c12: bool = Field(True, title="C-12 late counter-candle in a leg")
    use_t01: bool = Field(True, title="T-01 3-flag back to its origin")
    use_t02: bool = Field(True, title="T-02 4-flag reversal")
    use_t03: bool = Field(True, title="T-03 M (unequal swings) short")
    use_t05: bool = Field(True, title="T-05 W (third attempt) long")
    use_t13: bool = Field(True, title="T-13 flag after a hammer: long after its low is swept")
    use_g04: bool = Field(True, title="G-04 gap line touch 4: trade the break")
    use_g06: bool = Field(True, title="G-06 W 250-350 points below the top after gap-down 2")
    use_g07: bool = Field(True, title="G-07 4th gap: back toward the pre-gap close")
    use_x07: bool = Field(False, title="X-07 yellow box break (I-02) [tick rule]")
    use_x08: bool = Field(False, title="X-08 three blacks in a buy zone, close above (I-06) [tick]")
    use_i03: bool = Field(False, title="I-03 / I-04 trapped sellers / buyers [tick rule]")
    # filters (B-xx, N-xx)
    golden_mode: Literal["veto", "score", "off"] = Field("veto", title="B-01 golden line")
    magnet_on: bool = Field(True, title="B-02 golden magnet veto (k_mag)")
    one_side: bool = Field(True, title="B-03 one side per day [S]")
    win_from: int = Field(555, ge=555, le=930, title="B-04 window from (IST minutes; 555 = 09:15)")
    win_to: int = Field(675, ge=555, le=930, title="B-04 window to (675 = 11:15) [S]")
    pm_window: bool = Field(False, title="B-04 afternoon window 13:00-15:00 [H]")
    eod_exit: int = Field(915, ge=600, le=930, title="B-05 close all at (915 = 15:15)")
    max_trades: int = Field(2, ge=1, le=99, title="B-06 trades a day at most [H]")
    big_win_opt: float = Field(25.0, gt=0, title="B-06 lock after option points realised [G]")
    big_win_r: float = Field(2.0, gt=0, title="B-06 lock after R realised [G] [PROVISIONAL]")
    mixed_on: bool = Field(True, title="B-07 mixed colours: wait for a close out of the box")
    min_conf: int = Field(3, ge=0, le=5, title="B-08 confirmations at least [S]")
    require_pattern: bool = Field(False, title="T-07 no pattern, no trade")
    p05_on: bool = Field(True, title="P-05 a BREAK outside compression needs one more")
    t04_on: bool = Field(True, title="T-04 an M short needs one more")
    c07_on: bool = Field(True, title="C-07 a bar away from its zone scores one less")
    yellow_lock: bool = Field(False, title="I-02 yellow lock (N-02) [tick rule]")
    two_black: bool = Field(False, title="I-12 two blacks: avoid after a sweep (N-05) [tick rule]")
    two_black_bars: int = Field(20, ge=1, le=200, title="I-12 bars watched / avoided [I]")
    fuel_n: int = Field(3, ge=1, le=20, title="I-06 black bars in the buy zone [S]")
    unstructured_bars: int = Field(3, ge=0, le=50, title="C-06 no BREAK for bars [G] [PROVISIONAL]")
    pattern_bars: int = Field(
        5, ge=1, le=50, title="A7 pattern item: within bars [G] [PROVISIONAL]"
    )
    # risk (R-xx)
    delta: float = Field(0.5, gt=0, le=1, title="Option delta (idx = opt / delta) [G]")
    sl_max_idx: float = Field(25.0, gt=0, title="R-01 stop at most (index points) [S]")
    sl_max_opt: float = Field(20.0, gt=0, title="R-01 stop at most (option points) [user]")
    sl_buf: float = Field(2.0, ge=0, title="Stop buffer beyond the level (points) [S]")
    stop_ttl: int = Field(3, ge=1, le=50, title="B-09 stop order lives bars [G] [PROVISIONAL]")
    tp1_on: bool = Field(True, title="R-02 take profit at TP1 when nearer than the target")
    tp1_opt: float = Field(25.0, gt=0, title="R-02 TP1 option points [S]")
    exit_unstructured: bool = Field(True, title="R-09 in profit: exit on an unstructured bar")
    exit_stall: bool = Field(True, title="R-09 in profit: exit on a stall (T-08)")
    exit_master: bool = Field(True, title="R-09 exit on a master doji against (C-05)")
    cost_fixed_pts: float = Field(3.1, ge=0, title="Cost per trade (points; scalp_map's)")
    cost_per_min_pts: float = Field(0.1, ge=0, title="Cost per minute held (points)")
    # setup thresholds
    x01_tick: float = Field(0.05, ge=0, title="X-01/X-02 trigger beyond the first bar [S]")
    c09_strong: float = Field(1.2, gt=0, title="C-09 strong bar range (ATR) [G] [PROVISIONAL]")
    c09_weak: float = Field(0.5, gt=0, title="C-09 weak bar range vs strong [G] [PROVISIONAL]")
    c09_bars: int = Field(3, ge=1, le=20, title="C-09 bars for the failed break [G]")
    c09_near_atr: float = Field(0.5, ge=0, title="C-09 near support (ATR) [G] [PROVISIONAL]")
    c09_sl_opt: float = Field(7.0, gt=0, title="C-09 stop at most (option points) [S]")
    c08_atr: float = Field(1.5, gt=0, title="C-08 money candle range (ATR) [G] [PROVISIONAL]")
    c08_veto_bars: int = Field(5, ge=0, le=50, title="C-08 no chase for bars [G]")
    x11_bars: int = Field(10, ge=1, le=50, title="X-11 bars after the stop-out [G]")
    i03_bars: int = Field(3, ge=1, le=20, title="I-03 bars the low must hold [G]")
    i03_wait: int = Field(10, ge=1, le=50, title="I-03 bars to wait for the confirming bar [G]")
    t13_bars: int = Field(8, ge=2, le=50, title="T-13 bars after the hammer [G] [PROVISIONAL]")
    g06_lo: float = Field(250.0, ge=0, title="G-06 box from (points below the top) [S]")
    g06_hi: float = Field(350.0, ge=0, title="G-06 box to (points below the top) [S]")
    g07_bars: int = Field(20, ge=1, le=200, title="G-07 bars to wait for confirmation [G]")
    # ---- Phase 2 (futures flow, volume profile, Bollinger): every switch off by default ---------
    use_x04: bool = Field(False, title="X-04 option-buying cluster: LVT + cluster + W [flow]")
    use_i09: bool = Field(False, title="I-09 LVT / ST armed, W / M breakout entry [flow]")
    use_i10: bool = Field(False, title="I-10 buying / selling end: trade its break [flow]")
    use_s09: bool = Field(False, title="S-09 b + P profiles: box break [volume]")
    use_ir02: bool = Field(False, title="IR-02 value area + Bollinger + RSI entry [volume]")
    h_min: int = Field(0, ge=0, le=4, title="I-01 hidden conditions a colour needs (0 = off) [G]")
    fuel_inst: bool = Field(False, title="I-05 sellers in a buy zone count as institutional [flow]")
    bubble_score: bool = Field(False, title="I-08 session bubble bias counts as a confirmation")
    be_veto: bool = Field(False, title="I-10 no longs after a buying end until a blue close above")
    use_i11: bool = Field(False, title="I-11 mixed cluster: no trade [flow]")
    mixed_full: bool = Field(False, title="B-07 full set (bubbles, LVT, BE, IR-01 opinion) [flow]")
    bb_score: bool = Field(False, title="A7 c_bb: at the opposite Bollinger band (user: off)")
    vp_comp: bool = Field(False, title="S-06 a tight profile yesterday counts as compression")
    bb_phase: bool = Field(False, title="S-08 Bollinger squeeze / flat feed the phase")
    show_profile: bool = Field(False, title="Yesterday's value area box (S-06)")
    bubble_z: list[float] = Field(
        default_factory=lambda: [3.0, 6.0, 9.0, 12.0], title="I-07 bubble z bands [S]"
    )
    bias_min: int = Field(2, ge=1, le=50, title="I-08 bubble net for a bias [G] [PROVISIONAL]")
    retest_atr: float = Field(0.5, ge=0, title="I-09 away before a retest (ATR) [G] [PROVISIONAL]")
    touch_atr: float = Field(0.15, ge=0, title="I-09 / IR-02 touch within (ATR) [G] [PROVISIONAL]")
    lvt_zv: float = Field(-0.5, title="I-09 quiet volume z at most [G] [PROVISIONAL]")
    st_zd: float = Field(1.0, gt=0, title="I-09 ST: |delta z| under [G] [PROVISIONAL]")
    st_dir: Literal[1, -1] = Field(1, title="I-09 ST direction (+1 buy, -1 sell; disputed)")
    arm_bars: int = Field(20, ge=1, le=200, title="I-09 / X-04 arming lasts bars [G] [PROVISIONAL]")
    end_bars: int = Field(5, ge=2, le=50, title="I-10 new high over bars [I]")
    end_div: float = Field(1.0, ge=0, title="I-10 delta z divergence [G] [PROVISIONAL]")
    end_wick: float = Field(0.4, ge=0, le=1, title="I-10 climax upper wick [G] [PROVISIONAL]")
    be_bars: int = Field(5, ge=1, le=50, title="I-10 trade the break within bars [S]")
    cluster_bars: int = Field(5, ge=2, le=50, title="I-11 cluster within bars [I]")
    cluster_atr: float = Field(0.5, ge=0, title="I-11 cluster span (ATR) [G] [PROVISIONAL]")
    h_bf: float = Field(0.5, ge=0, le=1, title="I-01 h2 body at least [G] [PROVISIONAL]")
    h_wick: float = Field(0.4, ge=0, le=1, title="I-01 h3 absorption wick [G] [PROVISIONAL]")
    h_zv: float = Field(1.0, title="I-01 h4 volume z at least [G] [PROVISIONAL]")
    bb_len: int = Field(20, ge=2, le=500, title="Bollinger length [S]")
    bb_mult: float = Field(2.0, gt=0, le=10, title="Bollinger width (sd) [S]")
    bb15_hist: int = Field(120, ge=10, le=2000, title="S-08 width rank over 15m buckets [G]")
    bb15_min: int = Field(60, ge=5, le=2000, title="S-08 buckets before a rank [G] [PROVISIONAL]")
    bb15_pct: float = Field(20.0, ge=0, le=100, title="S-08 squeeze rank at most (%) [G]")
    bb_slope_bars: int = Field(10, ge=1, le=200, title="S-08 flat: mid slope over buckets [G]")
    bb_flat_atr: float = Field(0.05, ge=0, title="S-08 flat: slope at most (ATR) [G]")
    bb_touch_bars: int = Field(20, ge=2, le=500, title="S-08 flat: touches within buckets [G]")
    vp_hist: int = Field(60, ge=5, le=500, title="S-06 tightness over sessions [S]")
    vp_min: int = Field(20, ge=2, le=500, title="S-06 sessions before a rank [G] [PROVISIONAL]")
    vp_pct: float = Field(20.0, ge=0, le=100, title="S-06 tight at most (percentile) [S]")
    vp_cover: float = Field(0.9, gt=0, le=1, title="S-06 share of bars with volume a profile needs")
    rsi_len: int = Field(14, ge=2, le=200, title="IR-02 RSI length [S]")
    rsi_lo: float = Field(40.0, ge=0, le=100, title="IR-02 long: RSI under [G] [PROVISIONAL]")
    rsi_hi: float = Field(60.0, ge=0, le=100, title="IR-02 short: RSI over [G] [PROVISIONAL]")
    # Phase 3 step 1 (OI / IV from the stored futures and option ticks; moon computed): all off
    oi_score: bool = Field(False, title="A7 c_oi: a futures OI build-up the trade's way [OI]")
    oi_bars: int = Field(5, ge=1, le=60, title="c_oi: OI change over bars [G] [PROVISIONAL]")
    use_t10: bool = Field(False, title="T-10 real flag (OI rising): no chase, fade at 1:3 [OI]")
    use_t11: bool = Field(False, title="T-11 fake flag (OI falling): short the return [OI]")
    t10_r: float = Field(3.0, gt=0, le=10, title="T-10 tires at break + r x flag risk [G]")
    pole_min: int = Field(3, ge=2, le=20, title="T-10/T-11 pole bars at least [G]")
    pole_atr: float = Field(1.5, gt=0, le=10, title="T-10/T-11 pole move at least (ATR) [G]")
    flag_max: int = Field(8, ge=1, le=40, title="T-10/T-11 flag bars at most [G]")
    flag_retrace: float = Field(0.5, gt=0, le=1, title="T-10/T-11 flag retrace at most [G]")
    use_s07: bool = Field(False, title="S-07 compression + low option IV = breakout day [IV]")
    iv_hist: int = Field(60, ge=2, le=500, title="S-07 IV history (sessions) [G]")
    iv_min: int = Field(60, ge=2, le=500, title="S-07 sessions before a rank [G]")
    iv_pct: float = Field(20.0, ge=0, le=100, title="S-07 low IV at most (percentile) [G]")
    use_x10: bool = Field(False, title="X-10: heavyweight at weekly resistance (computed)")
    # the heavyweights' recorded trades and order books (nifty.marketdata.stock_flow)
    stock_score: bool = Field(
        False, title="Heavyweight buying / selling counts as a confirmation [G] [UNTESTED]"
    )
    stock_win: int = Field(5, ge=1, le=60, title="Heavyweight flow window, minutes [G]")
    cal_on: bool = Field(False, title="K-01..K-04 moon calendar: breaks score ties only (P-07)")
    ui: GhostUi = Field(default_factory=GhostUi)

    @model_validator(mode="after")
    def _windows_end_before_the_day_exit(self) -> "GhostParams":
        if self.win_to > self.eod_exit or (self.pm_window and 900 > self.eod_exit):
            raise ValueError("entry windows must end by eod_exit (B-05)")
        return self

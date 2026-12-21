# Ghost Map (`research.ghost_map`), Phase 1 design

**Source:** `GHOST_MAP_BUILD_BRIEF.md` (Part A brief, Part B formulas; Part B = `GTI_EXECUTION_FORMULAS.md`).
**Status:** approved by the user 2026-12-21 ("use GTI day rules as default, go ahead").

## Intent
One new engine encodes the GTI rules on the NIFTY 3m chart:
- market state, bias filters, candle and pattern readings
- named setups with entry, stop and target
- a confirmation score and no-trade reasons
- trades for the existing strategy test.

The purpose is an honest per-setup scorecard of his method on our data, not a ready system. Every threshold is a
PROVISIONAL setting.

## Goals / non-goals / anti-goals
- **Goals.** Phase 1 = the price rules of brief A.6, plus the tick rules that already exist (`gti.flow`, step 4),
  each behind its own switch. Every rule is reported per setup, with the existing scorecard.
- **Non-goals.** Phase 2 rules not yet built (S-06/S-08/S-09 profiles, IR-xx). Phase 3 (OI, IV, calendar,
  constituents). No web change, no new contract kinds.
- **Anti-goals.**
  - Any change to `pine.ladder_zones`, `pine.flow_candles`, `pine.zone_reader` or `research.scalp_map` (import only).
  - Any edge claim.
  - Lookahead.
  - A crash in the live collector: an engine error switches Ghost Map off and shows the error on the panel.

## Decisions (user)
- **Day rules default to GTI's** (2026-12-21), each a setting so a looser run can be compared:
  - B-03: one side per day
  - B-04: the 09:15–11:15 window; `pm_window` off
  - B-06: `max_trades` 2, plus a lock after a big win.
- **Brief A.4 decisions stand:**
  - Compression is cross-timeframe (D / W / 4H).
  - Stop caps: `sl_max_idx` 25 index points, `sl_max_opt` 20 option points.
  - M/W follow his definition: unequal swings, and equal tops are FAKE and never traded.
  - `require_pattern` is off. `st_dir` defaults to +1, `golden_mode` to veto, `golden_src` to week_open, and
    `pm_window` is off.
  - One colour rule (A3 `base_color`). Without ticks the OHLC proxy colour is used and every output is tagged
    `proxy`; real-flow and proxy rows are reported separately.
- **Tick rules are included now** (my proposal, accepted with the design), behind their own switches, default off.

## Approaches considered
1. **Compose the shared `gti` module plus new Ghost-Map-only parts** (chosen). Zones, compression, golden line,
   candle shapes, M/W, flags, stall, double trap and the tick detectors already exist and are tested. Ghost Map imports
   them and adds phase / day type, gaps, setups, risk and the trade simulation. The cost is that Ghost Map depends on
   `gti` staying stable.
2. **Extend scalp_map.** Rejected: the brief wants a separate engine, and scalp_map must not change.
3. **Rebuild every formula inside `ghost_map/`** per the brief's suggested layout. Rejected: it would duplicate tested
   code, and the brief says to follow repo conventions over its layout.

The setup logic inside scalp_map's core (first candle, C-09, double-trap order handling) is not a shared helper.
Ghost Map writes its own version and leaves scalp_map untouched.

## Shape
- **Module** `backend/src/nifty/engines/ghost_map/`:
  - `params.py`
  - `state.py`: phase P-03, day type P-04, structure, 4H zones, cross-TF state
  - `gaps.py`: G-01..G-07
  - `setups.py` (1b)
  - `risk.py` (1b)
  - `core.py`: pure step
  - `engine.py`: adapter, overlays, panel, error switch-off
- **Stops for review:**
  - **1a "the map"** (no trades): colour (+ proxy), zones D / W / 4H, battlefield, cross-TF compression with its type,
    accumulation, golden line + magnet, structure and swings, phase and day type, candle readings (C-01, C-03..C-07),
    patterns (T-01..T-03, T-05, T-06, T-08, T-09) with FAKE tags, gaps and trendlines with touch counts (G-01..G-05),
    `state` events, panel, overlays.
  - **1b "the trades":** the A7 score, filters B-01..B-09, no-trade N-01..N-13, setups (X-01, X-02, X-03, X-05, X-06,
    X-09, X-11 and the signal rules C-05, C-08..C-12, T-01..T-03, T-05, T-13, G-04, G-06, G-07, each switchable),
    risk R-01..R-09, `TradeRecord`s filled on 1m sub-bars, the scalp_map cost model, and the tick-rule setups (X-07,
    X-08, I-03/I-04) behind switches. Then `strategy-test --ghost-map`, per setup, with proxy and flow rows separate.
- **Outputs:**
  - Plots: `gm_color` (colour codes 1–4, `show_colors` off by default), plus hidden `phase`, `score`, `bias` and
    `golden`.
  - Overlays use `gm:` ids, and every overlay carries `meta.rule`.
  - Events: `state` on change in 1a; `signal` and `no_trade` in 1b.

## Left to the builder
- Exact file split.
- Param names beyond the brief.
- Label wording and overlay styles within the existing kinds.
- How each 1b setup arms and cancels within the brief's formulas, with every choice logged as a ruling.

## Builder check
Done as a self-read, not by a separate reviewer, to save a subagent run. The questions it raised were all settled as
builder calls above. None needs the user.

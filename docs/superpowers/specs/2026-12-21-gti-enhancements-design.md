# GTI enhancements to the existing indicators — design

Date: 2026-12-21 · Branch: `main2` (unfrozen for this work at the user's request) · Status: approved approach, design for review

Sources: `GTI_RULES_CATALOG.md` (rule IDs, quotes), `GTI_FEATURE_ADAPTATION.md` (F-ids, section C order),
`GTI_EXECUTION_FORMULAS.md` / `GHOST_MAP_BUILD_BRIEF.md` Part B (formulas, fidelity tags, user decisions 2026-12-20).

## 1. Intent

Encode the narrator's (GTI / "Manish") rules into the four indicators the user already runs, so they can be seen on
the chart and measured in the strategy test, one rule at a time. The new `research.ghost_map` engine comes later and
will import the same formulas. Nothing here has a tested edge; every threshold is PROVISIONAL.

## 2. Goals, non-goals, anti-goals

Goals
- zone_reader, scalp_map, ladder, flow_candles gain the GTI rules listed in section 5.
- Each rule can be switched on/off and compared in a strategy test.
- Flow rules run on the tick sessions recorded so far (~15 from 2026-11-30) and fall back to the OHLC proxy colour
  when flow is missing; proxy and real-flow results are reported separately.

Non-goals
- GTI day discipline in scalp_map (1–2 trades, one side per day, his time windows): **not added, not even as a
  setting** (user, 2026-12-21). scalp_map keeps 4 trades/day, both sides, `entry_from`/`entry_to` as today.
- OI / IV / calendar / constituent rules (S-07, T-10, T-11, K-xx, X-10, H-01): later, with Ghost Map phase 2.
- The Ghost Map engine itself; web app changes; new plot or overlay kinds.

Anti-goals (a failure even if it works)
- Any existing output changing silently: with the new switches at their defaults, scalp_map trades, ladder output
  and flow_candles output are byte-identical to today (config hashes may change because params are added).
- Claiming an edge, or tuning on the held-out quarter.
- An engine exception reaching the live collector.

## 3. Constraints

- AGENTS.md: smallest diff, no new dependencies, no lookahead (swings known `swing_len` bars late, drawn with
  `avail_at_utc`), UTC inside / IST at the edges, unit suffixes, no network in tests.
- Live safety: each engine already catches its first exception and switches itself off; new code runs inside that.
- Settled decisions: compression is cross-timeframe; stop caps 25 index pts (`sl_max_idx`) and 20 option pts
  (`sl_max_opt`, via `delta_atm` 0.5 / `delta_itm` 0.65); M/W = his unequal-swing candle patterns, equal = FAKE;
  `require_pattern` off; `st_dir`, `golden_mode`, `golden_src` are settings.

## 4. Approaches

1. **Every change behind a setting, today's behaviour by default; GTI formulas in one shared pure module** — chosen
   (user, 2026-12-21). Reproducible past results, per-rule on/off comparison, Ghost Map reuses the module. Cost: more
   settings.
2. Change defaults in place — simpler, but silently changes trades/drawings and loses the before/after comparison.
3. Versioned copies of each engine — doubles maintenance. Dropped.

Exception agreed with approach 1: zone_reader (display only) draws GTI M/W by default, because the user already
decided M/W follow his definition. The old equal-top M/W stays available as `mw_mode = "equal"`.

## 5. What gets built

### 5.0 Shared module `nifty/engines/gti/` (pure functions on plain floats, no framework imports)
- `candles.py`: geometry (A1), structure read (A2), pin quality (C-01), real/inverted hammer (C-03), belan (C-04),
  strong/master doji (C-05), unstructured (C-06), money candle, strong→weak (C-09 parts).
- `colour.py`: OHLC proxy colour `colP` (A3); real colour stays `zone_reader.rules.base_color` (imported, unchanged).
- `patterns.py`: GTI M/W (T-03/T-05, FAKE tag, T-06 whale/shark), 3-flag / 4-flag (T-01/T-02), stall: inside bar,
  equal bodies, diamond (T-08), double trap pairing of sweeps (T-09). Stateful detectors with `state()/load()`.
- `zones.py`: battlefield (S-01), cross-TF overlap, compression type level/zone/area (S-03/S-05), accumulation gap
  (S-04), golden line side and magnet distance (B-01/B-02), `next_up/next_down`.
- `flow.py`: yellow lock + range box (I-02), trapped actor (I-03/I-04), black counter (I-05/I-06), LVT/ST (I-09),
  Buying/Selling End (I-10), bubble validation and net (I-07/I-08), clusters (I-11), two-black branches (I-12).
- `score.py`: confirmation items and score (A7 / B-08), no-trade reason strings (N-xx subset used here).
Every threshold is a function argument; defaults live in each engine's Params with fidelity tags in the title.

### 5.1 zone_reader (`pine.zone_reader`, display only, no events) — step 1
- `mw_mode: "gti" | "equal"` default `gti`: GTI M/W drawn, equal-top/bottom drawn grey and tagged FAKE.
- Candle readings: pin quality, inverted hammer = no bullish reading, belan = no reading, strong vs master doji label.
- New patterns (switch `show_gti_patterns`, default on since display only): 3-flag, 4-flag, stall, double trap.
- Proxy colour when there is no flow: `proxy_colors` default **off** (today: uncoloured).

### 5.2 scalp_map (`research.scalp_map`) — step 2. All switches default off unless stated
- Zones: daily/weekly ladder computed inside via `ladder.zones` (needed for golden line, zone items, next-zone).
- `golden_mode: "off" | "veto" | "score"` (B-01, N-13), `golden_src` (week_open default), magnet veto `k_mag` (B-02).
- `use_score` + `min_conf` 3: the existing vetoes become score items/reasons instead of hard stops (B-08, F30).
- `color_rule: "agree" | "actor"`: `agree` = today; `actor` = zone_reader's base_color (D2 conflict).
- New setups, each its own switch: strong→weak→failed break (C-09/X-06), double trap (T-09/X-05), first-candle
  compression breakout (X-01/X-02; needs `entry_from` 555 when on — the setup has its own start time so the global
  window stays unchanged).
- Exits: unstructured-candle exit (C-06/R-09), stall exit (T-08), switches.
- Unchanged: `max_trades` 4, both sides, entry window, floor-lock-trail.
- Stop caps: existing `max_risk_pts` 25 plus new `sl_max_opt` 20 via delta (R-01).

### 5.3 ladder (`pine.ladder_zones`) — step 3
- `show_battlefield` (default off): box between Demand top and Supply bottom per enabled TF.
- `show_state` (default off): cross-TF compression / accumulation state + type as a hidden plot and panel row.
- `golden_src: "week_open" | "fut_vwap_week" | "vp_poc_week"` default `week_open` (today's line).
- Strategy test: zone-to-zone target mode for the existing ladder test (F29), alongside the current 1.7R.

### 5.4 flow_candles (`pine.flow_candles`) — step 4, on available ticks
- Overlays/labels (each switch default off): yellow 1.5-h lock box and its break, trapped sellers/buyers at a zone,
  three-black counter, LVT/ST (`st_dir` default +1), Buying/Selling End, bubble valid/invalid + session net, clusters,
  two-black branch label. Colours unchanged.
- Zone membership needs the daily ladder: imported, same three settings copied as zone_reader does.

### 5.5 Strategy test
- New CLI mode `strategy-test --scalp-map` (in `db/strategy_test.py` + `analytics/strategy_test.py`, additions only):
  runs scalp_map once at defaults and once per switch set given on the command line, reporting each with the
  existing scorecard (PASS / FAIL / EDGE NOT ESTABLISHED, cost 3 pts, held-out last 25 %, random twin).
- Report proxy and real-flow runs separately; real-flow runs cover only sessions with ticks and say so.
- zone_reader and flow_candles stay display only (no trades); their new marks are counted in a short report
  (how often each fires, what price did over the next N bars), labelled descriptive.

## 6. Order of work, reviews, commits
1. Unfreeze `main2` in `docs/STATE.md`; shared module skeleton + zone_reader (5.0 parts it needs, 5.1).
2. scalp_map (5.2) + `--scalp-map` strategy test (5.5).
3. ladder (5.3).
4. flow_candles (5.4).
Each step: unit tests per formula (one firing, one not, plus the named edge), snapshot/restore equality, no-lookahead
check, defaults-unchanged check (byte-identical output vs today at defaults), `make check` and `make test` green,
docs (`docs/engines/*.md`, `docs/STATE.md`), one local commit, then stop for the user's review.

## 7. Left to the builder
Exact file split inside `gti/`, param names beyond those above, label wording, overlay styles within existing kinds,
and how the strategy-test command takes switch sets (e.g. `--set golden_mode=veto,use_score=true`).

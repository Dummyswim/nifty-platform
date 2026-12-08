# C23 – Price-first state, conflict and "watch for" in the Market context box (display only)

> For Claude on `main2`. Follow `AGENTS.md`. Commit locally as `C23: …`, never push. Needs C22 done.
> Display only: no change to the existing bias / signal logic, no new trade signal. User-approved design (2026-12-06 brainstorm).

## Why
On 3 Dec the box said "Sellers lean UP" for hours while price fell through VWAP, the opening range and the previous
close. Tested on 100 sessions (2 Jul–25 Nov 2026, TWAP proxy for VWAP): the price label is right 53–58 % over the next
30–60 min, so it **describes now; it does not predict**. Its job is to stop the box contradicting the chart, say
"stand aside" when price and sellers disagree, and show what would change the state.
Hold test (same sessions): raw directional states 8.4/day; a 10-min hold leaves 3.1/day, drops ~0.5/day that later ran
≥30 pts, costs a median 14 pts of move before confirming, and accuracy after the pop-up is ~51–54 % at any hold.

## Backend (`nifty.context`, new fields on `State`)
- Price checks, each −1/0/+1: spot vs official previous close (±`trend_pc_band`=5 pts); spot vs the 09:15–09:29
  range (0 before 09:30); NIFTY future vs its session VWAP (±`trend_vwap_band`=3 pts; same contract and VWAP as
  `pine.fut_vwap`, volume roll; `n/a` without futures volume, then the two others must agree).
- Raw price trend: sum ≥ 2 UP, ≤ −2 DOWN, else MIXED.
- **State** (4 values) from the raw trend and each rule's lean at its cut-off (OI+IV and Raw OI, after C22):
  MIXED/n/a → `NO_CLEAR_DIRECTION`; UP/DOWN with any rule leaning the other way → `CONFLICT`; else `BULLISH`/`BEARISH`.
  Options never override price: a lean alone never makes BULLISH/BEARISH.
- `raw_state`, `raw_since` (every minute, no hold) and `state`, `state_since` (confirmed: the raw state held
  `state_hold`=10 consecutive minutes; 5 allowed). `price_checks`, the levels behind them (prev close, range high/low,
  VWAP), `conflict_rules` (which rules oppose).
- Shown, not used in the state: option score from a 09:15 baseline per rule (`w_open`), and futures price/OI change since
  09:15 as long/short buildup, covering or unwinding (`fut_build_open`).
- `watch`: list of the exact conditions that would change the state, generated from the rules above with current
  numbers, e.g. "BEARISH if OI+IV lean drops below +0.50", "NO_CLEAR_DIRECTION if futures hold above VWAP 25,690 for
  10 min". Only conditions of this state machine; never entries, targets or setups.
- Params in `ContextParams`, persisted with the other context prefs.

## Web
- Box first line: state + since, e.g. `CONFLICT · stand aside · since 10:12`. While `raw_state` ≠ `state`, add
  `→ BEARISH (new, 3 min)`: the box is never late; only the pop-up waits.
- "Happening" line: price checks in words (below VWAP · below range · below prev close), each rule's lean,
  the 09:15 score and futures buildup since 09:15.
- "Watch for" lines from `watch`.
- Bell: every raw-state change is logged with its time (no pop-up). Pop-up only when the confirmed `state` changes,
  with the existing cool-down. Existing per-rule pop-ups stay available behind a setting, default off (they ran 29–40
  per rule per day on 1–4 Dec).
- Wording describes the present and the state's own conditions. Never "will", "opportunity", "entry", "target".

## Acceptance
- Unit tests: checks and bands, opening-range timing, VWAP `n/a` path, state table (each row), hold (no confirmed change
  inside `state_hold`; raw changes logged), options never override price, `watch` text per state, no lookahead
  (series built minute by minute == built once).
- Web unit tests for the box lines, provisional marker, bell log vs pop-up; e2e: Replay a recorded day shows the state line.
- Script run (not a test) on 1–4 Dec: 15-min table time / raw state / state / OI+IV / Raw OI / 09:15 score / futures
  since 09:15 / watch, plus pop-ups and bell entries per day, given to the user.
- `make check` green. Docs: `docs/guide/market-context-guide.md` section "State, conflicts and what to watch" with the
  53–58 % and hold results stated plainly.

## Not in this chunk (parked until ~60 recorded sessions, ~Mar 2027, then test each)
Weighted composite score, futures OI / flow / 09:15 option score inside the state, market breadth (not recorded),
letting the 15m option score flip the lean, reversal / breakout watch, gap-fill %, wall drift.

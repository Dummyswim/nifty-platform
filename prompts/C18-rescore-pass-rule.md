# C18 – New pass rule + minimum-stop rule; re-score NVS and Balu

> For Claude in VS Code on `main2` (`/home/balaji/projects/sunrise/nifty-platform-dev`). Follow `AGENTS.md`.
> Save as `prompts/C18-rescore-pass-rule.md`. **Extend** `analytics/strategy_test.py` and its CLI. No new engine. Commit locally as `C18: …`, never push.

## Why
The old pass bar (**avg ≥ +1.5R after cost**) can't be reached by any strategy with a fixed target near 1.7R, because it needs about 95 % winners
(found in C16b). Separately, C16b showed that with 5–7 pt stops the **3-pt cost alone is about 0.5R per trade**, which pushes break-even above 43 %. So we need:
(1) a realistic pass bar, (2) a rule that keeps cost small relative to risk, and (3) a re-score of the existing NVS and Balu tests under both.

## 1. New pass rule (replaces +1.5R; implement as `verdict_v2`)
A version **passes** only if **all** of these hold:
1. **Expectancy ≥ +0.20R per trade, net of the 3-pt round-trip cost** (R = the initial stop distance in points, measured from the actual fill).
2. **Profit factor > 1.3** (net of cost).
3. **Better than the random-entry twin** (same exits, same sessions; the existing test and p-value).
4. **Net-positive in both dev and held-out** (the existing chronological split).
5. **≥ 60 sessions and ≥ ~100 trades** (keep `MIN_EVAL_TRADES = 30` in the held-out split as well).
6. **Multiple-testing caution:** the report prints the number of versions tested (k) and the expected false passes at the 5 % level (≈ 0.05·k).
   A pass is labelled **"candidate"** unless its neighbours (same strategy on an adjacent timeframe, or the adjacent min-stop setting) are also
   net-positive. A pass is never labelled "proof".

Exits with **no stop** (e.g. `hold`) have no R. Report points only and mark the R columns `n/a`. Such versions cannot pass criterion 1.

**Keep the old verdict** as a column, `verdict_v1 (+1.5R)`, next to `verdict_v2`, for comparison. Don't delete the old logic.

## 2. Minimum-stop rule (cost ≤ ~0.2R)
3 pts / 0.2 = **15 pts**, so the rule is: risk per trade must be ≥ `min_stop_pts`, default **15**. Sensitivity runs use **10** and **20**.
- Exits with a **computed** stop (`swing`, `trail`, the NVS broker's own stop, the GTI ladder candle stop): **skip** the trade if the stop distance is
  < `min_stop_pts` (never widen silently). Report the skip count.
- The **fixed** exit (12 pt today): run it with stop = `max(12, min_stop_pts)`, i.e. 15 / 10→12 / 20. That is a **widened** stop, labelled as such.
  The target or time rules are unchanged.
- Leave the existing `MAX_STOP_ATR` (1.5 ATR) skip as it is.
- CLI: `--min-stop 15` (default), `--min-stop-sweep 10,15,20`.

## 3. Report changes (`strategy-test` output + appended markdown)
For each strategy × exit × timeframe × min-stop, one row with:
`trades · skipped(min-stop) · win % · break-even win % · avg net pts · avg R net · avg stop pts · **cost as % of R** (= 3 / avg stop pts) · avg loser R · avg winner R · PF · max DD pts · longest losing streak · beat-random (p) · dev net · held-out net · verdict_v1 · verdict_v2`.
Add a one-line summary at the top: versions tested (k), expected false passes, and the list of v2 passes, each marked "candidate" or "candidate + neighbours OK".

## 4. Re-run scope
- **NVS** (its own entries/exits, plus NVS entries with `fixed`/`swing`/`trail`) and **Balu** "zone held" entries with `fixed`/`swing`/`trail`.
- Timeframes **3m, 5m, 15m**. Min-stop **15** (main) plus **10, 20** (sensitivity).
- Same sessions (all stored, ≥ 60), the same 3-pt cost, the same random twin.
- Also re-score the C16/C16b **GTI ladder** rows under v2 with min-stop 15, as one extra table. A one-command re-run is enough.
- Mark which rows changed verdict between v1 and v2.

## 5. Tests
1. `verdict_v2`: a synthetic trade list with expectancy +0.25R, PF 1.4, positive dev and held-out, 120 trades, beats random → pass; the same list with PF 1.2 → fail.
2. A min-stop skip: a swing stop of 9 pts with min-stop 10 is skipped and counted. With min-stop 15 and the fixed exit, the stop is widened to 15.
3. Cost-share column: avg stop 15 → 20 %.
4. No-stop exit → R columns `n/a`, v2 = fail(no R).
5. The old `verdict_v1` output is unchanged for an existing fixture (regression).

## 6. Docs and acceptance
- `docs/STATE.md`: replace the pass-rule line with v2 (keep v1 under Deviations as "superseded, still reported"). Document `--min-stop`/`--min-stop-sweep`
  and the new columns. Log the reason (C16b: cost ≈ 0.5R on 5–7 pt stops; +1.5R needs ~95 % winners with a 1.7R target).
- `make check` green; report file `strategy-rescore.md` written; local commit `C18: v2 pass rule, min-stop, NVS/Balu re-score`.
- Reply with: how many versions pass v2 (and whether their neighbours agree), and how cost-as-%-of-R differs between NVS and Balu.

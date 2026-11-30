# Market context plain direction + pop-up alerts — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Rule lines say `▲ UP` / `▼ DOWN` with a plain state, and a top-right pop-up explains each rule's level change in beginner language.

**Architecture:** Browser-only. A pure module `web/src/context/alerts.ts` maps a `ContextState` + the rule's `w_min` to a level, text and a cool-down decision; `format.ts` reuses it for the box line; `ContextAlerts.tsx` (mounted once in `pages/Chart.tsx`) reads the same `/context` data (react-query cache shared with the panes) and renders the stack.

**Tech Stack:** React 19 + TS, @tanstack/react-query, zustand (`useReplay`), vitest, Playwright.

**Spec:** `docs/superpowers/specs/2026-11-30-context-plain-alerts-design.md` (wording reference: `docs/guide/market-context-guide.md`).

## Global Constraints
- No backend / API / signal-logic change; BULLISH/BEARISH signal text stays `▲ BULLISH · buy CE  hh:mm` / `▼ BEARISH · buy PE  hh:mm`.
- Borderline = `0.8 × w_min ≤ |w_day| < w_min`; below the cut-off the text says "leaning … not confirmed", never "expected".
- Cool-down 5 minutes per rule (market time = state `t`), auto-close 60 s, max 3 visible, newest on top.
- Pop-ups only in Live, or in Replay while `playing`; only for enabled rules (`context.show_iv` / `context.show_oi`); only when a pane shows the NIFTY 50 index.
- Signed numbers use the real minus `−` (existing `signed()` in `format.ts`).
- Branch `feature/context-alerts` (from `main`, which has the gap/room + why-no-bias work); verify with `make check` and `make e2e`.

## Review Focus
- Score flickering 0.49 ↔ 0.51 every minute → at most one pop-up per rule per 5 min (Task 1 test `step_cooldown_holds_flicker`).
- Page load mid-session → no pop-up for the state already showing (Task 1 test `step_first_is_silent`).
- n/a minutes (no option data, early morning) → no pop-up text with `null` numbers; level `na` is silent (Task 1 test `na_never_fires`).
- Replay jumped backwards / to another day → no burst of stale pop-ups (Task 3: tracker reset on `t` going backwards).
- Both NIFTY panes visible → one pop-up, not two (Task 3: single mount in `Chart.tsx`).

---

### Task 1: Pure level / text / cool-down module

**Files:**
- Create: `web/src/context/alerts.ts`
- Test: `web/src/context/alerts.test.ts`

**Interfaces:**
- Produces:
  - `type Level = "na" | "early" | "none" | "borderline" | "against" | "vix_low" | "overpriced" | "confirming" | "signal"`
  - `type Dir = -1 | 0 | 1`
  - `ruleLevel(s: ContextState, wMin: number): { level: Level; dir: Dir }` — order: `na_reason` set or `w_day == null` → `na`; bias BULLISH/BEARISH → `signal` (dir from bias); `no_bias_reason` startsWith `before` → `early`; `15m writing opposes` → `against`; `VIX not high` → `vix_low`; `CE rich`/`PE rich` (any case) → `overpriced`; startsWith `confirming` → `confirming`; else by score: `≥ 0.8·wMin` → `borderline`, else `none`. `dir = sign(w_day)` except `signal`.
  - `dirLabel(dir: Dir): string` → `"▲ UP"` / `"▼ DOWN"` / `"—"`
  - `shortState(level: Level, s: ContextState): string` → box suffix per spec table (`borderline`, `no clear side`, `15m selling against`, `VIX low`, `CE overpriced`/`PE overpriced`, `confirming 2/3`, `before 09:30`; `""` for `signal`/`na`)
  - `alertText(rule: "iv" | "oi", s: ContextState, wMin: number, lv: { level: Level; dir: Dir }): { title: string; body: string }`
  - `interface Track { key: string; lastAt: number }`
  - `step(prev: Track | undefined, key: string, t: number, cooldownS = 300): { track: Track; fire: boolean }`

- [ ] **Step 1: Write the failing tests** (`st()` helper as in `format.test.ts`)

```ts
it("levels", () => {
  expect(ruleLevel(st({ w_day: 0.45 }), 0.5)).toEqual({ level: "borderline", dir: 1 });
  expect(ruleLevel(st({ w_day: -0.2 }), 0.5)).toEqual({ level: "none", dir: -1 });
  expect(ruleLevel(st({ w_day: 1, no_bias_reason: "15m writing opposes" }), 0.25)).toEqual({ level: "against", dir: 1 });
  expect(ruleLevel(st({ w_day: 0.6, no_bias_reason: "CE rich" }), 0.5).level).toBe("overpriced");
  expect(ruleLevel(st({ w_day: -0.9, bias: "BEARISH" }), 0.5)).toEqual({ level: "signal", dir: -1 });
  expect(ruleLevel(st({ na_reason: "no option data" }), 0.5).level).toBe("na");
});
it("borderline text never says expected", () => {
  const t = alertText("iv", st({ w_day: 0.48, t: T1320 }), 0.5, { level: "borderline", dir: 1 });
  expect(t.title).toBe("▲ Leaning UP · OI+IV · 13:20");
  expect(t.body).toContain("0.48"); expect(t.body).toContain("0.5 cut-off"); expect(t.body).not.toMatch(/expected/i);
});
it("overpriced names IV and VIX", () =>
  expect(alertText("oi", st({ w_day: 1, vix: 16.2, ce: { iv: 22.0, verdict: "RICH" }, pe: {}, no_bias_reason: "CE rich" }), 0.25, { level: "overpriced", dir: 1 }).body)
    .toContain("IV 22.0 vs VIX 16.2"));
it("step_first_is_silent", () => expect(step(undefined, "borderline:1", 1000).fire).toBe(false));
it("step fires on change after cooldown", () => expect(step({ key: "none:0", lastAt: 0 }, "borderline:1", 300).fire).toBe(true));
it("step_cooldown_holds_flicker", () => {
  let tr: Track = { key: "borderline:1", lastAt: 0 }, fired = 0;
  ["one:1", "borderline:1", "one:1", "borderline:1"].forEach((k, i) => { const r = step(tr, k, 60 * (i + 1)); tr = r.track; fired += +r.fire; });
  expect(fired).toBe(0); // all inside 5 min
  expect(step(tr, "one:1", 360).fire).toBe(true); // still different after the cool-down → shown once
});
it("na_never_fires", () => expect(step({ key: "borderline:1", lastAt: 0 }, "na:0", 9999).fire).toBe(false));
```

- [ ] **Step 2: Run** `cd web && npx vitest run src/context/alerts.test.ts` — Expected: FAIL (module missing).

- [ ] **Step 3: Implement `alerts.ts`.** Key = `` `${level}:${dir}` ``; `step`: no prev → `{track:{key,lastAt:t}, fire:false}`; `na` key → never fire, keep prev; `key !== prev.key && t - prev.lastAt >= cooldownS` → fire, `track = {key, lastAt: t}`; otherwise keep `prev` (so a held change fires once the cool-down ends if still current). Title = `<arrow> <Leaning UP | No clear side | Day leans UP · dip | Sellers lean UP · VIX low | Sellers lean UP · calls overpriced | Confirming UP | BUY CE> · <OI+IV|Raw OI> · <hh:mm IST>`. Bodies, one per level, in the guide's words, naming score (`signed(w,2)`) and cut-off (`wMin` with `:g`-style formatting, e.g. `0.5`, `0.25`); `PUT selling`/`CALL selling` for dir 1/−1; overpriced body includes `IV <x.x> vs VIX <y.y>` from the side to buy (`ce` for UP, `pe` for DOWN); signal body includes `since hh:mm` from `bias_since`.

- [ ] **Step 4: Run** the same command — Expected: PASS.

- [ ] **Step 5: Commit** `git add web/src/context/alerts.ts web/src/context/alerts.test.ts && git commit -m "Market context: plain levels and alert text"`

### Task 2: Box rule line shows direction

**Files:**
- Modify: `web/src/context/format.ts` (`ruleLine`), `web/src/context/ContextBox.tsx` (pass `w_min`; colour class), `web/src/styles.css` (`.ctx-dir-up` `#26a69a`, `.ctx-dir-down` `#ef5350`)
- Test: `web/src/context/format.test.ts` (`ruleLine` block)

**Interfaces:**
- Consumes: `ruleLevel`, `dirLabel`, `shortState` (Task 1)
- Produces: `ruleLine(writing: ContextWriting, s: ContextState, wMin: number): string`

- [ ] **Step 1: Replace the `ruleLine` tests**

```ts
expect(ruleLine("iv", st({ w_day: 0.45 }), 0.5)).toBe("OI+IV  ▲ UP 0.45 · borderline");
expect(ruleLine("oi", st({ w_day: 1, no_bias_reason: "15m writing opposes" }), 0.25)).toBe("Raw OI ▲ UP 1.00 · 15m selling against");
expect(ruleLine("iv", st({ w_day: -0.6, no_bias_reason: "PE rich" }), 0.5)).toBe("OI+IV  ▼ DOWN 0.60 · PE overpriced");
expect(ruleLine("iv", st({ w_day: -0.883, bias: "BEARISH", bias_since: Date.UTC(2026, 10, 27, 4, 55) / 1000 }), 0.5)).toBe("OI+IV  ▼ DOWN 0.88 ▼ BEARISH · buy PE  10:25");
expect(ruleLine("oi", st({ w_day: 0 }), 0.25)).toBe("Raw OI — 0.00 · no clear side");
expect(ruleLine("iv", st({}), 0.5)).toBe("OI+IV  NO BIAS");
```
(Score shown unsigned after the arrow: the arrow carries the sign.)

- [ ] **Step 2: Run** `cd web && npx vitest run src/context/format.test.ts` — Expected: FAIL.
- [ ] **Step 3: Implement** the new `ruleLine`; in `ContextBox`, `wMin = r.data?.params.w_min as number ?? (writing === "iv" ? 0.5 : 0.25)`, and add `data-dir="up|down|flat"` on `.ctx-rule` for the colour (bias colour rule stays and wins when a signal shows).
- [ ] **Step 4: Run** `cd web && npx vitest run src/context && npx tsc --noEmit -p tsconfig.json` — Expected: PASS, no type errors.
- [ ] **Step 5: Commit** `git commit -am "Market context: rule lines show UP / DOWN"`

### Task 3: Pop-up stack

**Files:**
- Create: `web/src/context/ContextAlerts.tsx`
- Modify: `web/src/pages/Chart.tsx` (one mount after the cards slot), `web/src/styles.css` (`.ctx-alerts` fixed top-right under the header, `z-index` above charts; `.ctx-alert` card in the box's palette)
- Test: `web/e2e/smoke.spec.ts` (new block, context API mocked)

**Interfaces:**
- Consumes: `useMarketContext`, `pickState` (`context/pick.ts`), `contextDate`, `ruleLevel`, `alertText`, `step`, `Track` (Task 1), `useReplay`
- Produces: `ContextAlerts({ live, nifty }: { live: boolean; nifty: boolean })`; DOM: container `data-testid="ctx-alerts"`, each card `data-testid="ctx-alert"` with `data-rule` (`iv|oi`) and `data-level`, close button `aria-label="Close alert"`.

- [ ] **Step 1: Write the failing e2e block** in `smoke.spec.ts` (after the existing context-box assertions): `page.route("**/api/v1/context?*", …)` fulfils a `ContextOut` with `params.w_min` (0.5 for `writing=iv`, 0.25 for `oi`) and one state whose `t` advances each call; first response `w_day 0.1` (level none), later responses `w_day 0.45` with `t` ≥ first `t` + 300. Switch to Live (`mode-live`), then:

```ts
const alert = page.getByTestId("ctx-alert").filter({ has: page.locator('[data-rule="iv"]') }).or(page.locator('[data-testid="ctx-alert"][data-rule="iv"]'));
await expect(alert).toHaveCount(1, { timeout: 40_000 });          // one, after the level change
await expect(alert).toHaveAttribute("data-level", "borderline");
await expect(alert).toContainText("Leaning UP");
await expect(page.getByTestId("ctx-rule-iv")).toContainText("▲ UP 0.45 · borderline");
await alert.getByRole("button", { name: "Close alert" }).click();
await expect(alert).toHaveCount(0);
```
Unroute after the block so later specs see the real API.

- [ ] **Step 2: Run** `make e2e` — Expected: the new block FAILS (no `ctx-alert`).
- [ ] **Step 3: Implement `ContextAlerts`.** Active when `nifty && (live || playing)`; per enabled rule call `useMarketContext("NIFTY", live, live ? undefined : contextDate(false, cursor, null), rule, active && enabled)`; state = `live ? last : pickState(series, cursor)`. Keep `useRef<Record<rule, Track>>`; on each new state `t`: reset that rule's track if `t` < its `lastAt` or the date changed; `step()`; on `fire` push `{id, rule, level, title, body}` to the front, cap 3, `setTimeout` 60 000 ms to remove (cleared on unmount / ✕). In `Chart.tsx` mount `<ContextAlerts live={live} nifty={…} />` where `nifty` = some pane with `kind === "index"` whose instrument `tradingsymbol === "NIFTY 50"` (same lookup as `ChartPane`).
- [ ] **Step 4: Run** `make check` then `make e2e` — Expected: all green (re-run a single flaky unrelated spec on its own if one fails, as known flaky).
- [ ] **Step 5: Commit** `git add -A web && git commit -m "Market context: plain pop-up alerts"`

### Task 4: Docs and hand-off
- [ ] Update `docs/STATE.md` (feature line under the market-context entries: levels, cool-down, mount point, testids) and the guide's note "(A planned change will show ▲ UP / ▼ DOWN…)" → present tense.
- [ ] `make check` green; commit `Market context: state + guide for plain alerts`.
- [ ] Cherry-pick this branch's commits onto `feature/sensex-multiview` in `../nifty-platform-dev` (regenerate `web/src/api/*` on conflict); `make check` there; ask the user to restart dev.
- [ ] Switch this checkout back to `feature/chart-toolbar`.

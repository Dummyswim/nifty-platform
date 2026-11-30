# Chart toolbar redesign Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the Chart page's cluttered single toolbar with direction B: a focused top row (symbol + price, timeframes, mode, layout), a tucked-away drawing rail beside the charts, and a bottom replay bar.

**Architecture:** Frontend only. Pure helpers (`chart/quote.ts`, additions to `replay/logic.ts`) carry the logic and the unit tests; React components (`chart/ToolRail.tsx`, `chart/icons.tsx`, a rewritten `replay/ReplayBar.tsx`) and `pages/Chart.tsx` carry the layout. The active pane reports its last price through a new `onQuote` callback, mirroring the existing `onTimes`.

**Tech Stack:** React 18 + TypeScript, zustand, lightweight-charts (existing), vitest, Playwright.

**Spec:** `docs/superpowers/specs/2026-11-28-chart-toolbar-design.md`

## Global Constraints
- No backend/API changes; no new npm dependencies; icons are inline SVG (`stroke="currentColor"`).
- Never invent prices: change/% only vs the previous session's close **if that bar is loaded**, else price alone.
- Sessions are IST calendar days (UTC+05:30); times shown to the user are IST.
- The pane legend and `.context-box` (Market context) must never be covered: the rail is a column in `.chart-row`, not an overlay.
- Drawing rail is **hidden by default**; open state remembered in `localStorage` key `nifty.draw.open` (`"1"`/`"0"`), every access wrapped in try/catch.
- Keep existing e2e hooks: `data-tf`, `data-tool`, `data-testid` `layout-1|2|3`, `mode-live`, `mode-history`, `toggle-indicators`, `replay-badge`; labels `Symbol`, `Speed`, `Jump to (IST)`; button names `Step back`, `Step forward`, `Play`/`Pause`, `Exit replay`, `Go`.
- Verify with `make check` (tsc + vitest + backend) and `make e2e` from the repo root.

## Review Focus
- **Stepping/playing to the end of data while replaying:** `cursor` becomes `null` (logic.ts) but the bar must stay open until Exit. → Task 3 store test + Task 4 e2e.
- **Live → Replay:** pressing Replay in Live must switch to History first, then start 200 bars back, paused. → Task 4 e2e.
- **Only one session loaded / first bar of a session:** no previous-session close → price only, no change. → Task 1 tests.
- **Switching the active pane (2/3 layout):** the price tag must show the newly active pane's quote, not the old one. → Task 2 e2e.
- **`localStorage` throws (private mode):** rail stays tucked, page renders. → Task 5 unit test.

---

### Task 1: Price quote helper

**Files:**
- Create: `web/src/chart/quote.ts`
- Test: `web/src/chart/quote.test.ts`

**Interfaces:**
- Produces: `export interface Quote { last: number; prevClose: number | null; change: number | null; pct: number | null }`, `export function istDay(t: number): number` (IST calendar day index of a UTC epoch second: `Math.floor((t + 19800) / 86400)`), `export function lastQuote(t: number[], c: number[]): Quote | null`.

- [ ] **Step 1: Write the failing tests** in `quote.test.ts`:
  - `lastQuote([], [])` → `null`.
  - One session only: bars at 2026-11-26 03:45Z and 03:46Z with closes `[100, 101]` → `{ last: 101, prevClose: null, change: null, pct: null }`.
  - Two sessions: closes `[100, 102]` at 2026-11-25 09:59Z (15:29 IST) and `[105, 104]` at 2026-11-26 03:45Z/03:46Z → `last 104, prevClose 102, change 2, pct ≈ 1.9608` (`toBeCloseTo(1.9608, 3)`).
  - IST boundary: a bar at 2026-11-25 18:31Z (= 26 Nov 00:01 IST) counts as 26 Nov: `istDay(Date.UTC(2026,10,25,18,31)/1000) === istDay(Date.UTC(2026,10,26,3,45)/1000)`.
  - Daily bars (one bar per session): closes `[200, 210]` on consecutive days → `prevClose 200, change 10`.
- [ ] **Step 2: Run** `cd web && npx vitest run src/chart/quote.test.ts` → FAIL (module not found).
- [ ] **Step 3: Implement** `istDay` and `lastQuote`: last = `c[n-1]`; walk back to the last index whose `istDay` < `istDay(t[n-1])`; its close is `prevClose`; `pct = change / prevClose * 100`.
- [ ] **Step 4: Run** the same command → PASS.
- [ ] **Step 5: Commit** `git add web/src/chart/quote.ts web/src/chart/quote.test.ts && git commit -m "Chart toolbar: last price / previous-session change helper"`

### Task 2: Quote plumbing and price tag

**Files:**
- Modify: `web/src/chart/ChartView.tsx` (props near line 52; the places that call `setLegend` for the last visible bar, ~lines 195, 234, and the live merge ~258)
- Modify: `web/src/chart/ChartPane.tsx` (props line ~29; `reportTimes`/activation effect ~67-70)
- Modify: `web/src/pages/Chart.tsx` (state + render next to the Symbol select)
- Test: `web/e2e/zp-panes.spec.ts`, `web/e2e/smoke.spec.ts`

**Interfaces:**
- Consumes: `lastQuote`, `Quote` (Task 1).
- Produces: `ChartView` / `ChartPane` prop `onQuote?: (q: Quote | null) => void`; element `data-testid="quote"` in the toolbar with child `data-testid="quote-change"` only when `change !== null`.

- [ ] **Step 1: Write the failing e2e assertions.** In `smoke.spec.ts` after the chart has bars: `await expect(page.getByTestId("quote")).toHaveText(/\d[\d,]*\.\d{2}/);`. In `zp-panes.spec.ts`, after each pane activation (pane C, then back to pane A via `panes.nth(0).click({ position: { x: 40, y: 40 } })`), assert the quote equals that pane's legend close: parse `quote` with `Number(text.replace(/,/g, "").match(/\d+\.\d+/)![0])` and the active pane's `getByTestId("legend")` close with `/C (\d+\.\d+)/`, and `expect(quoteNum).toBeCloseTo(legendClose, 2)` (mouse moved off the chart first, so the legend shows the last bar).
- [ ] **Step 2: Run** `make e2e` → FAIL (`quote` not found).
- [ ] **Step 3: Implement.** `ChartView` calls `onQuote(lastQuote(c.t.slice(0, n), c.c.slice(0, n)))` wherever it updates the legend for the last visible bar (so replay shows the price at the cursor). `ChartPane` keeps the last quote in a ref and re-reports it when it becomes active (same as `lastTimes`), passing `onQuote` only for the active pane. `Chart.tsx` holds `quote` state and renders after the Symbol select: price with `toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })`; change as `+102.35 (+0.42%)` coloured `.up`/`.down`; nothing when `change === null`.
- [ ] **Step 4: Run** `make check` then `make e2e` → PASS.
- [ ] **Step 5: Commit** `git commit -am "Chart toolbar: live price and change next to the symbol"`

### Task 3: Replay scrubber helpers and open state

**Files:**
- Modify: `web/src/replay/logic.ts`, `web/src/replay/store.ts`
- Test: `web/src/replay/logic.test.ts`, create `web/src/replay/store.test.ts`

**Interfaces:**
- Produces: `export function indexOfCursor(times: number[], tf: Tf, cursor: number | null): number` (index of the last shown bar: `visibleCount(...) - 1`, `-1` when empty); `export function cursorAtIndex(times: number[], tf: Tf, i: number): number | null` (shows bars `0..i`; `i >= times.length - 1` → `null`; clamps `i < 0` to 0). Store gains `open: boolean` (default `false`); `exit()` sets `{ cursor: null, playing: false, open: false }`.

- [ ] **Step 1: Write failing tests.** `logic.test.ts`: for `times = [0, 60, 120, 180]`, tf `1m`: `cursorAtIndex(times, "1m", 1) === 120`; `indexOfCursor(times, "1m", 120) === 1`; round-trip for i in 0..2; `cursorAtIndex(times, "1m", 3) === null`; `indexOfCursor(times, "1m", null) === 3`; `indexOfCursor([], "1m", null) === -1`. `store.test.ts`: `set({ open: true, cursor: 120 })` then `set({ cursor: null })` keeps `open === true`; `exit()` → `open === false`, `cursor === null`.
- [ ] **Step 2: Run** `cd web && npx vitest run src/replay` → FAIL.
- [ ] **Step 3: Implement** both helpers (reuse `visibleCount`, `barEnd`) and the `open` field.
- [ ] **Step 4: Run** → PASS.
- [ ] **Step 5: Commit** `git commit -am "Replay: scrubber index helpers and an open flag that survives reaching the end"`

### Task 4: Replay button and bottom replay bar

**Files:**
- Modify: `web/src/replay/ReplayBar.tsx` (becomes the bottom bar), `web/src/pages/Chart.tsx`, `web/src/styles.css`
- Create: `web/src/chart/icons.tsx`
- Test: `web/e2e/smoke.spec.ts` (replay section ~lines 61-74)

**Interfaces:**
- Consumes: `cursorAtIndex`, `indexOfCursor`, store `open` (Task 3); existing `stepCursor`, `jumpCursor`, `istToEpoch`, `SPEEDS`.
- Produces: `icons.tsx` exports small components `IconSelect, IconTrend, IconHLine, IconRect, IconText, IconPlay, IconPause, IconStepBack, IconStepFwd, IconReplay, IconLayout1, IconLayout2, IconLayout3, IconIndicators` (16×16 SVG, `aria-hidden`). Toolbar button `data-testid="replay-open"` (aria-label `Replay`). `ReplayBar` renders only when `open`, placed below `.chart-row` (above `.cards`).

- [ ] **Step 1: Update the e2e replay section first:** before `Jump to (IST)`, add `await page.getByTestId("replay-open").click();` and `await expect(page.getByTestId("replay-bar")).toBeVisible();`. After `Exit replay`, add `await expect(page.getByTestId("replay-bar")).toHaveCount(0);`. Add a Live case in `smoke.spec.ts` where Live is already exercised: click `mode-live`, then `replay-open` → `mode-history` has `aria-pressed="true"` and `replay-badge` is visible.
- [ ] **Step 2: Run** `make e2e` → FAIL (`replay-open` not found).
- [ ] **Step 3: Implement.** Remove `<ReplayBar>` from the toolbar; add the Replay button in the right-hand group. On click: if live, do what the History button does; then `set({ open: true, playing: false, cursor: stepStart(times, tf) })`; disabled when `times.length === 0`. Bar (`data-testid="replay-bar"`, `role="group"`, `aria-label="Replay"`), left to right: badge (`replay-badge`, shown while `open`), Step back, Play/Pause, Step forward (same aria-labels as today, icon content), Speed select, `<input type="range" aria-label="Replay position" min=0 max={times.length-1} value={indexOfCursor(...)}>` whose change sets `cursor: cursorAtIndex(...)` and `playing: false`, current bar time in IST (`en-GB`, `Asia/Kolkata`, day/month/hour/minute), Jump to (IST) + Go, Exit replay. Playing to the end keeps the bar open (cursor null, scrubber at max). Styles: `.replay-bar` like `.toolbar` but `border-top`, range input `flex: 1`.
- [ ] **Step 4: Run** `make check` and `make e2e` → PASS.
- [ ] **Step 5: Commit** `git commit -am "Chart toolbar: Replay button and bottom replay bar with scrubber"`

### Task 5: Tucked drawing rail

**Files:**
- Create: `web/src/chart/ToolRail.tsx`, `web/src/chart/railPref.ts`, `web/src/chart/railPref.test.ts`
- Modify: `web/src/pages/Chart.tsx` (remove the Drawing tools group; render the rail as the first child of `.chart-row`), `web/src/styles.css`
- Test: `web/e2e/smoke.spec.ts` (~line 43), `web/e2e/zp-panes.spec.ts` (~line 154)

**Interfaces:**
- Consumes: `Tool` type from `chart/ChartView`, icons from Task 4.
- Produces: `railPref.ts`: `export function readRailOpen(storage?: Pick<Storage, "getItem">): boolean` (true only for `"1"`; false on missing/throw) and `export function writeRailOpen(open: boolean, storage?: Pick<Storage, "setItem">): void` (swallows throws); default `storage` is `localStorage`. `ToolRail({ tool, onTool, open, onOpen }: { tool: Tool; onTool: (t: Tool) => void; open: boolean; onOpen: (o: boolean) => void })`. Tucked: `<button data-testid="rail-open" aria-label="Show drawing tools">›</button>` 12 px wide, full height. Open: `<nav data-testid="tool-rail" aria-label="Drawing tools">` with one `button[data-tool=…]` per tool (aria-label and `title` = today's labels "Select", "Trend line", "Horizontal line", "Rectangle", "Text", `aria-pressed`), and at the foot `<button data-testid="rail-close" aria-label="Hide drawing tools">‹</button>`.

- [ ] **Step 1: Write failing tests.** `railPref.test.ts`: `readRailOpen({ getItem: () => null })` false; `"1"` → true; `"0"` → false; getItem that throws → false; `writeRailOpen(true, { setItem: () => { throw new Error() } })` does not throw. E2E: in both specs, before `button[data-tool="hline"]` add `await page.getByTestId("rail-open").click();`. In `smoke.spec.ts` add, on a NIFTY pane, `await expect(page.getByTestId("tool-rail")).toHaveCount(0)` on first load (before opening) and, after opening, that the context box is still visible and not overlapped: `const rail = await page.getByTestId("tool-rail").boundingBox(); const ctx = await page.locator(".context-box").first().boundingBox(); expect(ctx!.x).toBeGreaterThanOrEqual(rail!.x + rail!.width);` (guard with `if (await page.locator(".context-box").count())` if the smoke data may not render it).
- [ ] **Step 2: Run** `cd web && npx vitest run src/chart/railPref.test.ts` and `make e2e` → FAIL.
- [ ] **Step 3: Implement** `railPref.ts`, `ToolRail.tsx`, wire state in `Chart.tsx` (`useState(() => readRailOpen())`, write on change). CSS: `.tool-rail { width: 38px; flex: none; display:flex; flex-direction:column; align-items:center; gap:2px; padding:6px 0; background: var(--panel); border-right: 1px solid var(--line); }`, `.rail-strip { width: 12px; flex: none; … }`; rail buttons transparent, active = accent text on `rgba(76,141,255,.12)`.
- [ ] **Step 4: Run** `make check` and `make e2e` → PASS.
- [ ] **Step 5: Commit** `git commit -am "Chart toolbar: drawing tools on a tucked-away left rail"`

### Task 6: Top-row order, timeframe overflow, restyle

**Files:**
- Modify: `web/src/pages/Chart.tsx`, `web/src/styles.css`
- Test: `web/e2e/zp-panes.spec.ts` or `smoke.spec.ts` (one new assertion)

**Interfaces:**
- Consumes: icons (Task 4); `TFS`, `TF_LABEL` from `chart/geometry`.
- Produces: constants in `Chart.tsx`: `MAIN_TFS: Tf[] = ["1m", "3m", "5m", "15m", "1h", "1d"]`, `MORE_TFS: Tf[] = ["10m", "30m"]`. The `⋯` button (`data-testid="tf-more"`, aria-label `More timeframes`, `aria-expanded`) opens a small popover of `button[data-tf]` for `MORE_TFS`; when the current tf is in `MORE_TFS` the `⋯` button shows its label and the "on" style. Closes on pick, Escape, or outside click.

- [ ] **Step 1: Write the failing e2e assertion:** click `tf-more`, click `button[data-tf="10m"]`, expect the active chart `data-tf="10m"` and `tf-more` to contain `10m`; then click `button[data-tf="5m"]` to restore what later steps expect.
- [ ] **Step 2: Run** `make e2e` → FAIL.
- [ ] **Step 3: Implement** the order from the spec (symbol + quote · `.seg` timeframes + `⋯` · Indicators · `.spacer` · Replay · History/Live · layout icons, keeping `layout-n` test ids and `title`s). Restyle: new `.seg` = one container (`background: #171d2c; border: 1px solid var(--line); border-radius: 7px; padding: 2px`) with borderless children; `.seg button.on { background: #24304a; color: var(--text); border-color: transparent; }` scoped to the toolbar so other pages' `button.on` is unchanged; Indicators as icon + text with the subtle active style; Live shows a small green dot (`#26a69a`). Visual separators `1px × 20px var(--line)` between groups.
- [ ] **Step 4: Run** `make check` and `make e2e` → PASS. Then load the app in a browser at 1280×800, check by DOM that the toolbar is one row (`.toolbar` height < 48 px) and take one screenshot with the rail open and the context box visible.
- [ ] **Step 5: Commit** `git commit -am "Chart toolbar: regrouped top row, timeframe overflow, quieter styling"`

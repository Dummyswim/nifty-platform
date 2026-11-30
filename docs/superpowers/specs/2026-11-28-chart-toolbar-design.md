# Chart toolbar redesign (direction B: chart-terminal layout) — design

Branch `feature/chart-toolbar`, cut from `main` at b0a46c9. Frontend only (`web/`).

## Intent
The Chart page's top toolbar ([Chart.tsx](../../../web/src/pages/Chart.tsx), [ReplayBar.tsx](../../../web/src/replay/ReplayBar.tsx))
is one row of ~30 equally weighted controls: replay controls first, four groups using the same blue "on"
state, drawing tools as text buttons. The user finds it **cluttered and dated**. They compared three
mockups (tidy single row / chart-terminal layout / minimal bar + command palette) and chose **B**:
the top row keeps only what defines what is on screen; drawing tools and replay move to the chart edges.

## Goals
- Top row, left to right: **symbol** dropdown with **last price and change** · **timeframes** 1m 3m 5m
  15m 1H 1D, plus a `⋯` menu holding 10m and 30m · **Indicators** · *(flex space)* · **Replay** ·
  **History / Live** · **layout** 1/2/3 (icons).
- One visual language: quiet segmented groups, one subtle highlight per group (no solid-blue buttons).
- **Drawing tools** on a left **rail** of icons (Select, Trend line, Horizontal line, Rectangle, Text) with
  tooltips. **Tucked away by default**: a 12 px strip with `›` shows it; `‹` at the rail's foot hides it.
  Open/closed is remembered per browser (same pattern as the Indicators sidebar, `localStorage`).
- **Replay** becomes a bottom bar shown only while replaying: REPLAY badge · step back · play/pause ·
  step forward · speed · **scrubber** over the loaded bars · current bar time (IST) · jump-to · exit.

## Non-goals
- No backend/API changes. No new dependencies (icons are inline SVG).
- No keyboard shortcuts, command palette, or light theme.
- No change to panes, the indicator sidebar, the option picker, prefs/layout persistence, or engines.

## Anti-goals (a failure even if it works)
- Anything covering the chart's top-left: the pane **legend** (top 8 px) and the **Market context panel**
  (`.context-box`, top 34 px, per pane, collapsible ▾/▸) must stay fully visible and usable. The user
  explicitly requires the context panel to remain available.
- An invented number in the price/change readout.
- Hiding a control the user had before (every current control remains reachable).

## Constraints
- AGENTS.md: smallest diff, no unlisted dependencies, IST at the edges, never invent prices.
- Existing e2e (`web/e2e/smoke.spec.ts`, `web/e2e/zp-panes.spec.ts`) drives the toolbar via
  `data-tf`, `data-tool`, `data-testid` (`layout-n`, `mode-live`, `mode-history`, `toggle-indicators`,
  `replay-badge`), labels `Symbol`, `Jump to (IST)`, and buttons `Step forward`, `Exit replay`. Keep these
  hooks where possible; update specs where a control moved (e.g. replay controls now live in the bar).

## Approaches
- **A. Tidy single row** — regroup and restyle in place. Least change, but the row stays long.
- **B. Chart-terminal layout (chosen)** — tools to the edges, frees the most space, nothing hidden behind typing.
- **C. Minimal bar + Ctrl+K switcher** — cleanest, but more typing and less at-a-glance.
- Build approach: rework the existing React components and CSS. An icon library was rejected
  (new dependency); a UI kit would be a rewrite for a layout change.

## Decided
- **Rail placement:** a column in `.chart-row` beside the panes (not an overlay). Open = 38 px rail,
  tucked = 12 px strip. Panes shrink accordingly, so legend and context panel move with the pane and are
  never covered. One rail for all panes; the tool applies as today (finishing a drawing returns to Select).
- **Rail collapse:** option 2 (fold to an edge strip), hidden by default (user choice).
- **Replay button:** if Live, switch to History first (as Live does the reverse today), then start where
  Play starts today (`stepStart`: 200 bars back from the end), paused, and show the bottom bar. Exit hides it.
- **Price readout (builder's call, approved):** last close of the active pane. Change and % vs the
  **previous session's close only if that bar is in the loaded data**; otherwise show the price alone.
  Option panes show the contract's last price the same way.

## Left to the builder
- How the active pane exposes last close / previous-session close to the toolbar (extend the existing
  `onTimes` callback or a sibling callback).
- Scrubber mechanics (range input over bar indices mapped through the existing cursor helpers).
- Exact icon paths, spacing, and the `⋯` menu implementation.
- Tests: unit tests for the price/change derivation and the scrubber index↔cursor mapping; e2e updated
  for moved controls plus a check that the rail toggles and the context box stays visible.

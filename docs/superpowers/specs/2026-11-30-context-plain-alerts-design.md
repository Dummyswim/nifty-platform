# Market context: plain-language direction and pop-up alerts — design (short)

Approved by the user in conversation, 2026-11-30.

## Intent
The user is new to options. The box's rule lines (`OI+IV  PUT 0.45 NO BIAS (writing < 0.5)`) were read
the wrong way round: "PUT" was taken as "down" when put *selling* means **up**. The user wants the box to
say the direction plainly, and short-lived pop-ups that explain each change in teaching language
("PUT 0.48: just under the 0.5 cut-off, so borderline; sellers lean up, not confirmed yet").

## Goals
- Rule lines show the **direction** (`▲ UP` green / `▼ DOWN` red) and a short plain state, not PUT / CALL.
- Pop-up alerts, top-right, one stack for the whole app: plain explanation of a rule's level when it changes.
- A reference guide, `docs/guide/market-context-guide.md` (written), uses the same words.

## Non-goals / anti-goals
- No change to the signal logic, thresholds or the `▲ BULLISH · buy CE` / `▼ BEARISH · buy PE` text.
- No server or API change.
- Never sound more certain than the rule: below the cut-off is "leaning, not confirmed", never "expected".
- No pop-up flood: a score flickering around a cut-off must not fire repeatedly.

## Approaches
1. **Browser-side (picked).** The box already polls `/context` every 15 s with scores, cut-offs
   (`params.w_min` / `w_exit`), bias and `no_bias_reason`. The browser maps each rule's state to a level,
   compares it with the last one, and raises a pop-up on change. No backend work; wording is easy to tune.
2. Server-side alert list per minute. Same messages in every client, but it touches backend, API and web for
   the same result. Rejected as more work for no user-visible gain.
3. Summary every N minutes / only on BUY signals (alert triggers). The user picked "on level change, with a
   cool-down".

## Design
**Level per rule** (pure function of a `ContextState` + the rule's `w_min`):

| Level | When | Box suffix |
|---|---|---|
| `na` | `na_reason` set, or no score | (unchanged n/a text) |
| `early` | `no_bias_reason` = `before …` | `· before 09:30` |
| `none` | \|score\| < 0.8 × w_min | `· no clear side` |
| `borderline` | 0.8 × w_min ≤ \|score\| < w_min, no bias | `· borderline` |
| `against` | reason `15m writing opposes` | `· 15m selling against` |
| `vix_low` | reason `VIX not high` | `· VIX low` |
| `overpriced` | reason `CE rich` / `PE rich` | `· CE overpriced` / `· PE overpriced` |
| `confirming` | reason `confirming n/3` | `· confirming n/3` |
| `signal` | bias BULLISH / BEARISH | existing `▲ BULLISH · buy CE  hh:mm` text |

Direction: score > 0 → `▲ UP`, < 0 → `▼ DOWN`, 0 → `—`. The level key for change detection is
`level + direction` (so UP-borderline → DOWN-borderline is a change). `confirming` counts as one level
whatever n is.

**Box line**: `OI+IV  ▲ UP 0.45 · borderline` (arrow + UP/DOWN coloured green/red).

**Pop-up text**: a title (`▲ Leaning UP · OI+IV · 13:20`) and 1–2 plain sentences per level and direction,
naming the score and cut-off, in the guide's wording. Examples:
- borderline: "PUT selling 0.48, just under the 0.5 cut-off: borderline. Sellers lean UP; not confirmed yet."
- against: "The day leans UP (1.00), but in the last 15 minutes sellers sold calls: a short-term dip.
  The day isn't bearish; wait for it to line up again."
- overpriced: "Sellers lean UP, but calls are overpriced (IV 22.0 vs VIX 16.2). Expect big swings; use smaller size."
- signal: "All checks pass: sellers lean UP, VIX high, calls fairly priced. Buy-CE setup since 11:14."

**When**: a pop-up fires when a rule's level key differs from the last one *shown* for that rule, and at
least 5 minutes have passed since that rule's last pop-up; a change inside the cool-down is held and shown
when it ends if still current (only the latest). The first state after load sets the baseline silently.
Live: driven by each poll. Replay: only while playing (cursor moving forward), baseline reset on a jump or
a new day; not in plain History browsing.

**Pop-up behaviour**: top-right stack, newest on top, max 3 visible; auto-closes after 60 s; ✕ closes now.
Only on NIFTY index panes' context data; one stack for the app (two panes showing NIFTY → one alert).
Shown only for rules the user has enabled (`context.show_iv` / `context.show_oi`).

## Left to the builder
Component and store placement, exact styling, test ids, and the full message wording per level (keeping the
guide's vocabulary).

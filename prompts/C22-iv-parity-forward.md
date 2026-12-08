# C22 – IV against the parity-implied forward (fix: OI+IV score pinned at ±1)

> For Claude on `main2`. Follow `AGENTS.md`. Commit locally as `C22: …`, never push. Bug fix; no new signals.

## Why (evidence, 1–4 Dec 2026, dev DB)
IV is computed from NIFTY spot (forward = spot·e^{rT}). The forward implied by the option prices themselves,
F = K + (C − P)·e^{rT}, differs from that by −37 to +88 pts, and the gap is largest at the previous close, which is the
IV filter's baseline. So at one strike CE and PE IV differ by 3–7 vol pts (3 Dec 14:00, K25600: CE 18.2, PE 11.3), and
every leg on one side "rises" vs yesterday. The OI+IV rule then counts no selling on that side: the score sat at
+1.00 all day on 3 Dec and at −1.00 on 1, 2 and 4 Dec. The CE/PE FAIR/CHEAP verdicts carry the same error.
Repro scripts: `data/exports/nifty_2026-12-01_04/` (untracked) plus the strike table in the user's chat.

## Change
- `nifty.options`: `parity_forward(pairs, r, t)` = median of K + (C − P)·e^{rT} over the 3 strikes nearest spot whose CE
  and PE closes are both fresh (same minute, ≤ `max_stale_s`). None when no pair.
- IV uses that forward (Black-76; equivalent: pass S' = F·e^{−rT} to the existing `implied_vol`). No pair: fall back to
  spot·e^{rT} and label the minute's IVs `proxy` (state flag).
- Apply everywhere context IV is made: per-leg IV, ATM side IV and verdicts, the previous-close IV baseline (the previous
  session's own parity forward at its last bar), `_own_iv` history. Options page chain (`options_routes.py`): same forward.
- Health flag (state flag + box note): OI+IV and Raw OI day scores point opposite ways with both |score| ≥ 0.5
  ("filter and raw OI disagree"). A data check, not a signal; expected rare after this fix.
- No threshold or parameter changes. ASK before changing any.

## Acceptance
- Unit tests: parity forward on synthetic prices (known F), stale-pair exclusion, fallback flag, CE IV == PE IV at a
  strike when prices satisfy parity.
- On 1–4 Dec (dev DB, script, not a test): near-ATM CE vs PE IV within 1 vol pt at 09:30/11:00/13:00/15:00; report the
  share of minutes the OI+IV `w_day` sits at exactly ±1 before vs after, and the new 3 Dec 10:00–15:00 readings.
  Report these numbers to the user; do not tune anything to them.
- `make check` green. Docs: `docs/guide/market-context-guide.md` (one paragraph: IV now uses the option-implied forward),
  STATE deviation note.

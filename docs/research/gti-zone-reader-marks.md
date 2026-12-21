# GTI marks of `pine.zone_reader` version 2 on stored sessions (descriptive)

**Descriptive only: no costs, no held-out split, no random twin, not a test of an edge.** Run 2026-12-21 on the dev
database, NIFTY 50, 3m, defaults plus `stall_marks` and `proxy_colors` on. Script:
`scripts/research/gti_zone_reader_marks.py` (W rows re-run after the W neck fix; 4-flag and double trap re-run after
the noise fix, both the same day).

- Sessions: 750 (2023-12-04 .. 2026-12-21); futures flow (ticks) on 16 of them (2026-11-30 .. 2026-12-21).
- Coloured-candle readings: 168 from futures flow, 10,535 from the price-only proxy colour (proxy is off by default).
- Move = close N bars after the bar that completes the mark minus that bar's close, signed in the mark's direction
  (M, short marks: down is positive), same session only. Baseline mean |move| over all bars: 19.7 pts (5 bars),
  27.8 pts (10 bars). Stall marks have no direction: their column is the mean |move|.

| Mark | n | in flow sessions | mean move 5 bars | share > 0 | mean move 10 bars | share > 0 |
|---|---|---|---|---|---|---|
| 3-flag (T-01) | 991 | 21 | +0.4 | 50 % | −0.6 | 50 % |
| 4-flag (T-02) | 178 | 3 | −1.3 | 49 % | −1.9 | 52 % |
| M (T-03) | 452 | 13 | −0.0 | 43 % | +1.4 | 47 % |
| M FAKE | 866 | 26 | −2.0 | 46 % | −1.7 | 45 % |
| W (T-05) | 46 | 0 | −6.3 | 39 % | −14.2 | 35 % |
| W FAKE | 554 | 11 | −0.7 | 50 % | −0.8 | 49 % |
| W (shark) | 9 | 0 | −9.2 | 22 % | +7.9 | 62 % |
| W (whale) | 6 | 1 | +20.6 | 67 % | +29.8 | 83 % |
| W whale + shark | 4 | 0 | +0.7 | 50 % | −2.7 | 50 % |
| double trap (T-09) | 395 | 9 | −0.4 | 50 % | −0.1 | 50 % |
| stall, any (T-08), mean \|move\| | 19,300 | 381 | 19.4 | – | 27.4 | – |

What it says (and does not):
- No mark moves price its way more than a coin flip at 5 or 10 bars. The real M is flat; the three-attempt W (46)
  went the wrong way on average; whale / shark counts are too small to read.
- FAKE M / W are not reliably "wrong" either: they too sit near 50 %.
- Stall marks do not precede smaller moves (19.4 vs the 19.7 baseline).
- Noise fix (same day): the double trap first fired ~15 times a session (running day high / low and 1-bar pivots
  counted as levels; 11,398 marks), the 4-flag ~4 (2,959). Now the trap only takes outer zone edges and the previous
  day's high / low (0.53 a session) and the 4-flag needs bodies >= 0.5 of the range (0.24 a session). Still ~50 %.
- Futures-flow sessions are too few (16) for any flow-dependent reading; the candle readings that use volume z
  (strong doji) mostly ran without it.

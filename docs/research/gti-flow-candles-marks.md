# GTI marks of `pine.flow_candles` version 2 on stored sessions (descriptive)

**Descriptive only: no costs, no held-out split, no random twin, not a test of an edge.** Run 2026-12-21 on the dev
database, NIFTY 50, 3m, defaults plus every GTI switch on. Script: `scripts/research/gti_flow_marks.py`.

- Sessions: 750 (2023-12-04 .. 2026-12-21). Futures flow (ticks) exists on 16 of them (2026-11-30 .. 2026-12-21), and
  every mark needs flow, so all marks come from those 16 days.
- Move = the close N bars after the bar that completes the mark, minus that bar's close. It is signed in the mark's
  direction (role buy +1, sell −1) and measured within the same session only.
  - Neutral marks (lock box, sweep, mixed cluster) show the mean |move|, so their "> 0" is 100 % by construction.
  - ST is signed with `st_dir` +1 (the default: read as a buy).
  - Baseline mean |move| on flow sessions is 21.5 points over 5 bars and 30.5 points over 10 bars.

| Mark | n | per session | mean move 5 bars | share > 0 | mean move 10 bars | share > 0 |
|---|---|---|---|---|---|---|
| yellow lock box (I-02), \|move\| | 16 | 1.00 | 15.9 | – | 21.7 | – |
| lock break ↑ | 6 | 0.38 | −7.1 | 17 % | −6.4 | 50 % |
| lock break ↓ | 7 | 0.44 | −5.8 | 14 % | −4.0 | 29 % |
| trapped sellers (I-03) | 6 | 0.38 | −4.8 | 50 % | +2.9 | 50 % |
| trapped buyers (I-04) | 4 | 0.25 | +10.2 | 75 % | −3.5 | 25 % |
| fuel count (I-05) | 36 | 2.25 | +3.4 | 41 % | +4.4 | 47 % |
| blacks, close above (I-06) | 1 | 0.06 | +42.1 | 100 % | +28.5 | 100 % |
| LVT (I-09) | 78 | 4.88 | +6.2 | 56 % | +7.3 | 55 % |
| ST ↑ (I-09, st_dir +1) | 93 | 5.81 | −4.4 | 41 % | −4.2 | 46 % |
| BE (I-10) | 48 | 3.00 | −0.8 | 47 % | −2.9 | 49 % |
| SE (I-10) | 65 | 4.06 | +1.3 | 46 % | +7.2 | 50 % |
| bubble buy valid (I-07) | 20 | 1.25 | +4.4 | 60 % | −6.6 | 44 % |
| bubble buy invalid | 4 | 0.25 | +19.9 | 67 % | +4.3 | 50 % |
| bubble sell valid | 23 | 1.44 | −15.6 | 50 % | −12.0 | 50 % |
| bubble sell invalid | 5 | 0.31 | +9.2 | 25 % | +7.1 | 25 % |
| bull cluster (I-11) | 16 | 1.00 | +7.0 | 67 % | +14.0 | 60 % |
| bear cluster | 5 | 0.31 | +21.0 | 60 % | +29.8 | 50 % |
| mixed: sideways, \|move\| | 14 | 0.88 | 16.8 | – | 28.1 | – |
| 2 blacks: sweep (I-12), \|move\| | 1 | 0.06 | 10.0 | – | 52.1 | – |
| 2 blacks: sell on rise | 3 | 0.19 | +9.7 | 67 % | −15.8 | 50 % |
| 2 blacks: retrace | 1 | 0.06 | +33.2 | 100 % | +28.8 | 100 % |

What it says, and what it does not:
- Sixteen sessions are far too few to read anything. Most marks have under 25 cases, and a few have 1–6.
- The only marks with more than 40 cases are LVT, ST, BE, SE and the fuel count.
  - LVT moved its way slightly more often than not (56 % and 55 %, +6 to +7 points).
  - ST read as a buy went the wrong way (41 % at 5 bars). The other reading (`st_dir` −1, "ST = sell initiation") would
    show the same numbers with the sign flipped. The disputed direction of I-09 is worth re-checking at ~60 sessions.
  - BE and SE sit at a coin flip.
- After a yellow lock, price moved less than the baseline (15.9 against 21.5 points over 5 bars). The first break of the
  lock box mostly reversed (2 of 13 kept going after 5 bars), so in these few days the break was not a signal. The
  formula's "80 % short" claim is not visible here.
- Valid sell bubbles were followed by a move the other way on average (−15.6 points). n = 23.
- Re-run with ~60 tick sessions (~Mar 2027) before reading any of this as more than a description.

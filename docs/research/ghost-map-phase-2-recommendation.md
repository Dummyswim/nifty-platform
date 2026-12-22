# Ghost Map Phase 2: what we recommended and why

*Written 2026-12-22, when Phase 2 was started. Results are added at the end when the build is done.*

## The short version

- **What we did:** we built all of Phase 2 now, but every new rule is switched **off** by default. Ghost Map
  behaves exactly as it did after Phase 1 unless you turn a Phase 2 rule on.
- **What we can test today:** only the Bollinger Band rules, because they need price alone. Everything else needs
  futures volume, and we have it for only 16 trading days.
- **When the rest can be judged:** at about 60 days of tick data, around **March 2027**.
- **What Phase 1 told us:** at GTI's own rules there were too few trades to judge (15 in three years), and when
  the rules were loosened to get more trades, the results turned into losses. **Phase 2 cannot change that verdict
  today.**

## What Phase 2 is

Phase 2 is the part of GTI's method that reads **who is trading**, not just where price went:

| Rule | In plain words |
|---|---|
| I-01..I-12 | "Institutional candles": big buying or selling volume, traps, fuel, bubbles, buying end, clusters |
| X-04 | A trade when several buying signs gather at a buy zone and a W pattern breaks |
| S-06, S-09 | The volume profile: where most volume traded in a session, and its shape (P or b) |
| S-08 | Bollinger Bands: is the market squeezed (about to move) or flat (ranging)? |
| IR-01, IR-02 | His ranking of indicators, and his "volume profile + Bollinger + RSI" entry |

Some of these were already built in Phase 1 (step 1b), switched off: X-07, X-08, the trap rules and the yellow
lock.

## Why we built everything now instead of waiting

| Option | Good | Bad |
|---|---|---|
| **Build all now, switched off (chosen)** | In March the test runs the same day the data is ready; no rushed build then | Code that cannot be judged yet |
| Build only Bollinger now | Less code today | In March we would first have to build, then test |
| Stop Ghost Map after Phase 1 | No more effort spent | Half of his method would never be tested |

Building it now costs little and removes a delay later. Keeping it switched off means nothing you already use
changes.

## Why everything is switched off by default

1. **Nothing can be proven yet.** A rule that has never been judged should not change the trades you see.
2. **Phase 1's numbers stay comparable.** A test pins Ghost Map's defaults to the Phase 1 output exactly.
3. **No fake data.** Without futures volume these rules simply do not fire. We do not invent volume from price.

## Why the Bollinger confirmation is off too

GTI's confirmation score includes "price at the Bollinger band on the opposite side". Adding it to the default
score would change every Phase 1 number. You decided to keep it off and see it as a **comparison row** instead.
That way we can ask one clean question: *does the Bollinger confirmation turn the losing loose runs into something
better, or not?*

## What to watch for

- **Small samples lie.** 15 trades with an 80 % win rate looked great in Phase 1 and fell apart when the sample
  grew. Treat any Phase 2 row with fewer than a few hundred trades the same way.
- **One pass among many rows can be luck.** The more variants we try, the more likely one looks good by chance.
- **The real test is March 2027,** with about 60 days of ticks.

## Results

*Added 2026-12-21 (engine version 3). Strategy test: 750 sessions of NIFTY 50 1m bars (2023-12-04 to 2026-12-21),
3-minute chart, flat cost 3 points a trade. Command:*
`strategy-test --symbol "NIFTY 50" --ghost-map --set "bb score:bb_score=true" --set "bb phase:bb_phase=true"
--set "flow rules:…" --set "profile:use_s09=true,use_ir02=true,vp_comp=true"`.

**Short version: Phase 2 changed nothing that matters. No row has enough trades to judge, and the defaults are
exactly as before.**

| Row (price only, 750 sessions) | Trades | Win % | Avg net (points) | Verdict |
|---|---|---|---|---|
| Defaults (same as Phase 1) | 15 | 80 | +9.77 | EDGE NOT ESTABLISHED (too few trades) |
| Bollinger as a confirmation (`bb_score`) | 19 | 79 | +7.80 | EDGE NOT ESTABLISHED |
| Bollinger feeding the phase (`bb_phase`) | 15 | 80 | +9.77 | identical to defaults |
| Volume-profile rules (`use_s09`, `use_ir02`, `vp_comp`) | 15 | 80 | +9.77 | identical: no volume on these days |
| Flow rules (all tick rules on) | 15 | 80 | +9.77 | identical: no ticks on these days |

Every "futures flow" row (the 16 sessions with ticks, 2026-11-29 to 2026-12-21) has **0 trades**, defaults
included.

What this means:

- **Bollinger as a confirmation** lets 4 more trades through (19 instead of 15). Each trade earns a bit less on
  average. Four extra trades in three years tells us nothing. It stays off, as you decided.
- **Bollinger feeding the phase** made no difference to any trade. A squeeze or a flat band changes the phase
  label on some bars, but none of the 15 trades sat on such a bar.
- **The volume-profile rules** need futures volume. We only have that for the last 16 sessions, so on the other
  734 days they simply do not run. That is by design: no volume means no profile, never a guessed one.
- **The flow rules** change nothing on days without ticks, as intended: they need real buyer / seller volume.
  (A first run showed 15 trades cut to 1 because the "full mixed-signals" switch also checked the candle against
  the Bollinger middle line on every day. The final review caught it; that check now runs only on tick days.)
- **On the 16 tick sessions** the new setups do show up: about 130 Phase 2 trade ideas (I-10 113, S-09 8, IR-02 6,
  I-09 1; X-04 none). All were blocked, mostly because the confirmation score was too low, then mixed signals.
  That is a description of what the rules see, not a test: 16 days is far too few.

**Recommendation stays the same:** keep Phase 2 switched off, keep collecting ticks, and rerun this test in about
March 2027 when there are around 60 tick sessions. Until then nothing here is a reason to trade any of these rules.

## Phase 3 step 1 results (open interest, option volatility, moon calendar)

*Added 2026-12-21 (engine version 4). Same test: 750 sessions, 3-minute chart, 3 points cost. Rows: OI as a
confirmation (`oi_score`), the real / fake flag rules (`use_t10`, `use_t11`), the low-volatility breakout day
(`use_s07`, ranked after 10 sessions instead of 60 so it could say anything at all), the moon calendar (`cal_on`).*

**Short version: nothing changed. Every row gives the same 15 trades as the defaults (80 % wins, +9.77 points
average, too few to judge), and every row on the 16 tick sessions has 0 trades.**

Why:

- **OI and option volatility exist only for the 16 tick sessions** (2026-11-29 to 2026-12-21). On the other 734
  days these rules have nothing to read, so they stay silent, as designed.
- **On those 16 days** the new rules found 6 trade ideas (T-11 fake flag 5, T-10 real flag 1). All 6 were
  blocked because too few signals agreed (the confirmation score). The "no chase" block never came up.
- **The volatility breakout day** needs a history of opening volatility. Even with the bar lowered to 10
  sessions, it had only 6 days to rank, and no breakout day changed a trade.
- **The moon calendar** works on every day (it needs no market data), but it only decides between two equally
  good trade ideas pointing opposite ways. That never happened on a day a trade was taken, so it changed nothing.

**Recommendation unchanged:** keep these switches off. The OI and volatility rules become testable as ticks pile
up; rerun around March 2027 (about 60 tick sessions). The calendar is a tie-breaker by design; even then it can
only matter on rare days.

## Phase 3 step 2: heavyweight stocks and X-10

**What was built:** the platform can now record six big Nifty stocks (HDFC Bank, ICICI Bank, Reliance, Infosys,
Bharti Airtel, TCS) and Ghost Map has the course's X-10 rule, switched off. X-10 says: when a heavyweight reaches
its own weekly resistance while Nifty is at its daily resistance and buyers push to the day's high, Nifty tends to
fall. When that happens, short ideas get one extra confirmation point for the rest of the day. It never opens a
trade on its own and never blocks a long. H-01 (our own "do the big stocks agree" idea) was not built.

**Data:** about 280,000 minute bars per stock, 2023-12-03 to 2026-12-21 (the same span as the index), 1-3 small
gaps each (2026-12-22 download).

**Results (750 sessions, price only, 3-point cost):**

| Run | Trades | Win % | Avg net (pts) | Profit factor | Tuning / held-out net | Verdict |
|---|---|---|---|---|---|---|
| Defaults | 15 | 80 | +9.77 | 6.80 | +106 / +41 | edge not established |
| X-10 on | 19 | 74 | +7.51 | 4.22 | +118 / +24 | edge not established |

- **X-10 is not rare.** Some heavyweight sits at its weekly resistance on about 300-360 days each, and the full
  condition (plus Nifty at daily resistance and a blue candle at the day's high) arms on **276 of 750 days (37 %)**.
  The course presents it as a special situation; on our zones it is an everyday one.
- **It added 4 short trades and they lost about 5 points together** (147 net without X-10, 142 with). Win rate and
  average both fell, and the later "held-out" half got worse (+41 → +24).
- The futures-flow rows have no trades either way (16 tick sessions).
- Rerun after the missing-data fixes (partial stock bars, missed opens, buy-and-sell zone bars): identical numbers.

**Recommendation:** keep X-10 off. On our data it does not pick out falling days; it fires too often and the extra
shorts it lets through did slightly worse than the trades we already take. Too few trades to call it harmful,
but nothing here supports the course's 70-80 % claim. The stock data stays useful for later ideas.

# Market context box — a beginner's guide

The box in the top-left of the NIFTY chart reads the option market and answers one question:
**do the big option sellers point UP or DOWN, and is now a sensible time to buy an option that way?**

It is a filter, not a crystal ball. It tells you which way the "funded side" is leaning and
whether conditions suit an option *buyer*. It does not promise a move, and it is built on only a few
recorded days so far (26 Nov onwards). Use it with the chart, and paper-trade it before risking money.

---

## 1. The idea in three lines

The box checks three things. **All three** must be true for a BUY signal:

| # | Check | Plain meaning | Why it matters to a buyer |
|---|---|---|---|
| 1 | **Sellers lean one way** | Option *sellers* (big, well-funded players) are adding positions mostly on one side | They are betting on a direction; they usually have more information and money |
| 2 | **VIX is high** | The market's fear gauge is high compared with the past year | Big expected swings = room for your option to make money |
| 3 | **The option you'd buy is not overpriced** | Its price (IV) is close to or below what VIX says is normal | You don't overpay; an overpriced option can lose value even when you're right |

Then the signal must hold for **3 minutes in a row** (to avoid one-minute flickers), and no signal is
given before **09:30** (the opening minutes are noisy).

---

## 2. The one thing that confuses everyone: PUT means UP

Older builds showed the rule lines as `PUT 0.45` or `CALL −0.60`; they now read `OI+IV  ▲ UP 0.45 · borderline` (UP = PUT selling, DOWN = CALL selling). **This is the side being SOLD, not the side to buy.**

- Someone who **sells a put** gets paid as long as the market does **not fall**. They are betting **UP**.
- Someone who **sells a call** gets paid as long as the market does **not rise**. They are betting **DOWN**.

| Box shows | Who is selling | They are betting | So the lean is |
|---|---|---|---|
| `PUT 0.xx` | put sellers | market won't fall | **▲ UP** |
| `CALL −0.xx` | call sellers | market won't rise | **▼ DOWN** |
| `— 0.00` | balanced | nothing clear | no lean |

The box rule line shows the lean as `▲ UP` / `▼ DOWN` with the score, e.g. `OI+IV  ▲ UP 0.45 · borderline`. Plain pop-up alerts tell you when a rule's state changes (NIFTY 50 chart, Live or Replay playing only).

---

## 3. What the score number means

The score runs from **−1 to +1** and is measured on the 3 strikes either side of the current price
(ATM ± 3 strikes), from the first minute of the day until now.

- **+1.00** = all of today's new selling is in puts → strongly UP.
- **−1.00** = all of today's new selling is in calls → strongly DOWN.
- **0** = equal on both sides → no lean.

There are two ways of counting, shown as two lines:

| Line | What it counts | Cut-off | Character |
|---|---|---|---|
| **OI+IV** | New positions (OI up) **only where the option's price (IV) is not rising**. Rising OI with falling IV means sellers are in control | **0.50** | Stricter, fewer signals |
| **Raw OI** | Every change in open positions, no price check | **0.25** | Looser, more signals |

### Score levels

"Borderline" here means at least 80 % of the cut-off.

| OI+IV score | Raw OI score | Level | What it means |
|---|---|---|---|
| below ±0.40 | below ±0.20 | **No clear side** | Sellers are not leaning either way. The box gives no direction; use the chart only |
| ±0.40 to ±0.49 | ±0.20 to ±0.24 | **Borderline** | Leaning UP (PUT) or DOWN (CALL), not confirmed. Do not trade on this alone; watch whether it crosses the cut-off |
| ±0.50 and above | ±0.25 and above | **One-sided** | Sellers clearly lean that way. Check 1 passes |

A signal already showing **stays on** while the score is above a lower "keep" level
(**0.30** for OI+IV, **0.15** for Raw OI), so it does not blink on and off around the cut-off.

---

## 4. The master table — every state, in the order the box checks them

The box checks these **top to bottom** and stops at the first one that blocks. That's why only one
reason is shown in brackets. Older builds showed `NO BIAS (reason)`; the box now shows the side and score, then a short suffix:
`OI+IV  ▲ UP 0.45 · borderline`. Reason to suffix:

| Backend reason | Box suffix |
|---|---|
| before 09:30 | `before 09:30` |
| writing < 0.5 | `borderline` (near the cut-off) or `no clear side` |
| 15m writing opposes | `15m selling against` |
| VIX not high | `VIX low` |
| CE rich / PE rich | `CE overpriced` / `PE overpriced` |
| CE IV n/a / PE IV n/a | `CE IV n/a` / `PE IV n/a` |
| confirming n/3 | `confirming n/3` |

The `NO BIAS (...)` wording in the table below is the old form of these suffixes.

| # | Box shows | What it means | What to expect / how to act |
|---|---|---|---|
| 0 | `n/a: no option data` / `VIX history short` / `no VIX data` / `no spot data` / `IV n/a: set rate in Settings` / `no recorded option expiry` | The box lacks data for this minute | No reading at all. Not a market signal. Any n/a minute also cancels a running signal; a new one needs 3 fresh minutes |
| 1 | `NO BIAS (before 09:30)` | Too early; the open is noisy | Opening moves are often gap-fills and stop-hunts. Wait |
| 2 | `NO BIAS (writing < 0.5)` *(or < 0.25 for Raw OI)* | Sellers aren't leaning enough. Check the number: near the cut-off = borderline, near 0 = no side | No edge from sellers. Expect the market to follow the chart (levels, zones) rather than a strong trend. If borderline, note the side: that's the likely lean |
| 3 | `NO BIAS (15m writing opposes)` | The **day** leans one way, but in the **last 15 minutes** sellers piled into the other side | A pullback against the day's direction is happening. Often it's a dip in an up day (or a bounce in a down day) that later resumes, but it can also be the start of a turn. Don't chase the pullback against the day's lean; wait for the 15-minute selling to line up again |
| 4 | `NO BIAS (VIX not high)` | Sellers lean one way, but the fear gauge is low | The direction may be right but the move may be small and slow. Option buyers lose to time decay in slow markets |
| 5 | `NO BIAS (CE rich)` / `(PE rich)` | Direction and VIX are fine, but the option you'd buy is **overpriced** compared with VIX | Direction looks right, but the premium can swing hard and shrink even if you're right. Expect big dips in the option before any profit (see the 30 Nov example). If you trade it anyway: smaller size, wider stop |
| 6 | `NO BIAS (confirming 1/3)` / `2/3` | All checks pass; waiting for 3 minutes in a row | Signal is about to appear if this minute holds |
| 7 | `▲ BULLISH · buy CE  hh:mm` | All three checks pass for 3 minutes. Time = when it started | Sellers lean up, VIX gives room, calls fairly priced. The setup the box is built for. Still use the chart for entry and a stop |
| 8 | `▼ BEARISH · buy PE  hh:mm` | Same, downward | Same, for puts |
| 9 | Signal disappears | The signal failed its checks for **2 minutes in a row**, or one n/a minute | The setup is gone. If you're in a trade, manage it by your stop and target, not by waiting for the box |

### When the two lines disagree

| OI+IV | Raw OI | Reading |
|---|---|---|
| signal | signal, same way | Strongest: both counting methods agree |
| signal | no signal | Good: the strict rule is satisfied |
| no signal | signal | Weaker: only the loose rule agrees. Look at the OI+IV number: borderline same side = fine, opposite side = caution |
| signal one way | signal the other way | Conflict (rare). Stand aside |
| no signal | no signal | No setup. Read the reasons to see what's missing |

---

## 5. The other lines in the box

### VIX line — `VIX 16.2 P70 HIGH · CE 22.0 RICH · PE 16.7 FAIR`

| Part | Meaning |
|---|---|
| `VIX 16.2` | India VIX now: the market's expected yearly swing, in % |
| `P70` | Today's VIX is higher than 70 % of the last 252 sessions (about one year) |
| `HIGH` | Shown at P70 and above; goes away only below P65 (so it doesn't blink) |
| `CE 22.0` / `PE 16.7` | The price of the at-the-money call / put, expressed as IV (implied volatility, %) |
| `CHEAP` / `FAIR` / `RICH` | That IV compared with VIX. The normal band is VIX ± 10 % of VIX (at least ± 1 point). Here VIX 16.2 → fair range ≈ 14.6 to 17.8. CE 22.0 is above it → **RICH**; PE 16.7 is inside → **FAIR** |

Why "RICH" is a warning for buyers: an overpriced option already bakes in a big move. When the
excitement cools, its price drops even if the market doesn't move against you ("IV crush").

**How IV is worked out (since C22).** Each minute the box first finds the price the options
themselves imply for NIFTY: for the 3 strikes nearest spot, strike + (call − put), adjusted for
interest. IVs are then calculated against that price, not against the NIFTY 50 spot value. Before
this, call and put IV at the same strike could differ by 3–7 points, which made the OI+IV score
stick at ±1.00 for whole days (3 Dec 2026: +1.00 all day while the market fell). Now the two
agree to within about 0.1 point, and the CE/PE CHEAP/FAIR/RICH verdicts read the same level.
Overpriced options are usually overpriced **because** many people are buying them.

### Move line — `Gap +192 · Intraday +161 / ±255 · 63 % · room 94`

| Part | Meaning |
|---|---|
| `Gap +192` | Today's open minus yesterday's close |
| `Intraday +161` | Price now minus today's open |
| `±255` | **Expected daily move** from VIX: yesterday's close × VIX ÷ 100 ÷ √252 |
| `63 %` | How much of the expected move today has already used (from the open) |
| `room 94` | Points left before the expected move is used up |
| `LATE` | Shown when 90 % or more is used: the typical day's move is mostly done |

| Room | What to expect |
|---|---|
| Large (more than half left) | Plenty of room for a trend to continue |
| Small (under ~25 % left) | Late in the day's typical range. Targets should be modest |
| `LATE` / negative | The day has already moved more than usual. Further moves happen, but chasing is risky. Big days can run past the expected move; this is a typical range, not a limit |

### Walls line — `Walls: CE 26,000 (22.2M) · PE 25,800 (21.7M)`

| Part | Meaning |
|---|---|
| `CE 26,000 (22.2M)` | The call strike with the most open positions. Sellers there want the market **below** it → acts like a **ceiling (resistance)** |
| `PE 25,800 (21.7M)` | The put strike with the most open positions. Sellers there want the market **above** it → acts like a **floor (support)** |
| `≥` / `≤` before a strike | That's the outermost strike recorded; the real wall may be further out |

Walls are the biggest single strike per side. They change slowly and are not the same thing as
"max pain" (which uses every strike together).

### Small notes under the box

| Note | Meaning |
|---|---|
| `writing since first tick` | Yesterday's closing values weren't available for some strikes, so today's selling is measured from today's first minute instead |
| `expiry day: next weekly` | On expiry day the box reads the next week's options (expiring ones behave erratically) |
| `IV from spot (no CE/PE pair)` | No strike had a fresh call and put price at the same moment, so IVs this minute are worked out from spot instead of the option-implied price (less exact) |
| `filter and raw OI disagree` | OI+IV and Raw OI point opposite ways, both at 0.5 or more. Either options are being **bought** on one side (raw OI counts them as selling; the IV filter does not), or the data is off. Treat both lines with caution |

---

## 6. Worked examples from recorded days

| Day | What the box said | What happened |
|---|---|---|
| **Thu 26 Nov** | `▲ BULLISH · buy CE` from **11:14** (both lines) | All three checks passed |
| **Fri 27 Nov** | `▼ BEARISH · buy PE` from **09:40** (OI+IV) / 11:06 (Raw OI) | All three checks passed |
| **Mon 30 Nov** | Never a signal. Raw OI `PUT 1.00` (sellers lean UP) all day; OI+IV borderline UP (0.45–0.48); **CE RICH every minute**; at times `15m writing opposes` | Gap up +192. If you had ignored the RICH warning and bought the 25850 CE at 09:32 for 123: it fell to **77** by 10:07 (−37 %), then rose to **192** by 13:27. Direction was right; the premium swung hard first, exactly what RICH warns about |

**30 Nov, ~14:45, the dip and bounce:** price dipped toward the Demand zone (~25,910). Raw OI showed
`15m writing opposes`, meaning short-term call selling: the dip. But the day's score stayed `PUT 1.00`
(UP) and OI+IV `PUT 0.45` (leaning UP). The dip was a pullback inside an up-leaning day, and price
bounced from the zone with a big green candle. Selling into that dip meant trading against the day's
sellers.

---

## 7. Quick checklist before a trade

1. Is there a `▲ BULLISH` / `▼ BEARISH` signal? If not, read the reason: it tells you what's missing.
2. Translate the score: **PUT = UP, CALL = DOWN**.
3. Is the option you'd buy `RICH`? Expect big swings; size down.
4. How much `room` is left? Little room = small target.
5. Where are the walls? Don't buy calls right under the CE wall, or puts right above the PE wall,
   expecting a big run through it.
6. Use the chart (zones, levels) for entry and stop. The box gives direction, not entry.

---

## 8. State, conflicts and what to watch (top line of the box)

The first line of the box now reads **price first**, then the sellers.

```
▼ BEARISH · since 10:52
Price ▼ DOWN: below VWAP 25,690 · below range 25,723 · below prev close 25,670
Sellers: OI+IV – +0.07 · Raw OI – +0.07 · from 09:15 −0.05 · futures short buildup
Watch: CONFLICT if Raw OI score rises to +0.25 or higher (now +0.07) · …
```

**Price checks.** Each one says above (+1), below (−1) or at (0):

| Check | Above / below means |
|---|---|
| prev close | more than 5 pts away from yesterday's official close |
| range | outside the 09:15–09:29 high/low (counts from 09:30) |
| VWAP | more than 3 pts away from the futures-volume VWAP line (n/a without futures volume) |

Ups minus downs ≥ 2 → price **UP**, ≤ −2 → **DOWN**, otherwise **MIXED**.

**States**

| State | When | What it tells you |
|---|---|---|
| `▲ BULLISH` / `▼ BEARISH` | price UP/DOWN and no seller score leans the other way | chart and sellers don't disagree |
| `⚠ CONFLICT · stand aside` | price one way, a seller score (≥ its lean level) the other | they disagree: don't buy either side |
| `– NO CLEAR DIRECTION · stand aside` | price MIXED, or before 09:30 | nothing to follow |

A seller score never makes a state on its own: price decides the direction.

**Holding and alerts.** A new state is shown only after it has lasted **10 minutes** (pref
`context` → `state_hold`, 1–30). Until then the line shows `→ BEARISH (new, 3 min)`. Pop-ups fire only on a confirmed
change (5-min cool-down). The bell also logs a change that lasted 3 minutes, marked "(forming)".
Per-rule pop-ups (the old ones) are off by default: switch on "per-rule pop-ups" in the sidebar.

**Watch lines** say what would change the state. They use the same rules as above, written out in words. They are
conditions, not forecasts.

**How good is it? Plainly: it describes, it does not predict.**
- On 100 past sessions, the price label (UP/DOWN) matched the next 30–60 minutes 53–58 % of the
  time. That is barely better than a coin.
- With the 10-minute hold: median 3 confirmed changes a day (5 with a 5-minute hold). Accuracy after a
  pop-up was ~51–54 % at any hold length.
- 1–4 Dec 2026: 4 / 4 / 6 / 3 pop-ups a day. On 3 Dec (falling from the open) the box shows
  CONFLICT at 10:00, then BEARISH for most of the day; before this change it said "lean UP".

Use it to stay out of the way of the obvious move and to notice disagreement. Don't use it as an entry
signal.

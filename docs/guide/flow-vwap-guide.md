# Futures VWAP and flow candles: a reading guide for NIFTY scalpers

> **Read this first.**
> - **None of the setups below has been backtested on this platform.** They are well-known ideas, written down
>   so you can read the chart. They are not tested rules.
> - The candle-colour and bubble thresholds are **PROVISIONAL**. We only have a few sessions of futures tick data.
>   They can only be tested once about 60 sessions exist (around **March 2027**).
> - Earlier tests on this platform found **no edge after the 3-point cost** for any of them: the ladder zones
>   (the old "GTI"), NVS, Balu and the classic setups (ORB, previous-day break/reject, VWAP pullback).
> - Use these tools as a **reading aid**. Test any rule before you put money on it.

## 1. What is on the chart

### VWAP and friends (`pine.fut_vwap`)
| Line | What it is |
|---|---|
| **VWAP** (orange step line) | Today's volume-weighted average price. Each minute's typical price (high+low+close)/3 counts as much as the NIFTY futures volume traded in that minute. It starts fresh at every 09:15 open; the line breaks there and is not joined to yesterday. |
| **TWAP** (grey step line) | The fallback on a day with **no futures volume** recorded: a plain average of the minute prices. If you see grey instead of orange, the VWAP for that day is not volume-weighted. |
| **MVWAP** (blue line) | A moving average of the VWAP. **session** (default): only today's VWAP values are averaged. The window grows bar by bar until it holds 50 bars, then keeps the last 50; the line breaks at the open. **continuous**: a plain 50-bar average across days. That version slides in a straight line for 50 bars after each open, because yesterday's VWAP is still in the average. |

Settings (gear icon on the indicator):

| Setting | Default | Meaning |
|---|---|---|
| `mvwap_len` | 50 | Bars in the MVWAP. |
| `mvwap_reset` | session | `session` or `continuous` (see above). |
| `fut_roll` | volume | Which NIFTY future weights the day (see section 2). |
| Show VWAP (or TWAP fallback) | on | Hides or shows the VWAP line and the TWAP line together. |
| Show MVWAP | on | Hides or shows MVWAP on its own. |
| Show VWAP table | off | A small table: which anchor is in use, the values, and minutes without futures volume. |

### Candle colours and bubbles (`pine.flow_candles`)
Each candle is coloured by **who was aggressive** in NIFTY futures during that bar: buyers lifting the ask or
sellers hitting the bid. "Delta" = buy volume − sell volume. "z" = how unusual a value is compared with the last
50 bars: z = 2 means about 2 standard deviations above normal.

| Colour | Name | Rule (k = 2.0) |
|---|---|---|
| Blue | Strong buying | delta z ≥ +2 on an up candle |
| Magenta | Strong selling | delta z ≤ −2 on a down candle |
| Yellow | Operator / absorption | unusual volume (\|z\| ≥ 2) while delta goes **against** the candle, or volume z ≥ 2 with a small body (≤ 30 % of the range) |
| Parrot green | Exhaustion (optional) | the yellow rule on an **up** candle, when `exhaustion_green` is on |
| Normal red/green | – | nothing unusual, or **no futures data** for that bar |

**Bubbles** are circles for unusually high volume (volume z ≥ 3). They get bigger at z ≥ 6, 9 and 12. A teal
bubble sits at the candle's **low** when buyers dominated; a red one sits at its **high** when sellers dominated.

Settings:

| Setting | Default | Meaning |
|---|---|---|
| `k` | 2.0 | Colour threshold (z). |
| `z_len` / `z_min` | 50 / 20 | Bars in the z window / bars needed before any colour. |
| `yellow_src` | volume | Yellow uses the z of volume (default) or of delta. |
| `body_frac` | 0.3 | "Small body" for yellow. |
| `exhaustion_green` | off | Yellow on up candles becomes parrot green. |
| `tod_baseline` | off | Compare each bar with the **same time of day** over the last 20 sessions (`tod_sessions`, needs `tod_min` = 5). This stops every 09:15 bar from looking unusual. |
| `bubble_z` | 3, 6, 9, 12 | Bubble size bands. |
| `fut_roll` | volume | Same as for VWAP. |
| Colour settings | blue `#2962ff`, magenta `#e040fb`, yellow `#ffd600`, parrot green `#76ff03`, bubble buy `#26a69a`, bubble sell `#ef5350` | Change them to suit your chart theme. |
| Show switches | colours on, bubbles on, delta histogram off, table off | |

### Other things on the chart
- **Ladder** (`pine.ladder_zones`): daily supply/demand zones built from the open and ATR, the Daily POC (previous
  session's pivot), the Weekly POC (gold: this week's open) and last week's pivot (grey). It is a display only; it
  tested as no edge.
- **Zone reader** (`pine.zone_reader`): colours candles by who was active whichever way they closed, reads a doji,
  hammer or shooting star at a ladder zone, writes the vendor's rule on each coloured candle and marks M / W
  patterns. Untested. With it on, switch "Colour candles" off on the flow candles
  (`docs/engines/zone-reader.md`).
- **» button**: when you scroll back in time, a round » appears at the bottom-right of the price area. Click it to
  jump to the latest bar.

## 2. Where the data comes from
- The NIFTY index itself has no volume on Kite, so every weight comes from the **NIFTY monthly future**. The
  collector records the current month and the next month: every tick, with price, cumulative volume and best
  bid/ask.
- **Buy or sell?** Each tick's volume is the rise in cumulative volume since the previous tick.
  - At or above the previous ask = buy. At or below the previous bid = sell.
  - Inside the spread: up from the last price = buy, down = sell.
- Kite sends **snapshots about once a second**, not every single trade. Several trades between two snapshots are
  signed together, so **delta is an approximation**.
- **Roll** (`fut_roll = volume`): use the current month until the next month traded more on the **previous**
  session, then switch. NVS always uses the nearest month. Until next-month data has been recorded, both give the
  same answer.
- Bars recorded before the collector stored ticks have **no colours**. History loaded from Kite has candles only.

## 3. What to look for
- **Price vs VWAP**: above VWAP, buyers paid more than the day's average, which is a long bias. Below, a short bias.
  Price glued to VWAP = no trend.
- **VWAP slope**: a VWAP that keeps rising (or falling) bar after bar marks a trend day. A flat VWAP marks a
  range day.
- **VWAP vs MVWAP**: VWAP above a rising MVWAP = the day's trend is strengthening. Crossing back below = it is
  fading.
- **Colour clusters at a level**: several blue candles at a demand zone or at VWAP = buyers are defending it.
  Magenta at supply = sellers are defending it.
- **Yellow at a high or low**: big volume but price did not follow, so someone may be absorbing the move.
- **Bubbles at extremes**: a large bubble at the day's high or low often marks a climax. Watch the next bars.
- **Expiry week**: in the **last 3 sessions before the monthly expiry**, volume is moving to next month and
  rollover trades show up as "buying" or "selling". Trust colours and bubbles less on those days.

## 4. Well-known scalping setups (not tested here)
Costs: allow **3 points** a round trip. Any setup whose typical target is under about 10 points struggles to
cover that.

**A. VWAP pullback in a trend**
- *Idea*: on a trend day, price pulls back to VWAP and resumes the trend.
- *Entry*: VWAP sloping up and price above it most of the morning. Price touches VWAP, then a candle closes back
  up, ideally blue. Buy at the next bar's open. (Mirror it for shorts.)
- *Stop*: below the pullback low, or a few points below VWAP.
- *Target*: the day's high or 1.5–2× the risk.
- *Avoid*: when VWAP is flat, price has crossed it 3+ times today, or in the first 15 minutes.

**B. VWAP reclaim / reject**
- *Idea*: a failed break of VWAP traps traders on the wrong side.
- *Entry*: price closes below VWAP, then closes back above within 1–3 bars (reclaim): buy. For a reject, mirror it:
  a close above, then a close back below.
- *Stop*: beyond the failed-break extreme.
- *Target*: the morning high/low, or the opposite side of the range.
- *Avoid*: on strong trend days in the other direction (VWAP slope against you).

**C. VWAP–MVWAP trend filter**
- *Idea*: trade only in the direction both lines agree on.
- *Rule*: longs only when price > VWAP > MVWAP and MVWAP is rising; shorts the mirror; otherwise no trade.
- *Use*: as a filter on A, B, D or E, not as an entry by itself.
- *Avoid*: before about 10:15, when the session MVWAP is still short.

**D. Absorption (yellow) reversal at a level**
- *Idea*: heavy volume into a zone or the day's high/low, but price does not move: a large player is absorbing.
- *Entry*: a yellow candle at a known level (zone, prior-day high/low, VWAP band). Enter when the next candle closes
  away from the level.
- *Stop*: beyond the yellow candle's extreme.
- *Target*: VWAP, or 1.5× the risk.
- *Avoid*: when the trend is strong and VWAP slopes steeply against the trade, in the first 15 minutes, or in
  expiry week.

**E. Climax / exhaustion fade**
- *Idea*: after a burst of one-sided aggression plus a big bubble, the move often pauses or snaps back.
- *Entry*: 2–3 blue candles near the day's high plus a big teal bubble, then a candle that fails to make a new high and
  closes down: short. (Mirror: magenta near the low plus a red bubble.)
- *Stop*: beyond the climax extreme.
- *Target*: VWAP.
- *Avoid*: on breakout days from a long range, and in news spikes.

**F. Delta divergence**
- *Idea*: price makes a new high but buying aggression (delta) is weaker than at the previous high, so the push is
  running out.
- *Entry*: the new high's candle is not blue (or is yellow) while the earlier high was blue; short when the next
  candle closes below the high bar's low. (Turn on the delta histogram to compare.)
- *Stop*: above the new high.
- *Target*: VWAP or the last swing low.
- *Avoid*: in strong trends; divergences can repeat several times before price turns.

---
*Remember: these are descriptions, not tested rules. Before trading any of them, ask for a strategy test on the
platform (same 3-point cost, dev and held-out split, random-entry comparison).*

# Market context box — a beginner's guide

The box in the top-left of the NIFTY chart answers two questions:

1. **Which way is price going right now?** (top line)
2. **What are option writers doing near the current price?** (the Writers lines)

It describes the present. It is not a buy or sell signal, and nothing in it has a tested edge. Use it with
the chart, and paper-trade before risking money.

The box changed on 13 Dec 2026. Section 7 says what was removed and why.

---

## 1. The box, line by line

A real minute (4 Dec 2026, 10:45):

```
Market context 10:45
▲ BULLISH · since 10:12
Price ▲ UP: above VWAP 25,628 · above range 25,700 · above prev close 25,649
Watch: NO CLEAR DIRECTION if price drops below prev close 25,648
Writers 30m ▲ UP: puts +11.3M −1.6M · calls +5.5M −7.8M · 26% of OI · with price +79
Writers today –: puts +36.7M −15.0M · calls +22.9M −15.3M · 30% of OI · futures long buildup
Built today: CE 25,800 (+2.3M) · PE 25,500 (+6.1M)
Walls: CE 26,000 (16.4M) · PE ≤25,500 (12.8M)
VIX 15.4 P64 · ATM IV 14.5 FAIR
Gap +29 · Intraday +97 / ±253 · 38 % · room 156
▸ Strikes
```

| Lines | Question they answer | Section |
|---|---|---|
| State, Price, Watch | Which way is price going, and what would change that? | 2 |
| Writers 30m, Writers today | What did option open interest do near spot? | 3 |
| Built today, Walls, Strikes | At which strikes? | 4 |
| VIX, Gap | Are options expensive, and how far has the day moved? | 5 |

---

## 2. The top line: price only

Three price checks. Each one says above (+1), below (−1) or at (0):

| Check | Above / below means |
|---|---|
| prev close | more than 5 pts away from yesterday's official close |
| range | outside the 09:15–09:29 high/low (counts from 09:30) |
| VWAP | more than 3 pts away from the futures-volume VWAP line (n/a without futures volume) |

Ups minus downs ≥ 2 → price **UP**, ≤ −2 → **DOWN**, otherwise **MIXED**.

| State | When |
|---|---|
| ▲ BULLISH | price UP |
| ▼ BEARISH | price DOWN |
| – NO CLEAR DIRECTION · stand aside | price MIXED, or before 09:30 |

Option data never changes this line. If writers disagree with price, the Writers line says so.

**Holding.** A new state is shown only after it has lasted **10 minutes** (pref `context` → `state_hold`,
1–30). Until then the line shows `→ BEARISH (new, 3 min)`.

**Watch line.** It names the one price level that would change the state. It is a condition, not a
forecast.

---

## 3. The Writers lines

### Open interest, and why "puts" means UP

Open interest (OI) is the number of option contracts that are open. It goes up when a new contract is
created and down when one is closed.

- Someone who **sells (writes) a put** is paid as long as the market does **not fall**. Put OI going up
  reads as **UP**.
- Someone who **sells (writes) a call** is paid as long as the market does **not rise**. Call OI going up
  reads as **DOWN**.
- OI going down is the opposite: call OI removed reads UP, put OI removed reads DOWN.

Every new contract has a writer and a buyer. OI cannot say which of them started the trade, so "writers"
is a way of reading the number, not a fact about who traded.

### Reading the line

```
Writers 30m ▲ UP: puts +11.3M −1.6M · calls +5.5M −7.8M · 26% of OI · with price +79
```

| Part | Meaning |
|---|---|
| `30m` | The last 30 minutes. Early in the day it shows the minutes so far (`Writers 12m`) |
| `▲ UP` / `▼ DOWN` / `–` | The lean. – means not one-sided, or too small to count |
| `puts +11.3M −1.6M` | Put OI added and put OI removed in the window |
| `calls +5.5M −7.8M` | Call OI added and call OI removed in the window |
| `26% of OI` | The net change as a share of all open interest near spot. It says how big the flow is |
| `with price +79` | NIFTY moved +79 points in the same 30 minutes and the lean points the same way |

Only strikes within 200 points of spot count. A strike at spot counts fully; one 100 points away counts
half. That is why the amounts are smaller than the raw figures in the Strikes table.

**A lean needs two things:** the flow is one-sided (score 0.5 or more) and it is at least 3 % of the open
interest near spot. Both thresholds are provisional.

**Price part of the line**

| Shown | Meaning |
|---|---|
| `with price +79` | Price moved 20 points or more and the lean points the same way |
| `against price −31, 12 min` | Price moved 20 points or more and the lean points the other way, for 12 minutes in a row. The line turns amber |
| `price +8` | Price moved less than 20 points, or there is no lean |
| nothing | Before 09:45: there is no 30-minute price move yet |

Writers today is the same count since the first minute of the day, plus the futures buildup label
(long buildup, short buildup, short covering, long unwinding, flat).

Hover over either line for a reminder of these rules.

### Where and when writers are exiting

The number after − is OI removed. Calls removed (`calls +1.2M −3.2M`) means call positions were closed.
The Strikes table shows at which strikes.

---

## 4. Strike levels

### Built today — `Built today: CE 25,800 (+2.3M) · PE 25,500 (+6.1M)`

Per side, the out-of-the-money strike with the most OI **added since the open**. The call strike is
where a ceiling is being built today; the put strike is where a floor is being built today.

### Walls — `Walls: CE 26,000 (16.4M) · PE ≤25,500 (12.8M)`

Per side, the strike with the most **total** OI. Walls change slowly; Built today shows what is new.
≥ / ≤ means that is the outermost strike recorded, so the real wall may be further out.

### Strikes (click to open)

```
CE 30m   CE today   Strike   PE today   PE 30m
−2.8M    −260K      25,600   +5.8M      +2.2M
+210K    +2.3M      25,800   +1.9M      +1.5M
```

OI change at each strike near spot, for the window and for the day. Green reads UP (puts added, calls
removed), red reads DOWN (calls added, puts removed). The row nearest spot is highlighted.

---

## 5. The other lines

### VIX line — `VIX 16.2 P71 HIGH · ATM IV 15.2 FAIR`

| Part | Meaning |
|---|---|
| `VIX 16.2` | India VIX now: the market's expected yearly swing, in % |
| `P71` | Today's VIX is higher than 71 % of the last 252 sessions (about one year) |
| `HIGH` | Shown at P70 and above; goes away only below P65 (so it doesn't blink) |
| `ATM IV 15.2` | The price of the at-the-money options, expressed as IV (implied volatility, %) |
| `CHEAP` / `FAIR` / `RICH` | That IV compared with VIX. The normal band is VIX ± 10 % of VIX (at least ± 1 point) |

The call and the put at one strike are priced off the same option-implied NIFTY level, so they have the
same IV. The box shows one figure. It lists CE and PE apart only if their verdicts differ.

Why RICH is a warning for buyers: an overpriced option already bakes in a big move. When the
excitement cools, its price drops even if the market doesn't move against you ("IV crush").

### Move line — `Gap +192 · Intraday +161 / ±255 · 63 % · room 94`

| Part | Meaning |
|---|---|
| `Gap +192` | Today's open minus yesterday's close |
| `Intraday +161` | Price now minus today's open |
| `±255` | **Expected daily move** from VIX: yesterday's close × VIX ÷ 100 ÷ √252 |
| `63 %` | How much of the expected move today has already used (from the open) |
| `room 94` | Points left before the expected move is used up |
| `LATE` | Shown when 90 % or more is used |

The expected move is a typical range, not a limit. Big days run past it.

### Small notes under the box

| Note | Meaning |
|---|---|
| `expiry day: next weekly` | On expiry day the box reads the next week's options (expiring ones behave erratically) |
| `IV from spot (no CE/PE pair)` | No strike had a fresh call and put price at the same moment, so IV this minute is worked out from spot (less exact) |
| `writer flows stop at the last recorded strike` | Spot is within 200 points of the outermost recorded strike, so flows beyond it are not seen |

---

## 6. Pop-ups and the bell

Pop-ups show on the NIFTY 50 chart, in Live or while Replay is playing.

| Pop-up | When | How often on 1–4 Dec |
|---|---|---|
| State change | A new state has held 10 minutes (5-minute cool-down) | 4 / 1 / 1 / 1 a day |
| Writers' lean | The 30-minute lean changed, at most one every 30 minutes, not before 09:45 | 5 / 10 / 10 / 10 a day |

The bell also logs a state that has lasted 3 minutes, marked "(forming)".

Sidebar switches: **Market context** hides the box and all its pop-ups. **Market context: writer pop-ups**
turns only the writers' pop-ups off.

---

## 7. How good is it, and what was removed

**It describes, it does not predict.**

- On 100 past sessions, the price label (UP/DOWN) matched the next 30–60 minutes 53–58 % of the time.
  That is barely better than a coin.
- On 1–4 Dec 2026, writer flows followed price; they did not lead it. When the 30-minute flow leaned
  against the price trend, the trend still continued over the next 30 minutes 65 % of the time (47 % when
  the flow agreed with price).
- The flow was against the 30-minute price move for 10 minutes or more twice in those four days (2 Dec
  13:39 and 4 Dec 13:12). Price kept going both times.
Four days are too few to rely on either way. Do not read "against price" as a reversal signal.

**Removed on 13 Dec 2026** (the numbers are still served by `/api/v1/context?writing=iv|oi`):

| Removed | Why (measured on 1–4 Dec) |
|---|---|
| OI+IV score line | It counted OI only where IV had not risen by 0.05 points. An IV change read from 1-minute bars has noise of 0.11, and the call and put at a strike share one IV, so the filter could not tell the sides apart. It agreed with the next 30 minutes 39 % of the time |
| Raw OI score line | It jumped 0.13 in the minute price crossed a strike (0.006 otherwise) and counted the overnight step in OI as today's. It agreed with the move so far 86 % of the time and with the next 30 minutes 50 % |
| BUY CE / BUY PE line | It was built on the two scores above |
| CONFLICT · stand aside state | A score against price held the box in CONFLICT for 490 minutes in four days and delayed the first BULLISH/BEARISH by 71, 172, 35 and 0 minutes |
| Per-rule pop-ups | They followed the two scores |
| Separate CE and PE IV verdicts | They were identical on every recorded minute |

---

## 8. Quick checklist

1. Top line: is price BULLISH, BEARISH or neither? Neither means stand aside.
2. Writers 30m: with price, against price, or no lean? Check % of OI: a small flow means little.
3. Built today and Walls: don't expect a quick run through a strike where OI is being added.
4. ATM IV: RICH means expect big swings in the premium; size down.
5. room: little room means a modest target.
6. Use the chart (zones, levels) for entry and stop. The box gives context, not entries.

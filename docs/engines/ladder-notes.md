# GTI (Ghost Trade Indicator) – reverse-engineering notes

Source material: 11 screenshots shared from Telegram (Nifty 1m/3m, Gold 30m, Tata Power 30m), the public
site ghosttradeindicator.com, and the "GTI by Manish" Telegram channel. Two screenshots are of the maker's own
desktop TradingView layout (the indicator legend is visible there).

Every item is tagged **SEEN** (visible in a screenshot or stated by the maker) or **INFERRED** (my best
reconstruction). Nothing here comes from the source code, which is closed.

---

## 0. What the "GTI" stack actually is (SEEN, from the legend in screenshot 1000179535)

On the maker's chart there are several separate TradingView scripts:

| Script name in legend | Instances | What it draws |
|---|---|---|
| `SVP HD` (TradingView built-in Session Volume Profile HD) | 1, hidden | volume profile |
| `Ghost Trade Pro` | 1 | coloured candles, GHST_* signals, daily/weekly POC lines |
| `Ghost Trade Zones For Options` | 1, hidden | daily zone ladder (probably) |
| `Whale Tracker` | 1, hidden | unknown (big-volume prints?) |
| `VIX` | 1, hidden | India VIX |
| `Shark Hunting` (tab title "Shark Hunting 007") | 3 (Nifty, Sensex, BankNifty) | option-chain tables |
| `GEX _ [Gamma Finder]` | 2 | gamma-exposure / gamma-flip levels |
| `Money Flow` | 4 | cross-index money-flow lines |
| `INdexMoneyFlowV3.0` | 6 | cross-index money-flow lines (per index × buy/sell) |

The layout is saved as **"GTI MFv2.0"**. So "the GTI indicator" is really a bundle of about 8 scripts.

Data window for `Ghost Trade Pro` on one bar: `0 0 0 0 0 0 0 0 ∅…∅ 22,434 22,419 22,421 ∅ 23,072`
- 8 numbers coloured red/red/green/green/red/red/green/green → **8 hidden 0/1 plots = 4 bear/bull signal pairs
  used for alerts** (INFERRED: the GHST_* signals).
- `22,434 22,419 22,421` = the bar's high/low/close rounded → **the candles are redrawn with `plotcandle()`** so they
  can be recoloured (SEEN, values match the bar's OHLC 22433.7/22419.2/22420.45).
- `23,072` in orange → the **previous week's POC** (orange line, see §2).

---

## 1. GTI candles – blue / black / yellow

**SEEN.** The maker's site says: blue = high demand activity, black = supply pressure, yellow = unusual activity
before volatility. In the screenshots, blue bars are thin and appear near swing lows and before pushes up. Black
bars are long bearish bars on breakdowns (Gold 30m capitulation bar, Nifty 1 Oct 12:00 drop). Yellow is rare and
small (1 Oct, at the top of the demand zone).

**INFERRED: PVSRA / VSA-style relative-volume candles.**
```
volSrc   = futures volume (NIFTY1!), because the NSE:NIFTY index has no volume on TradingView
relVol   = volSrc / sma(volSrc, 10)
spread   = high - low
body     = abs(close - open)
blue     = relVol >= 2.0 and close > open                  // bullish climax / demand
black    = relVol >= 2.0 and close < open                  // bearish climax / supply
yellow   = relVol >= 1.5 and body <= 0.3 * spread          // effort without result = absorption
else     = normal neutral colour (they use faded green/red)
```
Thresholds of 2.0 / 1.5 are the PVSRA defaults. Tune them until the blue and black bars line up with the screenshots.

---

## 2. Daily POC (teal) and weekly POC (orange)

**SEEN.** The site documents a daily POC (blue) and a weekly POC (orange). In screenshot 1000179533 the orange line steps at
the Monday open (5 Oct): 23,060 → 22,535. That is the weekly roll. The teal line steps at each day open, and on 1 Oct it sat at about 22,675.

**INFERRED.** Previous session's and previous week's volume-profile POC:
- bin the session's futures volume by price (bin = 5 pts for Nifty), POC = bin with the most volume
- draw it flat across the next session or week

---

## 3. Zone ladder – "Supply Target / Supply / Demand / Demand Target" (SOLVED, update 2)

**SEEN.** There are 4 boxes. They are drawn on the **first bar of a new higher-timeframe bar** and stay fixed until the next one.
The tag "D" marks the daily version, and a "4H" version also exists: on 15 Oct the 4H ladder re-drew at 13:15, which is
NSE's second 4H bar. On Gold the boxes jump at the CME day roll. The same ladder is also drawn on option charts (seen on a Sensex 73900 CE chart).

**Fitted rule** (checked against 6 days; 4 of them use real Nifty 1m opens from the platform's own `nifty_1m.csv`):
```
anchor A = OPEN of the new D (or 4H) bar
unit   u = p% × A            (p ≈ 0.36 % in late Oct–Nov 2026; ≈ 0.27 % on 30 Sep / 1 Oct)
Supply Zone         = A + 0.618u … A + 1.0u
Demand Zone         = A − 1.0u   … A − 0.618u
Supply Target Zone  = A + 2.0u   … A + 2.618u
Demand Target Zone  = A − 2.618u … A − 2.0u
```

| Day | Day open (data) | Ladder centre (measured) | u (pts) | u / open | inner edge / u | target edges / u |
|---|---|---|---|---|---|---|
| 30 Sep | 22665.0 (report) | 22665 | 61 | 0.27 % | 0.64 | 2.02 – 2.59 |
| 1 Oct  | n/a | 22541 | 62 | 0.27 % | 0.65 | 2.03 – 2.60 |
| 23 Oct | 22742.2 | 22742.6 | 78 | 0.34 % | 0.64 | 2.03 – 2.61 |
| 28 Oct | 22678.0 | 22677.3 | 81 | 0.36 % | 0.64 | 2.03 – |
| 3 Nov  | 23582.3 | 23578 | 84.5 | 0.36 % | 0.64 | 2.0 – 2.6 |
| 6 Nov  | 24518.2 | 24537.6 | 88 | 0.36 % | 0.64 | 2.01 – 2.58 |
| 15 Oct 13:15 (4H) | ~23011 | 23011 | 74 | 0.32 % | 0.6 | 1.95 – 2.45 |

- **The centre equals the day's open** to within 1–4 pts on every day except 6 Nov. That day it is 19 pts off and matches the previous
  close instead. It could be a different open definition (TradingView's official open vs Kite's first tick), so this is worth checking.
- **The edges sit at Fibonacci multiples (0.618, 1.0, 2.0, 2.618) of one unit** on every day, so this part is settled.
- **What u is made of is not settled.** It is nearly a flat 0.36 % of price from late Oct to Nov, even though daily ranges moved
  from 190 to 640 pts in that period. So it is **not** yesterday's range or a short ATR. It was 0.27 % at the end of September. That points to either a
  setting the maker changed, or a slow volatility input (a long ATR, or monthly expiry IV).
  Classic, Fibonacci and Camarilla pivots were checked and ruled out.
- Because the anchor is the open, **the zones cannot exist before 09:15**, and they are symmetric around the gap.
  "POC between two zones = no-trade" just means POC is near the open.

## 4. Signal tags (Ghost Trade Pro)

The names fit Volume Spread Analysis (VSA) vocabulary very closely, so the rules below are the standard VSA ones
(INFERRED). The placements are SEEN.

| Tag | Marker | Where it appears in the screenshots | Likely meaning and rule |
|---|---|---|---|
| `GHST_LVT` | green dot below bar | at shallow pullback lows inside moves, many per day, in uptrends and downtrends | **Low-Volume Test**: down bar or lower-low probe with relVol < 0.7, narrow spread, close in upper half → "no supply" |
| `GHST_SE` | green ▲ (sometimes ▲▲) below bar | right after a long black climax bar (7 Oct open, 1 Oct 12:00, 30 Sep 14:30) | **Selling Exhaustion / stopping volume**: within 1–3 bars of a bearish climax bar, a bar with high volume, long lower wick, close off the low |
| `GHST_BE` | red ▼ above bar | at a fresh intraday high (5 Oct 22,600; 9 Oct open) | **Buying Exhaustion**: mirror of SE – bullish climax, then a high-volume bar with long upper wick |
| `GHST_TRP1` | dark-red ▼ above bar | at a retest of the earlier BE high (5 Oct afternoon, 30 Sep 12:45) | **Trap #1 / upthrust**: price pokes above a recent swing high (or BE level) and closes back below it on raised volume |
| `GHST_ST` | green ▲ below bar | after a dip inside an uptrend (30 Sep 12:20) | **Strength / spring**: low below a recent swing low, close back above it (the mirror of TRP1) |
| 🌍 globe | emoji on the **first bar of the day** | 9 Oct (gap-up open, +110 pts) – two globes on the opening bar | opening-gap classifier – probably **gap up / with global cues** |
| 🏀 basketball | emoji on the **first bar of the day** | 7 Oct (gap-down open −86, then a further drop) | opening-gap classifier – probably **gap down / "bounce expected"**. The channel: "Basketball + gamma down = fake selling then W pattern, market up" |

The 8 data-window flags in §0 most likely = {LVT, SE, BE, TRP1, ST, …} × bull/bear.

Channel usage rules (SEEN): "Black candle + bubble was entry"; "POC between 2 zones = no-trade zone".

---

## 5. Cross-index money-flow lines – `[BANKNIFTY] - [46]`, `[SENSEX] - [19]`, `[NIFTY] - [37]`

**SEEN.** Short horizontal lines drawn on the Nifty chart. Each is labelled with an index name and a number from 1 to 50, coloured
blue (bullish) or red (bearish), and either solid/thick or dashed/thin. They come from the 6 × `INdexMoneyFlowV3.0` and
4 × `Money Flow` instances, which most likely means one per index (NIFTY, BANKNIFTY, SENSEX, maybe FINNIFTY) × buy/sell side.

**INFERRED.**
- For each index's **futures**, detect a money-flow event: relVol ≥ X **and** a directional bar (or a cumulative
  delta proxy such as `volume × sign(close-open)` crossing a threshold).
- Draw a line on the **Nifty chart at Nifty's price at that moment**: blue for buying flow, red for selling flow. Leave it projected forward
  until price trades through it (solid = untouched, dashed = touched; this part is a guess).
- The bracketed number is a strength or size score capped at 50. My guess: relVol × 10, or a 0–50 rank inside a 50-bar
  window. The value 46 appearing on BankNifty rules out a constituent count. You can test this by turning off one instance at a time.

Purpose: when a big participant hits BankNifty or Sensex futures, that level is marked on Nifty as a reaction level.

---

## 6. Shark Hunting – option-chain tables

**SEEN.** There is one table per index (Nifty, Sensex, BankNifty), showing the expiry, about 7–12 strikes around ATM (ATM shown as "« 22650 »" on
black, ITM strikes in orange, OTM in blue), CE and PE cells reading **Bullish/Bearish**, and three columns per side (I, II, III) holding
red ▼ or green ▲ arrows.

**INFERRED.** This is the standard **OI-buildup classifier**, done per strike on TradingView option symbols
(`NSE:NIFTY261006C22650`) and their OI series:

| Option price | OI | Buildup | Read for the underlying |
|---|---|---|---|
| ↑ | ↑ | long buildup | CE → Bullish, PE → Bearish |
| ↓ | ↑ | short buildup / writing | CE → Bearish, PE → Bullish |
| ↑ | ↓ | short covering | CE → Bullish, PE → Bearish |
| ↓ | ↓ | long unwinding | CE → Bearish, PE → Bullish |

- I / II / III = the same test on three timeframes (for example 1m/5m/15m) or three volume-spike tiers. The arrow shows the price direction of
  that option on that tier.
- The strike count is limited by TradingView's 40 `request.security` calls, which explains the 7–12 strikes.
- **Better done in Python** with the Kite option chain (the platform already has `options/chain.py` and `options/bs.py`).

---

## 7. GEX [Gamma Finder]

**INFERRED** (hidden in the legend, only referenced in the channel as "gamma down"):
```
for each strike K:  γ_call, γ_put = BlackScholes gamma(S, K, T, IV)
GEX(K) = (OI_call·γ_call − OI_put·γ_put) × lot × S² × 0.01
gamma flip = price where cumulative net GEX changes sign
"gamma down" = spot below flip (dealers short gamma → moves extend)
```
The teal and cyan horizontal levels may also include call-wall and put-wall lines (the strikes with the largest call or put GEX).

---

## 8. Grey items

- **Grey wavy line from the open** (1m charts): lags price and starts at 09:15 → **session VWAP** on futures volume (INFERRED).
- **Grey horizontal band near the open**: probably the **developing session POC / value area** from the hidden `SVP HD` (INFERRED).
- **Small grey boxes projected right of price** (about 15–25 pts): unresolved. They could be imbalance (FVG) boxes or a target box after
  a signal.

---

## 9. Replication plan

| Component | Where to build | Confidence |
|---|---|---|
| Coloured candles, POC lines, GHST_* signals, money-flow lines, zone ladder (parameterised) | Pine v6 – `gti_replica.pine` (draft, alongside this file) | medium |
| Zone ladder calibration | Python in the platform: fit anchor/k from 10 days of logged GTI zones | needs data |
| Shark Hunting OI table, GEX/gamma flip | Python with the Kite option chain, shown as a panel in the platform | medium–high (standard maths) |
| Opening emoji classifier | simple gap rule; calibrate on more days | low |

Note: `pinescriptcollection/GTIMapV4.pine` in the repo is a different design (value map and moving lines). It is not what these
screenshots show.

---

## 10. Update 2 – what the 14 new screenshots add or change

**Script names (legend).** Ghost Trade Pro, Ghost Trade Zones For Options, Shark Hunting ×3, `GEX _ [Gamma Finder]`, **GTI-Gamma checker**,
**Money Flow 007** ×3, SVP HD, Vol. The saved layouts are named "GTI MFv2.0" and "GTI Money 007". A mobile layout also shows
**"GTIforElites"** and **"MF + MI-4"** ×3, which are tiered or renamed versions of the same stack.

**Index volume.** In late-Nov screenshots TradingView shows a **volume pane on NSE:NIFTY itself** (2.28M / 1.48M on 3m bars).
So the candles and bubbles may now run on index volume rather than futures. Your Kite 1m data has volume 0 for the index, so the replica should keep
reading futures volume.

**GHST_TRP2 (new).** A red ▼ at the high of a gap-up opening bar that then sold off hard (23 Nov). This confirms the TRP family is
"trap" signals, numbered by occurrence. TRP1 = first failed push above a level, TRP2 = second or opening-gap trap.
GHST_ST and GHST_LVT print together on the same bar in one shot (23 Oct). ST is the price-structure part (spring) and LVT is the volume part.

**Candles.** Confirmed: a tall **yellow** bullish bar (22 Oct 14:45) and a yellow bar on 6 Nov just before a breakout. Blue bars are mostly
bullish and appear at the start of pushes, and black bars at the start of drops. Same relative-volume reading as §1.

**Green / red bubbles (new).** Translucent circles of **different sizes** sit on candles on the 1m charts. They cluster at breakdowns,
at zone tests and in the last 15 minutes. INFERRED: **volume-spike bubbles**. Size goes with relative volume (3–4 size tiers, the faint small ones are the low tier),
and colour goes with bar direction or buy/sell delta. "Black candle + bubble = entry" from the channel means a bearish climax bar *with* a big
bubble. The pink and light-blue rectangles drawn right after big bubbles look like the **high/low of the spike bar projected forward**
(absorption or order-block box), pink after a sell spike and blue after a buy spike.

**Blue / red horizontal bars (money-flow levels).** These are more consistent now:
**red bars stack under price during rallies** (6 Nov, Nov 25,690 shot) and **blue bars sit above price during drops** (23 Nov, 1 Oct).
That fits levels where a volume spike printed **against** the trend: sell-side spikes absorbed in a rally (trapped shorts, which become support),
and buy-side spikes absorbed in a fall (trapped longs, which become resistance). Thick = bigger spike, thin dashed = smaller or already touched. The
`[INDEX] - [n]` label says which index's futures produced the spike. The number is still unresolved.

**GEX / Charm panel (new, "GTI-Gamma checker").** The table reads:

| Metric | Value | Inference |
|---|---|---|
| GEX Bias Zone | Negative GEX (Blast/Vol) | sign of net dealer gamma: negative means moves extend, positive means they get pinned |
| Charm Window (1:30 PM+) | INACTIVE (Slow Decay) | a time gate: after 13:30 delta decay (charm) speeds up into expiry, so the gamma and charm effects are only "on" late in the day |
| Net GEX Score | −30.65 | Σ over strikes of (CE OI·γ − PE OI·γ), normalised |
| CE Speed Slope | −13.25 | slope of the ATM CE premium over recent bars (the label says "speed"; it reads as a rate of change, not the 3rd-order greek) |

The chart also plots **"CE (Greek-Adj)"** (blue step line) and **"PE (Greek-Adj)"** (red step line) on the Nifty price scale, plus a
**"Base Strike (9:15 C…)"** marker. INFERRED: the script fixes the ATM strike at 09:15, takes that CE's and PE's premiums, and converts them to
index points (premium ÷ delta, or strike ± premium) so you can see on the chart whether calls or puts are leading. This is easy to rebuild in Python from
Kite option quotes using `options/bs.py`.

**Shark Hunting tables.** Now visible with 14–17 strikes per index. The **I** column carries most of the ▲/▼ arrows, and II/III are
mostly empty, which fits I/II/III being increasingly strict tiers rather than three timeframes. PE-side arrows are usually the
opposite of CE-side arrows, as you'd expect if each arrow is an option's own price direction.

**Facebook reel.** Facebook blocks automated access, so I couldn't watch it. If you download it and send a few frames, especially any settings
dialog or the zone inputs, I can fold them in.

---

## 11. Follow-up answers (5 Dec)

### 11.1 How "u ≈ 0.36 % of the open" was measured, and why it moves
1. On each screenshot, convert box edges to prices by interpolating between two price-axis labels (about ±3 pts of error).
2. Ladder centre = midpoint between the Supply and Demand boxes. Compare it with that day's open (from `nifty_1m.csv` or market reports).
3. u = distance from the centre to the **outer** edge of the Supply box. Every other edge then falls at 0.618u, 2.0u and 2.618u.
4. u ÷ open: 0.27 % on 30 Sep and 1 Oct, 0.34 % on 23 Oct, about 0.36 % on 28 Oct, 3 Nov and 6 Nov.

Why it moves (hypotheses, tested where possible):
- **India VIX: ruled out.** VIX was about 14.5 on 29 Sep and about 15.5 on 2 Nov (a 7 % rise), but u/open rose 33 %.
- **Days to weekly expiry: ruled out.** u is flat from 23 Oct to 6 Nov while days-to-expiry went 4 → 6 → 0 → 4.
- **Yesterday's range: ruled out.** u barely moved while daily ranges swung from 190 to 640.
- **Long daily ATR: best fit.** u ≈ 0.26–0.30 × ATR(daily, about 14), and that ATR rose from about 200 pts in late Sep to about 300–340 by early Nov.
  A smoothed ATR would explain both the September→October step and the slow drift up.
- **A manual setting change: still possible.**

Test: fit u against ATR(14) on 10 or more dated screenshots. The platform's Kite daily candles give the ATR.

### 11.2 Bubbles when the index has no volume (Zerodha)
TradingView's own NIFTY volume is almost certainly the **summed volume of the constituents**. Kite doesn't provide that for the index. Options, best first:
1. **Current-month NIFTY futures volume** (one Kite token, 1m candles carry volume). This is the closest and simplest substitute.
2. **Sum of the constituent volumes**: all 50, or the top 10 by weight, which carry about 60 % of the index. It's closer to TradingView, but needs 50 subscriptions.
3. ATM CE + PE option volume: a reasonable activity proxy, but noisy around rolls.

Range is **not** a substitute for volume (bubbles appear on narrow-range bars too).

Normalise by **time of day**, not by a plain moving average:
`relVol(t) = vol(t) / median(vol at the same minute over the last 20 sessions)`.
Without this, every bar at 09:15 and after 15:00 becomes a bubble, which is what the GTI charts show.
Bubble size = tier of relVol (e.g. 2×, 3×, 5×). Colour = bar direction, or tick-rule delta (below).

### 11.3 Trapped-trader bars (red/blue levels)
```
for each futures bar i with relVol(i) >= X:                      # a volume spike
    side  = sign(close-open)  or  sign(delta)                     # delta: tick rule on futures LTP x volume increments
    level = close(i)  (or the spike bar's VWAP)
    sell spike (side<0): TRAPPED SHORTS if within N bars a close > high(i)
        -> draw RED level at `level`, extend right while untouched; dashed once price trades back through it
    buy spike  (side>0): TRAPPED LONGS  if within N bars a close < low(i)
        -> draw BLUE level
    thickness ~ relVol tier
```
- That's why red stacks **under** price in rallies (sellers caught short, so it acts as support) and blue sits **above** price in drops.
- Cross-index: run the same loop on BANKNIFTY and SENSEX futures, but draw the level at **Nifty's price at that same minute**, labelled `[BANKNIFTY]`.
  The bracket number is still unknown. Candidates are the spike's relVol × 10, or bars since the spike. Compare a few labels against the chart to tell.
- Delta from Kite: each tick carries `last_price` and cumulative `volume_traded`. Δvolume on an uptick counts as buy and on a downtick as sell (the Lee-Ready tick rule).
  Kite's `total_buy_quantity`/`total_sell_quantity` are resting orders, not traded volume, so don't use them.

---

## 12. Re-assessment after the transcripts and links (5 Dec)

Sources: the transcripts Balaji shared (Hindi, auto-generated, so wording may be off), the open-source TradingView script
**"Ghost Zones GTI – Adaptive Demand & Supply Zones (ADSZ)"** by *chetasmahajan*, and ghosttradeindicator.com.
**Scribd was not readable**: only the title and summary load without a login, and the built-in browser wasn't available to this thread.

### 12.1 Zones – the formula is now known (published in the open-source script)
```
sigma        = slope × ATR(n) on the zone timeframe        (D: n=20, slope 0.69 · W: n=5, slope 0.68 · Q/HY: 0.89/0.88)
centre       = OPEN of the D / W / M / 4H bar
Strong zone  = open ± sigma,            width sigma/4                 -> "Supply Target / Demand Target"
Weak zone    = open ± sigma/(2·√2),     width sigma/(4·1.618)          -> "Supply / Demand"
```
This reproduces the ladder measured in §3 **exactly**. Weak zone = 0.276σ…0.431σ and strong = 0.875σ…1.125σ.
Divided by 0.431σ, that gives 0.64 / 1.0 / 2.03 / 2.61, which is the 0.618 / 1 / 2 / 2.618 pattern I measured.
So **u = 0.431σ ≈ 0.30 × ATR(20)**. It "changed" from 0.27 % to 0.36 % because Nifty's 20-day ATR rose (about 205 pts in late Sep →
about 285 pts in early Nov). It isn't a percentage at all. The earlier best fit (0.26–0.30 × ATR) was right.
The transcripts confirm the same timeframe set: "intraday zones daily and 4-hour, weekly for swing, monthly, quarterly, half-yearly".
Whether this open script *is* GTI's code or a faithful clone, its geometry is the same.

### 12.2 "POC" lines are pivots, not volume profile
The script documents Daily POC = previous day's **(H+L+C)/3** (CPR central pivot) and the gold **Weekly POC** = weekly pivot.
Check: the 1 Oct teal line at 22674.6 vs 30 Sep (H+L+C)/3 = 22675.0. The transcripts call the gold line the "average price of buyers
and sellers, drawn once a week". Above it the market is bullish, below it bearish, and far from it the market tends to revert ("magnet").
§2 is corrected accordingly.

### 12.3 Candles – volume **delta** with 4 conditions (transcript)
Quote (translated): "this is not volume, it is volume delta – we have put four conditions". Blue = institutional buying,
black = institutional selling, yellow = "operator" or reversal candle (at a top in a bull trend the market stops or reverses; "80 % of the time short").
They also stress that "even such a small candle can show institutional activity", which rules out range-based colouring.

INFERRED 4 conditions (standard volume-delta logic):
```
delta = Σ over lower-TF sub-bars of volume × sign(sub_close − sub_open)      # Pine: request.security_lower_tf; Kite: futures 1m / tick rule
z     = delta / stdev(delta, N)
BLUE   : z ≥ +k  and close > open        (aggressive buying, price agrees)
BLACK  : z ≤ −k  and close < open        (aggressive selling, price agrees)
YELLOW : |z| ≥ k and sign(delta) ≠ sign(close − open)   (absorption: big delta, price goes the other way = "operator")
         or |z| ≥ k with body ≤ 30 % of range
```
The exact thresholds are unknown. The Scribd settings guide probably lists them.

### 12.4 Bubbles = "liquidity"
The transcript says bubbles show "where big liquidity is coming in". The open script's bubbles are LuxAlgo-style **volume spikes**:
`z = (volume − SMA50(volume)) / stdev50(volume)`, drawn from 3σ with size growing up to 12σ+, green bullish and red bearish.
Without index volume on Kite: use NIFTY futures volume and normalise by **time of day** (see §11.2), or plain z-score on futures if you
want to match the script exactly.

### 12.5 Signals named in the transcripts
- **GHST_BE = "Buying End"** probability candle: buyers trapped at the top, followed by an M pattern. **SE = Selling End** (mirror).
- **Trap signal (TRP)** = "mostly a selling signal". Buyers or sellers are trapped and the market reverses.
- Zone target ≈ **1 : 1.7** RR. "**A zone works only once**". Don't take a second entry, and don't trade the breakdown through a zone.

### 12.6 The "4 characters" of the market (reel transcript)
1. **Zone to zone**: price travels from one GTI zone to the next.
2. **M and W patterns**: called "institutional" patterns. Whales enter at a small, specific area, so the patterns are tight, not wide.
3. **Liquidity hunting**: stop-hunts that retail doesn't recognise (the bubbles and trap signals).
4. **Cup (and handle) pattern** that joins zone to zone.

### 12.7 Inter-market filter (transcript)
Use **TCS weekly zones as a filter for Nifty**: TCS at weekly support means Nifty tends up intraday, and at resistance it tends down. Use **Asian Paints for
BankNifty** (their rationale is crude oil derivatives). The weekly zones are known on Monday, and Nifty's daily and 4H zones are used for entries on the 5m chart.
This is a claim from the vendor with no evidence shown. It is easy to test in the platform.

### 12.8 What would still help
- The Scribd PDF text (download it or paste screenshots of its settings pages). It likely holds the candle-delta thresholds and the defaults.
- A screenshot of the **Ghost Trade Pro settings dialog** (Inputs tab).

---

## 13. Scribd settings guide (16 screenshots, 5 Dec) – what changes

The guide covers the older **"GHOSTTRADES ZONES"** script (examples from 2024, run on a BANKNIFTY *futures* 3m chart). It is separate from
"Ghosttrades OPTIONS ZONES", which the guide says is only for options charts.
- **Zones:** "plots 4 zones once the market opens" and they are non-repainting. This confirms the **open anchor**. The TF1–TF3 dropdowns offer 4H / Daily / Weekly /
  Monthly / Quarterly / HalfYearly / None, with a History toggle each. **No ATR or width inputs are exposed**, so the constants are hard-coded.
  The open-source Ghost Zones formula (§12.1) is still the only one that fits the measured ladder. The guide's own trading rules:
  the first touch of Supply usually rejects; **SL = a 3m candle closing beyond the zone**; a broken zone flips role; it's not always zone to zone, so backtest.
- **Blue / black candles:** "major buying / selling volume", to be read on the **3m** timeframe. Trade the break of their high or low with a small SL. Don't buy a blue candle
  that forms at Supply or Supply Target on the first attempt, and the mirror for black at Demand. (The guide says "volume", the later video says
  "volume delta". The Pro version probably moved to delta.)
- **Parrot-green candle (new):** "exhaustion signal". Sell when its low breaks, SL = the previous candle's high, works best on BankNifty, avoid it in a strong uptrend.
  This is most likely the forerunner of today's yellow "operator" candle and of GHST_BE.
- **Golden and cyan lines:** support/resistance lines that can be toggled. This fits §12.2 (weekly and daily pivots).
- **VIX table:** daily range = ±VIX/√252 (14.32 → ±0.90 %), hourly = daily/2.5 (±0.36 %), giving a min/max range for the index.
  I checked this against the zones: **the zones do not use VIX** (implied σ was only 68–85 % of the VIX move and didn't track it). They stay ATR-based.
- **Volume table:** the last 7 bars with time, ▲/▼, price and volume. Buyers green, sellers yellow, **using the chart's volume**. So the vendor
  runs it on futures charts. That answers the earlier question: **use futures volume**.
- **Weekly range table:** average weekly High−Low and Open−Close over the last 1/3/5/7/10/15/20 weeks, aligned to the weekly expiry day
  (setting: session 09:15–15:15, expiry day selectable). It shows how much of the typical weekly range is "left". Easy to rebuild.
- Extras that are all standard: VWAP / MVWAP(50), "Magic Line" up/down (extra S/R, formula not given), 3 MAs, Supertrend (10,2) and (10,3), Fibonacci
  pivots (0.382 / 0.618 / 1, daily), and an RSI(14) value label on the last candle.

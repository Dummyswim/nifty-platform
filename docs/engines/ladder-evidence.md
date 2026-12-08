# GTI – consolidated reassessment (5 Dec 2026)

Sources combined: 25 chart screenshots (Telegram), 3 video transcripts plus 2 reel transcripts (Hindi, auto-generated), the vendor site,
the open-source TradingView script **"Ghost Zones GTI – ADSZ" (chetasmahajan)**, and 16 pages of the **Scribd settings guide** ("GHOSTTRADES ZONES").
Detailed evidence is in `GTI_reverse_engineering.md` (§ numbers below point there).

**Status key.** CONFIRMED = stated by the vendor or the open script **and** checked against screenshots or data. STATED = said by the vendor but not checked by me.
INFERRED = my reconstruction. UNKNOWN = no evidence yet.

---

## 1. Scorecard

| Part | Status | What we know | Rebuild on Kite | Still needs evidence |
|---|---|---|---|---|
| **Zone ladder** (Supply, Supply Target, Demand, Demand Target) | **CONFIRMED** | Centred on the **open** of the D/4H/W/M bar (Scribd: "plots 4 zones once the market opens"). **Checked on 10 days**; the centre equals the open within 0.75–4 pts wherever the open is known (29 Sep: 0.75 pt). On an option chart the ladder even goes **below zero**, which proves it is a formula (open ± k·ATR) and not price structure. Edges: weak = open ± σ/(2√2), width σ/(4φ); strong = open ± σ, width σ/4 (open script). This reproduces the measured 0.618/1/2/2.618 ladder exactly. σ = 0.69 × ATR(20) daily (0.68 × ATR(5) weekly). §3, §12.1, §13 | Kite daily candles → ATR(20); 09:15 open from the 1m feed; 4 bands. About 20 lines of Python. | Implied ATR(20) by date: 22 Sep 193, 24 Sep 189, 25 Sep 200, 29 Sep 207, 30 Sep 205, 1 Oct 208, 23 Oct 262, 3 Nov 284, 6 Nov 297. SMA or Wilder can be settled with one pull of Kite daily candles. |
| Zone usage rules | STATED | First touch of Supply usually rejects. **SL = a 3m candle closing beyond the zone.** A broken zone flips role. **A zone works once.** Target ≈ 1:1.7. Don't trade the breakdown. Scribd + transcripts. | Rules engine on 3m bars. | Any proof it's profitable after your 3-pt cost. None was shown. |
| Teal (daily) and gold (weekly) lines – called "POC" | **CONFIRMED** (daily) / INFERRED (weekly) | Daily = previous day's (H+L+C)/3: 1 Oct teal 22674.6 vs 30 Sep pivot 22675.0. Weekly gold = weekly pivot; "magnet / mean reversion"; above = bullish. Scribd: golden and cyan = S/R lines. §12.2 | Kite daily/weekly OHLC → (H+L+C)/3. | One weekly value checked against a weekly OHLC. |
| **Blue / black candles** | STATED meaning, INFERRED formula | Blue = major buying, black = major selling, read on **3m**. Scribd says "volume"; the video says "**volume delta, 4 conditions**", and that even small candles can be coloured. | NIFTY **futures** 1m: delta = Σ vol × sign of the sub-bar (or tick rule on futures ticks). Blue = delta z ≥ k on a green bar, black = z ≤ −k on a red bar. | The 4 conditions and thresholds. Best source: a settings screenshot of **Ghost Trade Pro**. |
| **Yellow "operator" candle** | STATED meaning, INFERRED formula | Reversal candle. At the top of a bull trend the market stops or reverses ("80 % short"). | Big delta that **opposes** the candle direction (absorption), or big delta with a small body. | Thresholds. |
| **Parrot-green candle** (older version) | STATED | "Exhaustion signal": sell on a break of its low, SL = previous high. Best on BankNifty, avoid in strong uptrends. Probably the predecessor of yellow / GHST_BE. | Same as yellow, on up-bars only. | Whether it still exists in Pro. |
| **Bubbles** | STATED meaning, INFERRED formula | "Liquidity is coming in". The open script uses LuxAlgo volume spikes: z = (vol − SMA50)/σ50, sizes from 3σ to 12σ. | Futures volume z-score. Add a time-of-day baseline if you want fewer 09:15 and 15:00 bubbles. | Whether GTI uses z-score or another rule. Bubble colour rule. |
| GHST_BE / GHST_SE | STATED names, INFERRED rules | **BE = Buying End**, **SE = Selling End**: buyers or sellers exhausted or trapped, often followed by an M/W pattern. | Climax candle (blue/black) followed by a rejection wick near a zone or a swing extreme. | Exact rule. |
| GHST_TRP1 / TRP2 | STATED meaning, INFERRED rule | "Trap signal, mostly a sell signal". Seen at retests of highs and on a failed gap-up. | Poke above a swing high, then close back below it on raised volume. | Exact rule. |
| GHST_LVT, GHST_ST | INFERRED | Placement fits a Low-Volume Test and a Spring (VSA). | VSA rules (§4). | Anything from the vendor. |
| Red/blue money-flow bars `[INDEX]-[n]` | INFERRED | Spikes in Nifty, BankNifty and Sensex futures. Red stacks under price in rallies and blue above in drops, which fits trapped traders. Script names seen: **GTI Money Flow 007 / MoneyFlowFinder007 / GTI MoneyFlow007v2.0** (invite-only). Across about 45 labels **n is always 1–50**, which suggests a 50-bar window (rank or age of the spike). §11.3 | Spike plus a trapped test on each index's futures, drawn at Nifty's price. | Rank vs age: needs the **same line** captured twice, a few minutes apart. |
| Shark Hunting (option-chain table) | INFERRED (standard) | OI-buildup per strike (price vs OI). I/II/III = tiers. §6 | Kite option quotes plus OI each minute. | Tier definitions. |
| GEX / Charm panel | INFERRED (standard) | Net dealer gamma sign, charm gate after 13:30, 09:15 ATM CE and PE premiums plotted in index points. §10 | `options/bs.py` gamma × OI. | The normalisation of "Net GEX Score". |
| **VIX table** | **CONFIRMED** | Daily range = ±VIX/√252 (14.32 → 0.90 %), hourly = daily/2.5 (0.36 %), giving a min/max for the index. **Not used by the zones** (checked). §13 | Kite INDIAVIX quote. Trivial. | – |
| Weekly expiry-range table | CONFIRMED (Scribd) | Average weekly H−L and O−C over 1/3/5/7/10/15/20 weeks, aligned to the expiry day. | Kite daily OHLC grouped by expiry week. | – |
| Volume table | CONFIRMED (Scribd) | The last 7 bars of **chart** volume, with buyers green and sellers yellow. The example runs on BankNifty **futures**, so the vendor uses futures volume too. | Futures 1m. | – |
| Extras | CONFIRMED (Scribd) | VWAP / MVWAP(50), 3 MAs, Supertrend (10,2) and (10,3), Fibonacci pivots 0.382/0.618/1, RSI(14) label, "Magic Line" up/down. | All standard. | The Magic Line formula. |
| 🌍 / 🏀 opening emojis | UNKNOWN | Only on the first bar. Guess: gap classifier. | – | Vendor explanation. |
| TCS → Nifty, Asian Paints → BankNifty filter | STATED, untested | TCS at a weekly support → Nifty up intraday, and the mirror case. | Weekly zones on TCS and Asian Paints from Kite. | A test. Easy in the platform. |
| "4 market characters" | STATED | Zone to zone, M/W "institutional" patterns, liquidity hunting, cup and handle. | Discretionary, not a formula. | – |

## 2. What changed from earlier answers
- **The zone unit is ATR, not a %.** σ = 0.69 × ATR(20). The jump from 0.27 % to 0.36 % was Nifty's ATR rising.
- **"POC" lines are pivots** (H+L+C)/3, not volume profile.
- **Candles are volume-delta based** (Pro) or volume based (older Zones), read on 3m. They are not raw-volume PVSRA.
- **BE/SE = Buying End / Selling End**, not "Buying / Selling Exhaustion". The meaning is the same.
- The vendor's own tools run on **futures** charts, which settles the "no index volume on Kite" question.

## 3. Build order on Kite (if we go ahead)
1. Zones plus pivot lines (fully specified, and testable now on platform data).
2. Futures-volume features: bubbles (z-score), blue/black/yellow via delta.
3. Signals: BE/SE/TRP via simple rules, then backtest with your 3-pt cost on the existing research engine.
4. Option-chain items (Shark Hunting, GEX) last. They are standard but need more data plumbing.

## 4. Evidence that would close the gaps
- A screenshot of the **Ghost Trade Pro Inputs tab** (candle thresholds, signal settings).
- 10+ **dated** screenshots with the price axis visible and Daily zones shown, to pin the ATR variant.
- One screenshot with a **[BANKNIFTY]-[n]** label next to the BankNifty futures chart at the same minute, to decode n.


## 5. Batch-4 screenshots (22 Sep – 1 Oct) – what changed
- **Zones:** 4 new dated days fit the same formula (ratios 0.63–0.65 / 1 / 2.0 / 2.57–2.60 every day). 29 Sep centre 22733.2 vs official open 22732.45.
  The implied ATR(20) climbs smoothly (189 → 208 over late Sep, about 285 by early Nov), which is what an ATR does. **Zones are now settled except for the exact ATR variant.**
- **Option charts:** the same 4-zone ladder is drawn on option premiums, and on a 23400 PE it goes negative. That confirms the formula is applied blindly to any symbol.
- **Signals:** GHST_BE prints right after consecutive **blue** climax candles at a high (25 Sep), and GHST_SE right after **black** ones (29 Sep, 1 Oct). That supports "climax then exhaustion". GHST_TRP2 printed on a gap-up opening bar (22 Sep), which supports "gap / second trap".
- **Ghost Trade Pro data window** again shows the bar's rounded H/L/C, which confirms the recoloured candles are drawn with plotcandle.
- **Whale Tracker** shows two values (2.28 / −0.73). That looks like buy-side and sell-side z-scores, which supports z-score bubbles (inferred).
- **New table, "Morning Strategy":** a fixed per-strike CE/PE Bullish/Bearish list taken in the morning. It's a snapshot version of Shark Hunting.
- **[n] labels:** still not decoded. Every value seen is 1–50.

## 6. "Zones are created 5 minutes after the open?" – checked
Zone centre vs candidate anchors (1m Kite data):

| Day | Zone centre | 09:15 open | 09:20 price | First-5m mid | First-5m HLC/3 |
|---|---|---|---|---|---|
| 23 Oct | 22742.6 | **22742.2** | 22728.2 | 22752.9 | 22744.7 |
| 28 Oct | 22677.3 | **22678.0** | 22574.9 | 22622.8 | 22606.8 |
| 3 Nov | 23578.0 | **23582.2** | 23574.4 | 23545.1 | 23554.9 |
| 6 Nov | 24537.6 | 24518.2 | 24512.8 | 24453.1 | 24473.0 |

The **09:15 open** wins clearly (28 Oct: the open is 0.7 pts off, the 09:20 price is 102 pts off). The zones may only *appear* a few minutes after the open
(for example, if the script waits for a confirmed bar or a higher-timeframe fetch), but the anchor is the open. 6 Nov stays unexplained by every candidate.

/** NVS 5m + 50-day trend watch (pure). As tested (strategy re-test 2026-12-02; not proven): an NVS BUY (SELL)
 *  on 5m counts only when the previous official close is above (below) the average of the 50 closes before
 *  the session; enter at the next bar's open, stop beyond the signal bar by 0.25 ATR (at least 1 ATR), no
 *  target, exit at 15:15. +11.8 points a trade after 3 points cost over 74 trades, most of it in two months. */

import type { OHLC } from "./openingRange";

export const SMA_DAYS = 50;
const IST = 19800;
const istDate = (t: number) => new Date((t + IST) * 1000).toISOString().slice(0, 10);

export interface Daily { dates: string[]; closes: number[] }
export interface Trend { prev: number; sma: number }

/** Previous close and the 50-close average before the session of `t`; null when history is too short. */
export function trendBefore(d: Daily, t: number): Trend | null {
  const day = istDate(t);
  let n = 0;
  while (n < d.dates.length && d.dates[n]! < day) n++;
  if (n < SMA_DAYS) return null;
  const xs = d.closes.slice(n - SMA_DAYS, n);
  return { prev: d.closes[n - 1]!, sma: xs.reduce((a, b) => a + b, 0) / SMA_DAYS };
}

export interface NvsSignal { t: number; side: 1 | -1 }
export interface NvsEvent { t: number; side: 1 | -1; close: number; stop: number; trend: Trend; with: boolean }

function atr14(b: OHLC): number[] {
  const out: number[] = [];
  let a = NaN, sum = 0;
  for (let i = 0; i < b.t.length; i++) {
    const p = i ? b.c[i - 1]! : null;
    const tr = p === null ? b.h[i]! - b.l[i]! : Math.max(b.h[i]! - b.l[i]!, Math.abs(b.h[i]! - p), Math.abs(b.l[i]! - p));
    if (Number.isNaN(a)) { sum += tr; if (i === 13) a = sum / 14; } else a = (a * 13 + tr) / 14;
    out.push(a);
  }
  return out;
}

/** One event per NVS signal on a bar of `b` with a known trend; `with` = the signal agrees with the trend. */
export function nvsTrendEvents(sig: NvsSignal[], b: OHLC, d: Daily): NvsEvent[] {
  const at = new Map(b.t.map((t, i) => [t, i]));
  const atr = atr14(b);
  const out: NvsEvent[] = [];
  for (const s of sig) {
    const i = at.get(s.t);
    const tr = trendBefore(d, s.t);
    if (i === undefined || !tr || Number.isNaN(atr[i]!)) continue;
    const c = b.c[i]!, ext = s.side === 1 ? b.l[i]! : b.h[i]!;
    const risk = Math.max(s.side * (c - ext) + 0.25 * atr[i]!, atr[i]!);
    out.push({ t: s.t, side: s.side, close: c, stop: c - s.side * risk, trend: tr, with: s.side * (tr.prev - tr.sma) > 0 });
  }
  return out;
}

const fmt = (x: number) => x.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const hhmm = (t: number) => new Date((t + IST) * 1000).toISOString().slice(11, 16);

export function nvsTrendText(e: NvsEvent): { title: string; body: string } {
  const up = e.side === 1;
  const trend = `NIFTY's previous close ${fmt(e.trend.prev)} is ${e.trend.prev > e.trend.sma ? "above" : "below"} its 50-day average ${fmt(e.trend.sma)}`;
  const when = hhmm(e.t + 300);
  if (!e.with) {
    return {
      title: `${up ? "▲" : "▼"} NVS 5m ${up ? "BUY" : "SELL"} · against the trend · skip · ${when}`,
      body: `NVS signalled ${up ? "BUY" : "SELL"} at ${fmt(e.close)}, but ${trend}, so the tested rule skips it.`,
    };
  }
  return {
    title: `${up ? "▲" : "▼"} NVS 5m + trend · paper ${up ? "buy CE" : "buy PE"} · ${when}`,
    body: `NVS signalled ${up ? "BUY" : "SELL"} at ${fmt(e.close)} and ${trend}. Paper trade on index levels: enter at the next ` +
      `bar's open, stop ${fmt(e.stop)}, no target: hold until 15:15. Tested at +11.8 points a trade after costs over 74 ` +
      `trades, but most of it came in two strong months: paper trade only.`,
  };
}

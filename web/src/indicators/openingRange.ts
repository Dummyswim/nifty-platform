/** Opening range (09:15-09:30 IST) lines and the 15m opening-range breakout watch (pure).
 *  Rule, as tested in the 15m strategy test (docs/research; not proven): after 09:30, the first 15m close above
 *  the range high (below the low) is a long (short) signal, once per side per day, entry at the next bar's open
 *  no later than 14:00; stop beyond the signal bar by 0.25 ATR, at least 1 ATR, skipped when wider than
 *  2.5 ATR; target 2x the risk; exit after 90 minutes if neither is hit. ATR = Wilder 14 on 15m bars. */

export interface OHLC { t: number[]; o: number[]; h: number[]; l: number[]; c: number[] }

const IST = 19800;
const OPEN = 9 * 60 + 15, OR_END = 9 * 60 + 30, LAST_SIGNAL_END = 13 * 60 + 45, CLOSE = 15 * 60 + 30;
const B15 = 900;
export const istDay = (t: number) => Math.floor((t + IST) / 86400);
const istMin = (t: number) => Math.floor(((t + IST) % 86400) / 60);

export interface Range { day: number; hi: number; lo: number; from: number; to: number }

/** Per session whose bars cover 09:15-09:30: the range and where its lines run (09:30 to the session close). */
export function openingRanges(b: OHLC, tfSec: number): Range[] {
  const out: Range[] = [];
  let cur: { day: number; hi: number; lo: number; first: number; full: boolean } | null = null;
  const flush = () => { if (cur?.full) out.push({ day: cur.day, hi: cur.hi, lo: cur.lo, from: cur.day * 86400 - IST + OR_END * 60, to: cur.day * 86400 - IST + CLOSE * 60 }); };
  for (let i = 0; i < b.t.length; i++) {
    const t = b.t[i]!, d = istDay(t), m = istMin(t);
    if (!cur || cur.day !== d) { flush(); cur = { day: d, hi: -Infinity, lo: Infinity, first: m, full: false }; }
    if (m >= OPEN && m * 60 + tfSec <= OR_END * 60) { cur.hi = Math.max(cur.hi, b.h[i]!); cur.lo = Math.min(cur.lo, b.l[i]!); }
    else if (m >= OR_END && cur.first === OPEN && Number.isFinite(cur.hi)) cur.full = true;
  }
  flush();
  return out;
}

/** 15m bars anchored at 09:15 from a 1m/3m/5m/15m series; only complete buckets (a later bucket exists, or the
 *  last member ends the bucket). `last` = start of the bucket's last member bar (when it was known). */
export function to15(b: OHLC, tfSec: number): (OHLC & { last: number[] }) | null {
  if (B15 % tfSec) return null;
  const r = { t: [] as number[], o: [] as number[], h: [] as number[], l: [] as number[], c: [] as number[], last: [] as number[] };
  let k = -1, kEnd = 0;
  for (let i = 0; i < b.t.length; i++) {
    const t = b.t[i]!, m = istMin(t);
    if (m < OPEN || m >= CLOSE) continue;
    const start = t - ((m - OPEN) % 15) * 60 - (t % 60);
    if (k < 0 || r.t[k] !== start) {
      k++; r.t.push(start); r.o.push(b.o[i]!); r.h.push(b.h[i]!); r.l.push(b.l[i]!); r.c.push(b.c[i]!); r.last.push(t);
    } else {
      r.h[k] = Math.max(r.h[k]!, b.h[i]!); r.l[k] = Math.min(r.l[k]!, b.l[i]!); r.c[k] = b.c[i]!; r.last[k] = t;
    }
    kEnd = t + tfSec;
  }
  if (k >= 0 && kEnd < r.t[k]! + B15) for (const a of [r.t, r.o, r.h, r.l, r.c, r.last]) a.pop(); // forming bucket
  return r;
}

function atr14(b: OHLC): number[] {
  const out: number[] = [];
  let a = NaN, prev: number | null = null, sum = 0;
  for (let i = 0; i < b.t.length; i++) {
    const tr = prev === null ? b.h[i]! - b.l[i]! : Math.max(b.h[i]! - b.l[i]!, Math.abs(b.h[i]! - prev), Math.abs(b.l[i]! - prev));
    prev = b.c[i]!;
    if (Number.isNaN(a)) { sum += tr; if (i === 13) a = sum / 14; } else a = (a * 13 + tr) / 14;
    out.push(a);
  }
  return out;
}

export interface OrbEvent { t: number; at: number; side: 1 | -1; close: number; hi: number; lo: number; stop: number; target: number; risk: number; skip: boolean }

/** Breakout signals on complete 15m bars. `at` = start of the chart bar that completed the 15m bar. */
export function orbEvents(b15: OHLC & { last: number[] }, ranges: Range[]): OrbEvent[] {
  const byDay = new Map(ranges.map((r) => [r.day, r]));
  const atr = atr14(b15);
  const done = new Set<string>();
  const out: OrbEvent[] = [];
  for (let i = 0; i < b15.t.length; i++) {
    const t = b15.t[i]!, r = byDay.get(istDay(t)), a = atr[i]!;
    const endMin = istMin(t) + 15;
    if (!r || istMin(t) < OR_END || endMin > LAST_SIGNAL_END || Number.isNaN(a)) continue;
    for (const side of [1, -1] as const) {
      const key = `${r.day}:${side}`, c = b15.c[i]!, lv = side === 1 ? r.hi : r.lo;
      if (done.has(key) || side * (c - lv) <= 0) continue;
      done.add(key);
      const ext = side === 1 ? b15.l[i]! : b15.h[i]!;
      const risk = Math.max(side * (c - ext) + 0.25 * a, a);
      out.push({ t, at: b15.last[i]!, side, close: c, hi: r.hi, lo: r.lo, stop: c - side * risk, target: c + side * 2 * risk, risk, skip: risk > 2.5 * a });
    }
  }
  return out;
}

const fmt = (x: number) => x.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const hhmm = (t: number) => new Date((t + IST) * 1000).toISOString().slice(11, 16);

export function orbText(e: OrbEvent): { title: string; body: string } {
  const up = e.side === 1;
  const lead = `NIFTY's 15m bar closed at ${fmt(e.close)}, ${up ? "above" : "below"} the 09:15–09:30 ${up ? "high" : "low"} ${fmt(up ? e.hi : e.lo)}.`;
  if (e.skip) {
    return {
      title: `${up ? "▲" : "▼"} Opening-range breakout · skip · ${hhmm(e.t + B15)}`,
      body: `${lead} The stop would be ${Math.round(e.risk)} points away, wider than 2.5× a normal 15m bar, so the tested rule skips this one.`,
    };
  }
  return {
    title: `${up ? "▲" : "▼"} Opening-range breakout · paper ${up ? "buy CE" : "buy PE"} · ${hhmm(e.t + B15)}`,
    body: `${lead} Paper trade on index levels: enter at the next bar's open, stop ${fmt(e.stop)}, target ${fmt(e.target)} ` +
      `(2× the ${Math.round(e.risk)}-point risk). If neither is hit, exit after 90 minutes. ` +
      `Tested at +3.9 points a trade after costs over 136 trades, but not proven: paper trade only.`,
  };
}

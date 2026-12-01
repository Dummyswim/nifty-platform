export interface Quote {
  last: number;
  prevClose: number | null;
  change: number | null;
  pct: number | null;
}

/** IST calendar day index of a UTC epoch-second timestamp. */
export function istDay(t: number): number {
  return Math.floor((t + 19800) / 86400);
}

/** IST day index of an ISO date key (YYYY-MM-DD), on the same scale as `istDay`. */
const keyDay = (k: string) => Math.floor(Date.parse(`${k}T00:00:00Z`) / 86_400_000);

/** Last close vs the previous IST session's close: its official close when `closes` (IST date ->
 * close) has it, else its last bar. With no earlier bars, the latest official close before the day. */
export function lastQuote(t: number[], c: number[], closes: Record<string, number> = {}): Quote | null {
  const n = Math.min(t.length, c.length);
  if (n === 0) return null;
  const last = c[n - 1];
  const day = istDay(t[n - 1]);
  let i = n - 2;
  while (i >= 0 && istDay(t[i]) >= day) i--;
  let prevClose: number | null = null;
  if (i >= 0) {
    const prevDay = istDay(t[i]);
    const key = Object.keys(closes).find((k) => keyDay(k) === prevDay);
    prevClose = key !== undefined ? closes[key]! : c[i];
  } else {
    const keys = Object.keys(closes).filter((k) => keyDay(k) < day).sort();
    if (keys.length) prevClose = closes[keys[keys.length - 1]!]!;
  }
  if (prevClose === null) return { last, prevClose: null, change: null, pct: null };
  const change = last - prevClose;
  return { last, prevClose, change, pct: (change / prevClose) * 100 };
}

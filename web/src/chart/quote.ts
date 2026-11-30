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

/** Last close vs the last close of the previous IST session. */
export function lastQuote(t: number[], c: number[]): Quote | null {
  const n = Math.min(t.length, c.length);
  if (n === 0) return null;
  const last = c[n - 1];
  const day = istDay(t[n - 1]);
  let i = n - 2;
  while (i >= 0 && istDay(t[i]) >= day) i--;
  if (i < 0) return { last, prevClose: null, change: null, pct: null };
  const prevClose = c[i];
  const change = last - prevClose;
  return { last, prevClose, change, pct: (change / prevClose) * 100 };
}

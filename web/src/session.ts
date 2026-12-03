/** Where an instant sits in the NSE trading day (09:15-15:30 IST, Mon-Fri), by the clock only:
 * the browser does not know exchange holidays, so this never claims the market is open. */

const OPEN = 9 * 60 + 15;
const CLOSE = 15 * 60 + 30;

const fmt = new Intl.DateTimeFormat("en-GB", {
  timeZone: "Asia/Kolkata", weekday: "short", day: "numeric", month: "long",
  hour: "2-digit", minute: "2-digit", hourCycle: "h23",
});

export type Phase = "weekend" | "before" | "trading" | "after";

export interface SessionState {
  time: string; // "09:32"
  date: string; // "Wed 2 December"
  phase: Phase;
  frac: number; // 0..1 through 09:15-15:30
  text: string;
}

function span(min: number): string {
  const h = Math.floor(min / 60);
  const m = min % 60;
  return h ? `${h} h ${m} min` : `${m} min`;
}

export function sessionState(d: Date): SessionState {
  const p = Object.fromEntries(fmt.formatToParts(d).map((x) => [x.type, x.value]));
  const mins = Number(p.hour) * 60 + Number(p.minute);
  const weekend = p.weekday === "Sat" || p.weekday === "Sun";
  const phase: Phase = weekend ? "weekend" : mins < OPEN ? "before" : mins < CLOSE ? "trading" : "after";
  const frac = phase === "trading" ? (mins - OPEN) / (CLOSE - OPEN) : phase === "after" ? 1 : 0;
  const text = {
    weekend: "Weekend. Trading hours resume Monday at 09:15.",
    before: `Trading hours start at 09:15, in ${span(OPEN - mins)}.`,
    trading: `In trading hours. The close is in ${span(CLOSE - mins)}.`,
    after: "Trading hours ended at 15:30.",
  }[phase];
  return { time: `${p.hour}:${p.minute}`, date: `${p.weekday} ${p.day} ${p.month}`, phase, frac, text };
}

/** Hour marks on the 09:15-15:30 bar, as fractions. */
export const HOUR_MARKS: { label: string; at: number }[] = [10, 11, 12, 13, 14, 15].map((h) => ({
  label: String(h),
  at: (h * 60 - OPEN) / (CLOSE - OPEN),
}));

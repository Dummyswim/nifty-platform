/** "Get ready" watch on Balu Zone taps (pure). Idea from hybrid.pine's Zone Scalp path: a closed bar inside
 *  a demand (supply) zone arms a watch; a later close above the highest high (below the lowest low) of the
 *  last LOOKBACK bars confirms the zone held, a close beyond the zone's far edge means it broke, and after
 *  ARM_BARS bars without either the watch ends quietly. Closed bars only; nothing here is a tested signal. */

export const LOOKBACK = 3;
export const ARM_BARS = 6;

export interface Bars { t: number[]; h: number[]; l: number[]; c: number[] }
/** Balu plots by engine bar start: loc_idx (0 demand, 1 mid, 2 supply), tapped zone edges */
export interface ZonePlots { t: number[]; loc: (number | null)[]; demandBot: (number | null)[]; supplyTop: (number | null)[] }

export type Side = 1 | -1; // 1 = demand (buyers), -1 = supply (sellers)
export interface ZoneEvent {
  t: number; // bar start of the bar that produced the event
  side: Side;
  kind: "arm" | "held" | "broke";
  edge: number; // demand bottom / supply top
  trigger: number; // the close that confirms the zone held
  close: number;
}

interface Armed { i: number; edge: number; trigger: number }

export function zoneEvents(bars: Bars, plots: ZonePlots, n = bars.t.length): ZoneEvent[] {
  const at = new Map(plots.t.map((t, k) => [t, k]));
  const out: ZoneEvent[] = [];
  const armed: Record<Side, Armed | null> = { 1: null, [-1]: null } as Record<Side, Armed | null>;
  let prevLoc: number | null = null;
  for (let i = 0; i < n; i++) {
    const k = at.get(bars.t[i]!);
    if (k === undefined) continue;
    const t = bars.t[i]!, c = bars.c[i]!;
    for (const side of [1, -1] as const) {
      const a = armed[side];
      if (!a || i <= a.i) continue;
      if (side * (c - a.edge) < 0) out.push({ t, side, kind: "broke", edge: a.edge, trigger: a.trigger, close: c });
      else if (side * (c - a.trigger) > 0) out.push({ t, side, kind: "held", edge: a.edge, trigger: a.trigger, close: c });
      else if (i - a.i < ARM_BARS) continue;
      armed[side] = null;
    }
    const loc = plots.loc[k] ?? null;
    for (const side of [1, -1] as const) {
      const here = side === 1 ? 0 : 2;
      const edge = side === 1 ? plots.demandBot[k] : plots.supplyTop[k];
      if (loc !== here || prevLoc === here || armed[side] || edge == null) continue;
      const lo = Math.max(0, i - LOOKBACK + 1);
      const trigger = side === 1 ? Math.max(...bars.h.slice(lo, i + 1)) : Math.min(...bars.l.slice(lo, i + 1));
      armed[side] = { i, edge, trigger };
      out.push({ t, side, kind: "arm", edge, trigger, close: c });
    }
    prevLoc = loc;
  }
  return out;
}

const fmt = (x: number) => x.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const hhmm = (t: number) => new Date((t + 19800) * 1000).toISOString().slice(11, 16);
const TF_MIN: Record<string, number> = { "1m": 1, "3m": 3, "5m": 5, "10m": 10, "15m": 15, "30m": 30, "1h": 60 };

/** Beginner wording. `tf` is the engine timeframe; times are the bar's close in IST. */
export function zoneText(e: ZoneEvent, tf: string): { title: string; body: string } {
  const demand = e.side === 1;
  const zone = demand ? "demand" : "supply";
  const who = demand ? "buyers" : "sellers";
  const end = hhmm(e.t + 60 * (TF_MIN[tf] ?? 5));
  const beyond = demand ? "above" : "below";
  const edgeWord = demand ? "bottom" : "top";
  if (e.kind === "arm") {
    const mins = ARM_BARS * (TF_MIN[tf] ?? 5);
    return {
      title: `${demand ? "▲" : "▼"} Get ready · ${zone} zone · ${tf} · ${end}`,
      body: `NIFTY closed at ${fmt(e.close)}, inside a ${zone} zone (${edgeWord} ${fmt(e.edge)}) where ${who} stepped in before. ` +
        `Wait: a ${tf} close ${beyond} ${fmt(e.trigger)} would show ${who} defending it; a close ${demand ? "below" : "above"} ${fmt(e.edge)} means the zone failed. ` +
        `Watching for ${ARM_BARS} bars (${mins} min). Not a buy signal on its own.`,
    };
  }
  if (e.kind === "held") {
    return {
      title: `${demand ? "▲" : "▼"} ${demand ? "Demand" : "Supply"} zone held · ${tf} · ${end}`,
      body: `The ${tf} bar closed at ${fmt(e.close)}, ${beyond} ${fmt(e.trigger)}: ${who} defended the ${zone} zone (${edgeWord} ${fmt(e.edge)}). ` +
        `This confirms the watch level only; it is not a tested trade signal. Check the market context box before acting.`,
    };
  }
  return {
    title: `${demand ? "▼" : "▲"} ${demand ? "Demand" : "Supply"} zone broke · ${tf} · ${end}`,
    body: `The ${tf} bar closed at ${fmt(e.close)}, ${demand ? "below" : "above"} the zone ${edgeWord} ${fmt(e.edge)}: ${who} did not hold it. ` +
      `A broken ${zone} zone can turn into ${demand ? "resistance" : "support"} on the way back.`,
  };
}

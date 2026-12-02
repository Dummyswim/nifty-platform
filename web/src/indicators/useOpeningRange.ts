import { useMemo } from "react";
import type { Tf } from "../chart/geometry";
import type { El } from "../overlay/pick";
import { TF_SEC, visibleCount } from "../replay/logic";
import { type OHLC, openingRanges, orbEvents, orbText, to15 } from "./openingRange";
import { useBarAlerts } from "./useBarAlerts";

export const OR_TFS: Tf[] = ["1m", "3m", "5m", "15m"];

const line = (id: string, from: number, to: number, p: number, text: string): El => ({
  id, ver: 0, deleted: false, avail: from, kind: "line", t0: from, t1: to, p0: p, p1: p,
  style: { role: "warn", dashed: true, width: 1 }, text, meta: {},
});

/** Opening-range lines for the bars on screen, and breakout pop-ups (`alerts` = active pane, Live or replay
 *  playing). Only closed bars count: in Live the forming bar is left out. */
export function useOpeningRange(o: { on: boolean; alerts: boolean; bars: OHLC | null; tf: Tf; symbol: string; live: boolean; cursor: number | null }): El[] {
  const { on, alerts, bars, tf, symbol, live, cursor } = o;
  const sec = TF_SEC[tf];
  let n = bars ? visibleCount(bars.t, tf, live ? null : cursor) : 0;
  if (live && bars) while (n > 0 && bars.t[n - 1]! + sec > Date.now() / 1000) n--;
  const closed = useMemo(() => (on && bars && n ? { t: bars.t.slice(0, n), o: bars.o.slice(0, n), h: bars.h.slice(0, n), l: bars.l.slice(0, n), c: bars.c.slice(0, n) } : null), [on, bars, n]);
  const ranges = useMemo(() => (closed ? openingRanges(closed, sec) : []), [closed, sec]);
  const els = useMemo(() => ranges.flatMap((r) => [
    line(`or:hi:${r.day}`, r.from, r.to, r.hi, "OR high"), line(`or:lo:${r.day}`, r.from, r.to, r.lo, "OR low"),
  ]), [ranges]);
  const events = useMemo(() => {
    const b15 = closed ? to15(closed, sec) : null;
    return b15 ? orbEvents(b15, ranges).map((e) => ({ t: e.at, id: `orb:${symbol}:${e.t}:${e.side}`, rule: "orb" as const, level: e.skip ? "skip" : "breakout", ...orbText(e) })) : [];
  }, [closed, ranges, sec, symbol]);
  useBarAlerts(on && alerts && closed ? closed.t[closed.t.length - 1]! : null, events, live);
  return els;
}

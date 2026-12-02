import { useEffect, useMemo, useRef } from "react";
import type { PlotsOut } from "../api/schemas";
import { raise } from "../context/popups";
import type { Tf } from "../chart/geometry";
import { visibleCount } from "../replay/logic";
import { type Bars, zoneEvents, zoneText } from "./zoneWatch";

const istDay = (t: number) => Math.floor((t + 19800) / 86400);

/** Pop-ups for Balu Zone taps on one pane: only new events after the pane became active (the state on screen
 *  sets a silent baseline), reset when replay jumps back or a new session starts. */
export function useZoneAlerts(o: { on: boolean; bars: Bars | null; plots: PlotsOut | undefined; tf: Tf; symbol: string; live: boolean; cursor: number | null }) {
  const { on, bars, plots, tf, symbol, live, cursor } = o;
  const n = bars ? visibleCount(bars.t, tf, live ? null : cursor) : 0;
  const events = useMemo(() => {
    if (!on || !bars || !plots || !n) return [];
    const s = plots.series;
    return zoneEvents(bars, { t: plots.t, loc: s.loc_idx ?? [], demandBot: s.tap_demand_bot ?? [], supplyTop: s.tap_supply_top ?? [] }, n);
  }, [on, bars, plots, n]);
  // bars can arrive before the engine's outputs: only bars Balu has already processed count
  const lastPlot = plots?.t.length ? plots.t[plots.t.length - 1]! : null;
  const last = on && bars && n && lastPlot !== null ? Math.min(bars.t[n - 1]!, lastPlot) : null;
  const seen = useRef<number | null>(null);

  useEffect(() => {
    if (last === null) { seen.current = null; return; }
    const base = seen.current;
    seen.current = last;
    if (base === null || last <= base || istDay(last) !== istDay(base)) return; // silent baseline
    const fresh = events.filter((e) => e.t > base && e.t <= last).slice(-3);
    raise(fresh.map((e) => ({
      id: `${live ? "live" : "replay"}:zone:${symbol}:${tf}:${e.t}:${e.side}:${e.kind}`,
      rule: "zone" as const, level: e.kind, ...zoneText(e, tf), t: e.t, replay: !live,
    })));
  }, [last, events]); // eslint-disable-line react-hooks/exhaustive-deps -- only when the shown bars change
}

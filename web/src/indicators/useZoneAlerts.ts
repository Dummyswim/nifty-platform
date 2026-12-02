import { useMemo } from "react";
import type { PlotsOut } from "../api/schemas";
import type { Tf } from "../chart/geometry";
import { visibleCount } from "../replay/logic";
import { useBarAlerts } from "./useBarAlerts";
import { type Bars, zoneEvents, zoneText } from "./zoneWatch";

/** Pop-ups for Balu Zone taps on one pane (see `useBarAlerts` for the silent baseline). */
export function useZoneAlerts(o: { on: boolean; bars: Bars | null; plots: PlotsOut | undefined; tf: Tf; symbol: string; live: boolean; cursor: number | null }) {
  const { on, bars, plots, tf, symbol, live, cursor } = o;
  const n = bars ? visibleCount(bars.t, tf, live ? null : cursor) : 0;
  const alerts = useMemo(() => {
    if (!on || !bars || !plots || !n) return [];
    const s = plots.series;
    return zoneEvents(bars, { t: plots.t, loc: s.loc_idx ?? [], demandBot: s.tap_demand_bot ?? [], supplyTop: s.tap_supply_top ?? [] }, n)
      .map((e) => ({ t: e.t, id: `zone:${symbol}:${tf}:${e.t}:${e.side}:${e.kind}`, rule: "zone" as const, level: e.kind, ...zoneText(e, tf) }));
  }, [on, bars, plots, n, symbol, tf]);
  // bars can arrive before the engine's outputs: only bars Balu has already processed count
  const lastPlot = plots?.t.length ? plots.t[plots.t.length - 1]! : null;
  const last = on && bars && n && lastPlot !== null ? Math.min(bars.t[n - 1]!, lastPlot) : null;
  useBarAlerts(last, alerts, live);
}

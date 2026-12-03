import { useQuery } from "@tanstack/react-query";
import { useMemo } from "react";
import { api } from "../api/client";
import type { EventsOut, PlotsOut } from "../api/schemas";
import { visibleCount } from "../replay/logic";
import type { OHLC } from "./openingRange";
import { type Daily, type NvsSignal, nvsTrendEvents, nvsTrendText } from "./nvsTrend";
import { useBarAlerts } from "./useBarAlerts";

/** Pop-ups for NVS 5m signals judged by the 50-day trend (active 5m index pane, NVS on, Live or replay
 *  playing). Only bars NVS has processed and that are closed count (see `useBarAlerts`). */
export function useNvsTrendAlerts(o: { on: boolean; bars: OHLC | null; events: EventsOut | undefined; plots: PlotsOut | undefined; symbol: string; live: boolean; cursor: number | null }) {
  const { on, bars, events, plots, symbol, live, cursor } = o;
  const daily = useQuery({
    queryKey: ["daily-closes", symbol],
    queryFn: () => api<Daily>(`/daily-closes?symbol=${encodeURIComponent(symbol)}&days=120`),
    enabled: on, staleTime: 3_600_000,
  });
  let n = bars ? visibleCount(bars.t, "5m", live ? null : cursor) : 0;
  if (live && bars) while (n > 0 && bars.t[n - 1]! + 300 > Date.now() / 1000) n--;
  const alerts = useMemo(() => {
    if (!on || !bars || !events || !daily.data || !n) return [];
    const sig: NvsSignal[] = [];
    for (const e of events.events) {
      const side = e.payload?.side;
      if (!e.event_type.endsWith("signal") || e.confirmed_or_provisional !== "confirmed" || (side !== "BUY" && side !== "SELL")) continue;
      sig.push({ t: Date.parse(e.bar_start_utc) / 1000, side: side === "BUY" ? 1 : -1 });
    }
    const b = { t: bars.t.slice(0, n), o: bars.o.slice(0, n), h: bars.h.slice(0, n), l: bars.l.slice(0, n), c: bars.c.slice(0, n) };
    return nvsTrendEvents(sig, b, daily.data).map((e) => ({
      t: e.t, id: `nvs:${symbol}:${e.t}:${e.side}`, rule: "nvs" as const, level: e.with ? "with-trend" : "skip", ...nvsTrendText(e),
    }));
  }, [on, bars, events, daily.data, n, symbol]);
  const lastPlot = plots?.t.length ? plots.t[plots.t.length - 1]! : null;
  const last = on && bars && n && lastPlot !== null && daily.data ? Math.min(bars.t[n - 1]!, lastPlot) : null;
  useBarAlerts(last, alerts, live);
}

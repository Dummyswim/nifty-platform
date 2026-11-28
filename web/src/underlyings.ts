import { useQuery } from "@tanstack/react-query";
import { api } from "./api/client";
import type { UnderlyingOut } from "./api/schemas";
import type { PaneState } from "./chart/layout";

export type { UnderlyingOut };

/** Shown until `/underlyings` loads (same values as the backend registry's NIFTY). */
const NIFTY: UnderlyingOut = { name: "NIFTY", index_symbol: "NIFTY 50", prefs_key: "indicators", research_experiments: [10, 20], research_stop_pts: 12, engine_overrides: {} };
const FALLBACK = [NIFTY];

export function useUnderlyings(): UnderlyingOut[] {
  const q = useQuery({ queryKey: ["underlyings"], queryFn: () => api<UnderlyingOut[]>("/underlyings"), staleTime: Infinity });
  return q.data?.length ? q.data : FALLBACK;
}

/** The pane's explicit underlying, else the one whose index the instrument (resolved tradingsymbol, or the pane symbol
 *  as a bare name or `<source>:<EXCHANGE>:<name>` id) is, else the first (NIFTY). */
export function underlyingOf(pane: PaneState, list: UnderlyingOut[], tradingsymbol?: string): UnderlyingOut {
  const byName = list.find((u) => u.name === pane.underlying);
  if (byName) return byName;
  const bySymbol = tradingsymbol ? list.find((u) => u.index_symbol === tradingsymbol) : undefined;
  if (bySymbol) return bySymbol;
  return list.find((u) => pane.symbol === u.index_symbol || pane.symbol.endsWith(`:${u.index_symbol}`)) ?? list[0]!;
}

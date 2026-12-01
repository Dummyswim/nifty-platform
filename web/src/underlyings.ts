import { useQuery } from "@tanstack/react-query";
import { api } from "./api/client";
import type { UnderlyingOut } from "./api/schemas";
import type { PaneState } from "./chart/layout";

export type { UnderlyingOut };

/** Shown until `/underlyings` loads (same values as the backend registry's NIFTY). */
const NIFTY: UnderlyingOut = { name: "NIFTY", index_symbol: "NIFTY 50", prefs_key: "indicators", research_experiments: [10, 20], research_stop_pts: 12, engine_overrides: {} };
const FALLBACK = [NIFTY];

const useUnderlyingsQuery = () => useQuery({ queryKey: ["underlyings"], queryFn: () => api<UnderlyingOut[]>("/underlyings"), staleTime: Infinity });

export function useUnderlyings(): UnderlyingOut[] {
  const q = useUnderlyingsQuery();
  return q.data?.length ? q.data : FALLBACK;
}

/** `loaded` stays false while `/underlyings` loads or after it failed (`failed`): the FALLBACK is NIFTY, so
 *  per-underlying writes must wait. */
export function useUnderlyingsState(): { loaded: boolean; failed: boolean } {
  const q = useUnderlyingsQuery();
  return { loaded: q.isSuccess && !!q.data?.length, failed: q.isError };
}

/** Indicator prefs may be written only once the pane's underlying is known for sure: the registry has loaded, and
 *  the pane is an option (its underlying is stored on the pane) or its instrument resolved from `/instruments`
 *  (until then a SENSEX future would fall back to NIFTY). */
export function canWriteIndicators(underlyingsLoaded: boolean, isOption: boolean, instResolved: boolean): boolean {
  return underlyingsLoaded && (isOption || instResolved);
}

/** Shared with ChartPane's instrument: a derivative's `underlying` name (null for indices) and its tradingsymbol. */
export interface InstrumentRef { tradingsymbol?: string; underlying?: string | null }

/** An option pane's own underlying (set when the contract was picked); otherwise the instrument's underlying, else
 *  the one whose index the instrument (resolved tradingsymbol, or the pane symbol as a bare name or
 *  `<source>:<EXCHANGE>:<name>` id) is, else the first (NIFTY). Index/future panes ignore `pane.underlying`, so a
 *  stale value left by an earlier option contract never wins. */
export function underlyingOf(pane: PaneState, list: UnderlyingOut[], inst?: InstrumentRef): UnderlyingOut {
  const byPane = pane.kind === "option" ? list.find((u) => u.name === pane.underlying) : undefined;
  if (byPane) return byPane;
  const byInst = inst?.underlying ? list.find((u) => u.name === inst.underlying) : undefined;
  if (byInst) return byInst;
  const bySymbol = inst?.tradingsymbol ? list.find((u) => u.index_symbol === inst.tradingsymbol) : undefined;
  if (bySymbol) return bySymbol;
  return list.find((u) => pane.symbol === u.index_symbol || pane.symbol.endsWith(`:${u.index_symbol}`)) ?? list[0]!;
}

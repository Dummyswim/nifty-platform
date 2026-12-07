import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { api } from "../api/client";
import type { EventsOut, SuggestOut } from "../api/schemas";
import { MELT_TEXT, PREF, TIP, buyText, latestToday, meltLevel, signalsOf } from "./suggest";

/** Chart corner badge on the latest NVS / Balu signal of today (Live only: the price is today's quote). Stays
 *  until the next signal or ×. */
export function SuggestBadge({ on, underlying, nvs, balu, v3 }: { on: boolean; underlying: string; nvs: EventsOut | undefined; balu: EventsOut | undefined; v3?: EventsOut }) {
  const sig = useMemo(() => (on ? latestToday(signalsOf(nvs, balu, v3), Date.now() / 1000) : null), [on, nvs, balu, v3]);
  const [dismissed, setDismissed] = useState<string | null>(null);
  const show = !!sig && sig.id !== dismissed;
  const q = useQuery({
    queryKey: ["opt-suggest", underlying],
    queryFn: () => api<SuggestOut>(`/options/suggest?underlying=${encodeURIComponent(underlying)}`),
    enabled: show && sig?.noTrade === undefined, refetchInterval: 15_000,
  });
  if (!show || !sig) return null;
  if (sig.noTrade !== undefined)
    return (
      <div className="buy-hint" data-testid="buy-hint" data-side="none">
        <button className="ghost buy-hint-x" aria-label="Dismiss" title="Dismiss" onClick={() => setDismissed(sig.id)}>×</button>
        <div className="buy-hint-main">NO TRADE</div>
        <div className="buy-hint-melt" data-testid="buy-hint-reason">{sig.noTrade}</div>
      </div>
    );
  const text = buyText(sig.side, q.data);
  const melt = meltLevel(sig.side, q.data);
  return (
    <div className="buy-hint" data-testid="buy-hint" data-side={sig.side === 1 ? "long" : "short"} title={TIP}>
      <button className="ghost buy-hint-x" aria-label="Dismiss" title="Dismiss" onClick={() => setDismissed(sig.id)}>×</button>
      <div className="buy-hint-main">{text ?? (q.isLoading ? "Finding an option…" : `No ${sig.side === 1 ? "CE" : "PE"} to suggest yet`)}</div>
      {sig.detail && <div className="buy-hint-melt" data-testid="buy-hint-detail">{sig.detail}</div>}
      {text && melt && <div className={`buy-hint-melt ${melt}`} data-testid="buy-hint-melt">{MELT_TEXT}</div>}
    </div>
  );
}

/** Sidebar switch for the badge (on by default). */
export function SuggestToggle() {
  const qc = useQueryClient();
  const prefs = useQuery({ queryKey: ["prefs"], queryFn: () => api<Record<string, unknown>>("/prefs") });
  const save = useMutation({
    mutationFn: (value: boolean) => api(`/prefs/${PREF}`, { method: "PUT", body: { value } }),
    onMutate: async (value) => {
      await qc.cancelQueries({ queryKey: ["prefs"] });
      const prev = qc.getQueryData<Record<string, unknown>>(["prefs"]);
      qc.setQueryData(["prefs"], (old: Record<string, unknown> | undefined) => ({ ...(old ?? {}), [PREF]: value }));
      return { prev };
    },
    onError: (_e, _v, ctx) => qc.setQueryData(["prefs"], ctx?.prev),
    onSettled: () => qc.invalidateQueries({ queryKey: ["prefs"] }),
  });
  return (
    <label className="ctx-toggle" title="On an NVS or Balu signal (Live): shows which CE or PE to buy and about what it costs">
      <input type="checkbox" role="switch" data-testid="buy-hint-toggle" checked={prefs.data?.[PREF] !== false} onChange={(e) => save.mutate(e.target.checked)} aria-label="Toggle what to buy" />
      <span>What to buy on a signal</span>
    </label>
  );
}

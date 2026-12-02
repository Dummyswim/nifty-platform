import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api/client";

const PREF = "chart.show_or";

/** Sidebar switch: opening-range lines and the 15m breakout pop-ups (on by default). */
export function OpeningRangeToggle() {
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
    <label className="ctx-toggle" title="Lines at the 09:15-09:30 high and low; pop-up on a 15m close beyond them (1m-15m charts)">
      <input type="checkbox" role="switch" data-testid="or-toggle" checked={prefs.data?.[PREF] !== false} onChange={(e) => save.mutate(e.target.checked)} aria-label="Toggle opening range" />
      <span>Opening range + breakout</span>
    </label>
  );
}

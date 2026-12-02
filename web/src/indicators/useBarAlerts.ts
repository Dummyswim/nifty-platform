import { useEffect, useRef } from "react";
import { raise } from "../context/popups";
import type { Note } from "../context/notifications";

export interface BarAlert { t: number; id: string; rule: Note["rule"]; level: string; title: string; body: string }

const istDay = (t: number) => Math.floor((t + 19800) / 86400);

/** Raise pop-ups for alerts whose bar `t` is newer than the last bar already on screen. `last` = start of the
 *  newest closed bar (null = off): the first value is a silent baseline; going back in time or to a new
 *  session starts a new baseline, so replay jumps never replay a burst of old alerts. */
export function useBarAlerts(last: number | null, alerts: BarAlert[], live: boolean): void {
  const seen = useRef<number | null>(null);
  useEffect(() => {
    if (last === null) { seen.current = null; return; }
    const base = seen.current;
    seen.current = last;
    if (base === null || last <= base || istDay(last) !== istDay(base)) return;
    const fresh = alerts.filter((a) => a.t > base && a.t <= last).slice(-3);
    raise(fresh.map((a) => ({ ...a, id: `${live ? "live" : "replay"}:${a.id}`, replay: !live })));
  }, [last, alerts]); // eslint-disable-line react-hooks/exhaustive-deps -- only when the shown bars change
}

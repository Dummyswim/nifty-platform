import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import { api } from "../api/client";
import { useReplay } from "../replay/store";
import { step, type Track } from "./alerts";
import { flowAlert, leanStep } from "./flow";
import { useNotes } from "./notifications";
import { raise, usePopups } from "./popups";
import { contextDate } from "./pick";
import { bellStep, pickTrend, stateAlert, useMarketState, type BellSeen } from "./state";

interface Seen { state: Track | undefined; lean: Track | undefined; t: number; day: string }

const istDay = (t: number) => new Date((t + 19800) * 1000).toISOString().slice(0, 10);

/** App-wide alerts for NIFTY (Live, or replay while playing): a pop-up when the confirmed price-first
 * state changes (C23), a bell-only note when a raw state has lasted BELL_MIN minutes, and a pop-up
 * when the writers' lean changes, at most one per 30 minutes (pref context.flow_popups, default on). */
export function ContextAlerts({ live, nifty }: { live: boolean; nifty: boolean }) {
  const cursor = useReplay((r) => r.cursor);
  const playing = useReplay((r) => r.playing);
  const prefs = useQuery({ queryKey: ["prefs"], queryFn: () => api<Record<string, unknown>>("/prefs") });
  const active = nifty && (live || playing) && prefs.data?.["context.show"] !== false;
  const flowPops = prefs.data?.["context.flow_popups"] !== false;
  const date = live ? undefined : contextDate(false, cursor, null);
  const mstate = useMarketState(live, date, active);
  const series = mstate.data?.series ?? [];
  const windowMin = mstate.data?.flow.window ?? 30;
  const ts = active ? (live ? (series[series.length - 1] ?? null) : pickTrend(series, cursor)) : null;

  const seen = useRef<Seen | undefined>(undefined);
  const bell = useRef<BellSeen | undefined>(undefined);

  // paused, seeking or browsing History: the next play / Live starts from a fresh silent baseline
  useEffect(() => { if (!active) { seen.current = undefined; bell.current = undefined; } }, [active]);

  useEffect(() => {
    if (!ts) return;
    const prev = seen.current;
    if (prev && ts.t === prev.t) return;
    const day = istDay(ts.t);
    const mode = live ? "live" : "replay";
    // a replay jump back or a new session starts a fresh silent baseline: no burst of stale pop-ups
    const base = prev && ts.t > prev.t && day === prev.day ? prev : undefined;
    const st = step(base?.state, ts.state, ts.t);
    const lean = leanStep(base?.lean, ts.writers, ts.t, windowMin);
    seen.current = { state: st.track, lean: lean.track, t: ts.t, day };
    // a replayed minute replaces its earlier copy in the notification drawer
    if (st.fire) raise([{ id: `${mode}:state:${ts.t}`, rule: "state", level: ts.state, ...stateAlert(ts, ts.state), t: ts.t, replay: !live }]);
    if (lean.fire && flowPops && ts.writers) raise([{ id: `${mode}:flow:${ts.t}`, rule: "flow", level: String(ts.writers.recent.lean), ...flowAlert(ts.writers, ts.t), t: ts.t, replay: !live }]);
    const b = bellStep(bell.current, ts);
    bell.current = b.next;
    if (b.log) useNotes.getState().add({ id: `${mode}:state-raw:${ts.t}`, rule: "state", level: `forming:${ts.raw_state}`, ...stateAlert(ts, ts.raw_state, true), t: ts.t, replay: !live });
  }, [ts?.t]); // eslint-disable-line react-hooks/exhaustive-deps -- once per new state minute

  return null;
}

/** The app-wide pop-up stack (market context and zone watch). */
export function PopupStack() {
  const { items: alerts, close } = usePopups();
  if (!alerts.length) return null;
  return (
    <div className="ctx-alerts" data-testid="ctx-alerts" role="status" aria-live="polite">
      {alerts.map((a) => (
        <div key={a.id} className="ctx-alert" data-testid="ctx-alert" data-rule={a.rule} data-level={a.level}>
          <div className="ctx-alert-head">
            <strong>{a.title}</strong>
            <button className="ghost" aria-label="Close alert" title="Close" onClick={() => close(a.id)}>✕</button>
          </div>
          <div>{a.body}</div>
        </div>
      ))}
    </div>
  );
}

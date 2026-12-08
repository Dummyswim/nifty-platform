import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import { api } from "../api/client";
import type { ContextOut } from "../api/schemas";
import { useReplay } from "../replay/store";
import { alertText, ruleLevel, step, type Track } from "./alerts";
import { useNotes } from "./notifications";
import { raise, usePopups } from "./popups";
import { contextDate, pickState } from "./pick";
import { bellStep, pickTrend, stateAlert, useMarketState, type BellSeen } from "./state";
import { useMarketContext, type ContextWriting } from "./useMarketContext";

interface Seen { track: Track | undefined; t: number; day: string }

const istDay = (t: number) => new Date((t + 19800) * 1000).toISOString().slice(0, 10);
const wMinOf = (rule: ContextWriting, d?: ContextOut) => (d?.params.w_min as number | undefined) ?? (rule === "iv" ? 0.5 : 0.25);

/** App-wide alerts for NIFTY (Live, or replay while playing): a pop-up when the confirmed price-first
 * state changes (C23), a bell-only note when a raw state has lasted BELL_MIN minutes, and the older
 * per-rule level pop-ups only when pref `context.rule_popups` is on (default off). */
export function ContextAlerts({ live, nifty }: { live: boolean; nifty: boolean }) {
  const cursor = useReplay((r) => r.cursor);
  const playing = useReplay((r) => r.playing);
  const prefs = useQuery({ queryKey: ["prefs"], queryFn: () => api<Record<string, unknown>>("/prefs") });
  const active = nifty && (live || playing);
  const on = { iv: prefs.data?.["context.show_iv"] !== false, oi: prefs.data?.["context.show_oi"] !== false };
  const rulePops = prefs.data?.["context.rule_popups"] === true;
  const date = live ? undefined : contextDate(false, cursor, null);
  const ctx = {
    iv: useMarketContext("NIFTY", live, date, "iv", active && on.iv && rulePops),
    oi: useMarketContext("NIFTY", live, date, "oi", active && on.oi && rulePops),
  };
  const enabled = (["iv", "oi"] as const).filter((r) => on[r]);
  const mstate = useMarketState(live, date, [...enabled], active);
  const series = mstate.data?.series ?? [];
  const ts = active ? (live ? (series[series.length - 1] ?? null) : pickTrend(series, cursor)) : null;
  const pickNow = (rule: ContextWriting) => {
    const series = ctx[rule].data?.series ?? [];
    return live ? (series[series.length - 1] ?? null) : pickState(series, cursor);
  };
  const states = { iv: active && on.iv && rulePops ? pickNow("iv") : null, oi: active && on.oi && rulePops ? pickNow("oi") : null };

  const seen = useRef<Partial<Record<ContextWriting, Seen>>>({});
  const stateSeen = useRef<Seen | undefined>(undefined);
  const bell = useRef<BellSeen | undefined>(undefined);

  // paused, seeking or browsing History: the next play / Live starts from a fresh silent baseline
  useEffect(() => { if (!active) { seen.current = {}; stateSeen.current = undefined; bell.current = undefined; } }, [active]);

  useEffect(() => {
    if (!ts) return;
    const prev = stateSeen.current;
    if (prev && ts.t === prev.t) return;
    const day = istDay(ts.t);
    const mode = live ? "live" : "replay";
    const base = prev && ts.t > prev.t && day === prev.day ? prev.track : undefined;
    const { track, fire } = step(base, ts.state, ts.t);
    stateSeen.current = { track, t: ts.t, day };
    if (fire) raise([{ id: `${mode}:state:${ts.t}`, rule: "state", level: ts.state, ...stateAlert(ts, ts.state), t: ts.t, replay: !live }]);
    const b = bellStep(bell.current, ts);
    bell.current = b.next;
    if (b.log) useNotes.getState().add({ id: `${mode}:state-raw:${ts.t}`, rule: "state", level: `forming:${ts.raw_state}`, ...stateAlert(ts, ts.raw_state, true), t: ts.t, replay: !live });
  }, [ts?.t]); // eslint-disable-line react-hooks/exhaustive-deps -- once per new state minute

  useEffect(() => {
    const fresh: Parameters<typeof raise>[0] = [];
    for (const rule of ["iv", "oi"] as const) {
      const s = states[rule];
      if (!s) continue;
      const prev = seen.current[rule];
      if (prev && s.t === prev.t) continue;
      const day = istDay(s.t);
      // a replay jump back or a new session starts a fresh silent baseline: no burst of stale pop-ups
      const base = prev && s.t > prev.t && day === prev.day ? prev.track : undefined;
      const wMin = wMinOf(rule, ctx[rule].data);
      const lv = ruleLevel(s, wMin);
      const { track, fire } = step(base, `${lv.level}:${lv.dir}`, s.t);
      seen.current[rule] = { track, t: s.t, day };
      // a replayed minute replaces its earlier copy in the notification drawer
      if (fire) fresh.push({ id: `${live ? "live" : "replay"}:${rule}:${s.t}`, rule, level: lv.level, ...alertText(rule, s, wMin, lv), t: s.t, replay: !live });
    }
    raise(fresh);
  }, [states.iv, states.oi]); // eslint-disable-line react-hooks/exhaustive-deps -- only when a shown state changes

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

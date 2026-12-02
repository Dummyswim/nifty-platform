import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { api } from "../api/client";
import type { ContextOut } from "../api/schemas";
import { useReplay } from "../replay/store";
import { alertText, ruleLevel, step, type Level, type Track } from "./alerts";
import { chime } from "./chime";
import { useNotes } from "./notifications";
import { contextDate, pickState } from "./pick";
import { useMarketContext, type ContextWriting } from "./useMarketContext";

interface Alert { id: number; rule: ContextWriting; level: Level; title: string; body: string }
interface Seen { track: Track | undefined; t: number; day: string }

const MAX = 3;
const LIFE_MS = 60_000;
const istDay = (t: number) => new Date((t + 19800) * 1000).toISOString().slice(0, 10);
const wMinOf = (rule: ContextWriting, d?: ContextOut) => (d?.params.w_min as number | undefined) ?? (rule === "iv" ? 0.5 : 0.25);

/** One app-wide top-right stack of pop-ups, one per change of a NIFTY rule's plain level (Live, or replay while playing). */
export function ContextAlerts({ live, nifty }: { live: boolean; nifty: boolean }) {
  const cursor = useReplay((r) => r.cursor);
  const playing = useReplay((r) => r.playing);
  const prefs = useQuery({ queryKey: ["prefs"], queryFn: () => api<Record<string, unknown>>("/prefs") });
  const active = nifty && (live || playing);
  const on = { iv: prefs.data?.["context.show_iv"] !== false, oi: prefs.data?.["context.show_oi"] !== false };
  const date = live ? undefined : contextDate(false, cursor, null);
  const ctx = {
    iv: useMarketContext("NIFTY", live, date, "iv", active && on.iv),
    oi: useMarketContext("NIFTY", live, date, "oi", active && on.oi),
  };
  const pickNow = (rule: ContextWriting) => {
    const series = ctx[rule].data?.series ?? [];
    return live ? (series[series.length - 1] ?? null) : pickState(series, cursor);
  };
  const states = { iv: active && on.iv ? pickNow("iv") : null, oi: active && on.oi ? pickNow("oi") : null };

  const seen = useRef<Partial<Record<ContextWriting, Seen>>>({});
  const nextId = useRef(0);
  const timers = useRef(new Map<number, ReturnType<typeof setTimeout>>());
  const [alerts, setAlerts] = useState<Alert[]>([]);

  const close = (id: number) => {
    clearTimeout(timers.current.get(id));
    timers.current.delete(id);
    setAlerts((a) => a.filter((x) => x.id !== id));
  };

  // paused, seeking or browsing History: the next play / Live starts from a fresh silent baseline
  useEffect(() => { if (!active) seen.current = {}; }, [active]);

  useEffect(() => {
    const fresh: Alert[] = [];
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
      if (fire) {
        const text = alertText(rule, s, wMin, lv);
        fresh.push({ id: ++nextId.current, rule, level: lv.level, ...text });
        // kept for the notification drawer after the pop-up closes; a replayed minute replaces its earlier copy
        useNotes.getState().add({ id: `${live ? "live" : "replay"}:${rule}:${s.t}`, rule, level: lv.level, ...text, t: s.t, replay: !live });
      }
    }
    if (!fresh.length) return;
    chime();
    for (const a of fresh) timers.current.set(a.id, setTimeout(() => close(a.id), LIFE_MS));
    setAlerts((prev) => [...fresh, ...prev].slice(0, MAX));
  }, [states.iv, states.oi]); // eslint-disable-line react-hooks/exhaustive-deps -- only when a shown state changes

  // clear timers of alerts trimmed off the stack (the updater above stays pure)
  useEffect(() => {
    const live = new Set(alerts.map((a) => a.id));
    for (const [id, h] of timers.current) if (!live.has(id)) { clearTimeout(h); timers.current.delete(id); }
  }, [alerts]);

  useEffect(() => {
    const t = timers.current;
    return () => { t.forEach(clearTimeout); t.clear(); };
  }, []);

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

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState, type KeyboardEvent } from "react";
import { api } from "../api/client";
import type { ContextOut, StateSeriesOut } from "../api/schemas";
import { builtLine, strikeRows, todayLine, writersLine, WRITERS_HELP, type StrikeCell } from "./flow";
import { collapsedLine, hhmm, moveLine, vixLine, wallsLine } from "./format";
import { boxView } from "./pick";
import { pickTrend, priceLine, STATE_LABEL, stateLine } from "./state";

// open / closed flags are a per-viewer convenience: storage may be missing or throw (private mode, blocked site data)
const boxKey = (pane: number) => `ctx-collapsed:${pane}`;
const strikesKey = (pane: number) => `ctx-strikes:${pane}`;
function readFlag(key: string): boolean {
  try { return localStorage.getItem(key) === "1"; } catch { return false; }
}
function writeFlag(key: string, on: boolean) {
  try { if (on) localStorage.setItem(key, "1"); else localStorage.removeItem(key); } catch { /* convenience only */ }
}

// flags of the writing scores, which the box no longer shows
const SCORE_FLAGS = ["writing since first tick", "filter and raw OI disagree"];
const leanAttr = (lean: number) => (lean > 0 ? "up" : lean < 0 ? "down" : "flat");
const onKey = (fn: () => void) => (e: KeyboardEvent) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); fn(); } };
const Cell = ({ c }: { c: StrikeCell }) => <td data-dir={c.dir}>{c.text}</td>;

/** One box: the price-first state (C23) on top; the writer flows beside it (they never change the
 * state); then VIX and ATM IV, the day's move and the OI walls from the context series. */
export function ContextBox({ paneIndex, ctx, cursor, trend }: { paneIndex: number; ctx: { data?: ContextOut; error?: unknown }; cursor: number | null; trend?: { data?: StateSeriesOut; error?: unknown } }) {
  const [collapsed, setCollapsed] = useState(() => readFlag(boxKey(paneIndex)));
  const [strikes, setStrikes] = useState(() => readFlag(strikesKey(paneIndex)));
  const ts = trend?.data && !trend.error ? pickTrend(trend.data.series, cursor) : null;
  const w = ts?.writers ?? null;
  const flows = w && !w.na_reason ? w : null;
  const view = boxView(ctx.data, cursor, ctx.error);
  const s = view.state;
  const na = !s || !!s.na_reason;
  const flags = [...view.flags.filter((f) => !SCORE_FLAGS.includes(f)), ...(flows?.edge ? ["writer flows stop at the last recorded strike"] : [])];
  // strike levels sit with the writer lines; VIX / IV and the day's move follow
  const rows = s ? [wallsLine(s.call_wall, s.put_wall), view.note ? null : vixLine(s), moveLine(s)].filter((r): r is string => !!r) : [];
  const today = w ? todayLine(w, ts?.fut_build) : null;
  const built = flows ? builtLine(flows) : null;
  const toggle = () => { setCollapsed(!collapsed); writeFlag(boxKey(paneIndex), !collapsed); };
  const toggleStrikes = () => { setStrikes(!strikes); writeFlag(strikesKey(paneIndex), !strikes); };
  const at = ts?.t ?? s?.t;
  return (
    <div className="context-box" data-testid="context-box" data-na={na ? "1" : undefined} data-collapsed={collapsed ? "1" : undefined} data-state={ts?.state} data-lean={flows ? leanAttr(flows.recent.lean) : undefined}>
      <div className="ctx-head" data-testid="ctx-head" role="button" tabIndex={0} title={collapsed ? "Expand" : "Collapse"} onClick={toggle} onKeyDown={onKey(toggle)}>
        {collapsed
          ? `${ts ? `${STATE_LABEL[ts.state] ?? ts.state} · ` : ""}${collapsedLine(flows ? flows.recent.lean : null, s?.room_left_pts, s?.late)}`
          : `Market context${at != null ? ` ${hhmm(at)}` : ""}`}
      </div>
      {!collapsed && (
        <>
          {ts && (
            <>
              <div className="ctx-state" data-testid="ctx-state" data-state={ts.state} data-raw={ts.raw_state}>{stateLine(ts)}</div>
              <div data-testid="ctx-price">{priceLine(ts)}</div>
              {ts.watch.map((x) => <div key={x} className="ctx-watch" data-testid="ctx-watch">Watch: {x}</div>)}
            </>
          )}
          {w && <div className="ctx-writers" data-testid="ctx-writers" title={WRITERS_HELP} data-lean={flows ? leanAttr(flows.recent.lean) : undefined} data-vs={flows?.vs_price ?? undefined}>{writersLine(w)}</div>}
          {today && <div className="ctx-writers" data-testid="ctx-today" title={WRITERS_HELP} data-lean={leanAttr(w!.day.lean)}>{today}</div>}
          {built && <div data-testid="ctx-built" title="Per side, the out-of-the-money strike with the most open interest added since the open">{built}</div>}
          {view.note && <div className="ctx-na">{view.note}</div>}
          {rows.map((r) => <div key={r}>{r}</div>)}
          {flows && ts && flows.levels.length > 0 && (
            <>
              <div className="ctx-strikes-head" data-testid="ctx-strikes-head" data-open={strikes ? "1" : undefined} role="button" tabIndex={0} title={strikes ? "Hide strikes" : "Show OI change per strike"} onClick={toggleStrikes} onKeyDown={onKey(toggleStrikes)}>Strikes</div>
              {strikes && (
                <table className="ctx-strikes" data-testid="ctx-strikes">
                  <thead><tr><th>CE {flows.recent_min}m</th><th>CE today</th><th>Strike</th><th>PE today</th><th>PE {flows.recent_min}m</th></tr></thead>
                  <tbody>
                    {strikeRows(flows, ts.spot).map((r) => (
                      <tr key={r.strike} data-atm={r.atm ? "1" : undefined}><Cell c={r.ceRecent} /><Cell c={r.ceDay} /><td className="k">{r.strike}</td><Cell c={r.peDay} /><Cell c={r.peRecent} /></tr>
                    ))}
                  </tbody>
                </table>
              )}
            </>
          )}
          {flags.length > 0 && <div className="ctx-flags">{flags.join(" · ")}</div>}
        </>
      )}
    </div>
  );
}

/** Sidebar switch for the box, its option-pane line and its pop-ups (pref context.show, default on). */
export function ContextToggle() {
  return <PrefToggle pref="context.show" defaultOn label="Market context" aria="Toggle market context" />;
}

/** Sidebar switch for the writer-lean pop-ups (pref context.flow_popups, default on). */
export function WriterPopupsToggle() {
  return <PrefToggle pref="context.flow_popups" defaultOn label="Market context: writer pop-ups" aria="Toggle writer pop-ups" />;
}

/** One boolean pref as a switch; `defaultOn` = value while the pref is unset. */
function PrefToggle({ pref, defaultOn, label, aria }: { pref: string; defaultOn: boolean; label: string; aria: string }) {
  const qc = useQueryClient();
  const prefs = useQuery({ queryKey: ["prefs"], queryFn: () => api<Record<string, unknown>>("/prefs") });
  const save = useMutation({
    mutationFn: (value: boolean) => api(`/prefs/${pref}`, { method: "PUT", body: { value } }),
    // saves of one pref run in click order: a quick off-on must not land as off
    scope: { id: `pref:${pref}` },
    // cancel an in-flight prefs refetch so it cannot overwrite the optimistic value
    onMutate: async (value) => {
      await qc.cancelQueries({ queryKey: ["prefs"] });
      const prev = qc.getQueryData<Record<string, unknown>>(["prefs"]);
      qc.setQueryData(["prefs"], (old: Record<string, unknown> | undefined) => ({ ...(old ?? {}), [pref]: value }));
      return { prev };
    },
    onError: (_e, _v, ctx) => qc.setQueryData(["prefs"], ctx?.prev),
    onSettled: () => qc.invalidateQueries({ queryKey: ["prefs"] }),
  });
  return (
    <label className="ctx-toggle">
      <input type="checkbox" role="switch" checked={defaultOn ? prefs.data?.[pref] !== false : prefs.data?.[pref] === true} onChange={(e) => save.mutate(e.target.checked)} aria-label={aria} />
      <span>{label}</span>
    </label>
  );
}

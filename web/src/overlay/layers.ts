import type { components } from "../api/types";
import { roleColor } from "./pick";

type Plots = components["schemas"]["PlotsOut"];
type Engine = components["schemas"]["EngineOut"];

export interface PlotLayer {
  key: string;
  name: string;
  kind: "line" | "step" | "hist" | "area";
  color: string;
  pane: "overlay" | "own";
  t: number[]; // engine bar start
  v: (number | null)[];
  barSec: number; // engine timeframe seconds: a point is known once its bar closed
  /** break the drawn line where a new session changes the value (step plots, session VWAP) */
  sessionBreak: boolean;
}

const THIN = new Set(["buy_near", "buy_far", "sell_near", "sell_far"]);

/** plots + engine PlotSpecs -> drawable layers. `ui` colour overrides are `color_<role>` keys. */
export function plotLayers(engine: Engine, plots: Plots, barSec: number, ui: Record<string, unknown>, params: Record<string, unknown> = {}): PlotLayer[] {
  const overrides: Record<string, string> = {};
  for (const [k, v] of Object.entries(ui)) if (k.startsWith("color_") && typeof v === "string") overrides[k.slice(6)] = v;
  return (engine.plots ?? [])
    // "hidden" = data-window only; "color" plots recolour the candles (`barColors`), not drawn as series
    .filter((s) => plots.series[s.name] && s.role !== "hidden" && s.kind !== "color")
    .map((s) => ({
      key: `${engine.id}:${s.name}`,
      name: s.name,
      kind: s.kind as PlotLayer["kind"],
      color: roleColor(s.role, overrides) + (THIN.has(s.name) ? "33" : ""), // zone edges: Pine transparency 80
      pane: s.pane,
      t: plots.t,
      v: plots.series[s.name]!,
      barSec,
      // fut_vwap's MVWAP restarts each session unless `mvwap_reset` is "continuous"
      sessionBreak: s.kind === "step" || s.role === "vwap" || (engine.id === "pine.fut_vwap" && s.name === "mvwap" && params.mvwap_reset !== "continuous"),
    }));
}

/** Default candle colours of `pine.flow_candles` codes (C21): 1 strong buying (blue), 2 strong selling
 *  (magenta: black was invisible on a dark chart), 3 operator / absorption (yellow), 4 exhaustion (parrot
 *  green). The engine's `ui.color_*` settings override them. */
export const FLOW_COLORS: Record<number, string> = { 1: "#2962ff", 2: "#e040fb", 3: "#ffd600", 4: "#76ff03" };
const FLOW_UI_KEYS: Record<number, string> = { 1: "color_strong_buy", 2: "color_strong_sell", 3: "color_operator", 4: "color_exhaustion" };

/** Code -> colour with the engine's display settings applied. */
export function flowPalette(ui: Record<string, unknown> = {}): Record<number, string> {
  const out: Record<number, string> = { ...FLOW_COLORS };
  for (const [code, key] of Object.entries(FLOW_UI_KEYS)) {
    const v = ui[key];
    if (typeof v === "string" && /^#[0-9a-fA-F]{6}$/.test(v)) out[Number(code)] = v;
  }
  return out;
}

/** Per-bar candle colours (bar start -> colour) from an engine's "color" plots; null codes = normal candle. */
export function barColors(engine: Engine, plots: Plots, ui: Record<string, unknown> = {}): Map<number, string> {
  const pal = flowPalette(ui);
  const out = new Map<number, string>();
  for (const s of engine.plots ?? []) {
    const v = s.kind === "color" ? plots.series[s.name] : undefined;
    if (!v) continue;
    plots.t.forEach((t, i) => {
      const c = v[i];
      const col = c === null || c === undefined ? undefined : pal[c];
      if (col) out.set(t, col);
    });
  }
  return out;
}

/** Layers with the forming bar's live value appended (only past the last finished point, so the
 *  stored value wins once the bar has closed and the plots were refetched). */
export function withForming(layers: PlotLayer[], forming: { t: number; byEngine: Record<string, Record<string, number | null>> } | null): PlotLayer[] {
  if (!forming) return layers;
  return layers.map((l) => {
    const eid = l.key.slice(0, l.key.lastIndexOf(":"));
    const v = forming.byEngine[eid]?.[l.name];
    const last = l.t.length ? l.t[l.t.length - 1]! : -Infinity;
    if (v === undefined || forming.t <= last) return l;
    return { ...l, t: [...l.t, forming.t], v: [...l.v, v] };
  });
}

/** Points known at the cursor (bar closed) as lightweight-charts data; null values are gaps. */
export function revealPlot(l: PlotLayer, cursor: number | null): { time: number; value?: number }[] {
  const out: { time: number; value?: number }[] = [];
  for (let i = 0; i < l.t.length; i++) {
    if (cursor !== null && l.t[i]! + l.barSec > cursor) break;
    const v = l.v[i];
    out.push(v === null || v === undefined ? { time: l.t[i]! } : { time: l.t[i]!, value: v });
  }
  return out;
}

/** Time gap (s) between two points that marks a new session for `sessionBreak` layers: longer than
 *  any intraday gap; undefined (never break) for daily and longer bars. */
export function sessionGapSec(barSec: number): number | undefined {
  return barSec >= 86400 ? undefined : Math.max(4 * 3600, 2 * barSec);
}

/** Contiguous runs of valued points. Step lines are drawn one series per run: lightweight-charts
 *  connects a stepped line across gaps, while a trade's stop/target must stop with the trade.
 *  `gapSec`: also break where two points are further apart (a new session) and the value changes,
 *  so a session-reset line (VWAP, daily pivot) gets no joiner from the previous session; a value
 *  that carries over (weekly pivot) stays one line. */
export function splitRuns(points: { time: number; value?: number }[], gapSec?: number): { time: number; value: number }[][] {
  const runs: { time: number; value: number }[][] = [];
  let cur: { time: number; value: number }[] = [];
  for (const p of points) {
    if (p.value === undefined) {
      if (cur.length) runs.push(cur);
      cur = [];
      continue;
    }
    const last = cur[cur.length - 1];
    if (last && gapSec !== undefined && p.time - last.time > gapSec && p.value !== last.value) {
      runs.push(cur);
      cur = [];
    }
    cur.push({ time: p.time, value: p.value });
  }
  if (cur.length) runs.push(cur);
  return runs;
}

/** Pine `fill(a, b)` pairs drawn as shaded bands between two plots of the same engine. */
const FILL_PAIRS: [string, string][] = [["buy_near", "buy_far"], ["sell_near", "sell_far"]];

export interface BandFill {
  key: string;
  color: string; // with alpha
  pts: { time: number; hi: number; lo: number }[][]; // contiguous runs
}

/** Shaded bands for every FILL_PAIRS pair present in `layers` (both edges visible), revealed up to
 *  the cursor and only on candle times (`have`), split where either edge has no value. Pine
 *  transparency 92 => alpha 0x14. */
export function bandFills(layers: PlotLayer[], cursor: number | null, have: Set<number>): BandFill[] {
  const byKey = new Map(layers.map((l) => [l.key, l]));
  const out: BandFill[] = [];
  for (const l of layers) {
    for (const [a, b] of FILL_PAIRS) {
      if (l.name !== a) continue;
      const other = byKey.get(l.key.slice(0, -a.length) + b);
      if (!other) continue;
      const pa = revealPlot(l, cursor);
      const pb = revealPlot(other, cursor);
      const runs: BandFill["pts"] = [];
      let cur: BandFill["pts"][number] = [];
      for (let i = 0; i < Math.min(pa.length, pb.length); i++) {
        const x = pa[i]!, y = pb[i]!;
        if (!have.has(x.time)) continue;
        if (x.value === undefined || y.value === undefined) {
          if (cur.length) runs.push(cur);
          cur = [];
        } else cur.push({ time: x.time, hi: Math.max(x.value, y.value), lo: Math.min(x.value, y.value) });
      }
      if (cur.length) runs.push(cur);
      out.push({ key: `${l.key}~${b}`, color: l.color.slice(0, 7) + "14", pts: runs });
    }
  }
  return out;
}

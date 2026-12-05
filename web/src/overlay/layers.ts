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
}

const THIN = new Set(["buy_near", "buy_far", "sell_near", "sell_far"]);

/** plots + engine PlotSpecs -> drawable layers. `ui` colour overrides are `color_<role>` keys. */
export function plotLayers(engine: Engine, plots: Plots, barSec: number, ui: Record<string, unknown>): PlotLayer[] {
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
    }));
}

/** Candle colours of `pine.flow_candles` codes (C21): 1 blue major buying, 2 black major selling,
 *  3 yellow operator / absorption, 4 parrot green exhaustion. */
export const FLOW_COLORS: Record<number, string> = { 1: "#2962ff", 2: "#000000", 3: "#ffd600", 4: "#76ff03" };

/** Per-bar candle colours (bar start -> colour) from an engine's "color" plots; null codes = normal candle. */
export function barColors(engine: Engine, plots: Plots): Map<number, string> {
  const out = new Map<number, string>();
  for (const s of engine.plots ?? []) {
    const v = s.kind === "color" ? plots.series[s.name] : undefined;
    if (!v) continue;
    plots.t.forEach((t, i) => {
      const c = v[i];
      const col = c === null || c === undefined ? undefined : FLOW_COLORS[c];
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

/** Contiguous runs of valued points. Step lines are drawn one series per run: lightweight-charts
 *  connects a stepped line across gaps, while a trade's stop/target must stop with the trade. */
export function splitRuns(points: { time: number; value?: number }[]): { time: number; value: number }[][] {
  const runs: { time: number; value: number }[][] = [];
  let cur: { time: number; value: number }[] = [];
  for (const p of points) {
    if (p.value === undefined) {
      if (cur.length) runs.push(cur);
      cur = [];
    } else cur.push({ time: p.time, value: p.value });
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

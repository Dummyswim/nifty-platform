import { describe, expect, it, test } from "vitest";
import { FLOW_COLORS, type PlotLayer, bandFills, barColors, plotLayers, revealPlot, sessionGapSec, splitRuns } from "./layers";

const layer: PlotLayer = { key: "e:x", name: "x", kind: "step", color: "#fff", pane: "overlay", t: [0, 300, 600, 900, 1200], v: [null, 5, 6, null, 7], barSec: 300, sessionBreak: true };

test("plot points are known once their bar closed; nulls are gaps", () => {
  expect(revealPlot(layer, null)).toHaveLength(5);
  expect(revealPlot(layer, 600).map((p) => p.time)).toEqual([0, 300]); // bar 600 closes at 900
  expect(revealPlot(layer, 900).find((p) => p.time === 600)).toEqual({ time: 600, value: 6 });
});

test("step plots split into one run per trade", () => {
  expect(splitRuns(revealPlot(layer, null))).toEqual([
    [{ time: 300, value: 5 }, { time: 600, value: 6 }],
    [{ time: 1200, value: 7 }],
  ]);
  expect(splitRuns([])).toEqual([]);
});

test("session-reset lines break at the overnight gap, carried-over values do not", () => {
  const day = 86400, gap = sessionGapSec(300)!;
  const pts = [{ time: 0, value: 10 }, { time: 300, value: 11 }, { time: day, value: 20 }, { time: day + 300, value: 21 }, { time: 2 * day, value: 21 }];
  expect(splitRuns(pts, gap).map((r) => r.map((p) => p.time))).toEqual([[0, 300], [day, day + 300, 2 * day]]);
  expect(splitRuns(pts)).toHaveLength(1); // no gap rule: one run, as before
  expect(splitRuns([{ time: 0, value: 1 }, { time: 300, value: 2 }], gap)).toHaveLength(1); // intraday change: joined
  expect(sessionGapSec(86400)).toBeUndefined();
  expect(sessionGapSec(3600)).toBe(4 * 3600);
});

test("step plots and VWAP lines are marked for session breaks", () => {
  const engine = { id: "e", plots: [{ name: "vwap", kind: "line", role: "vwap", pane: "overlay" }, { name: "ema", kind: "line", role: "ema_fast", pane: "overlay" }, { name: "piv", kind: "step", role: "info", pane: "overlay" }] } as unknown as Parameters<typeof plotLayers>[0];
  const plots = { run_id: "r", timeframe: "5m", t: [0], series: { vwap: [1], ema: [2], piv: [3] }, panel: null } as unknown as Parameters<typeof plotLayers>[1];
  expect(plotLayers(engine, plots, 300, {}).map((l) => [l.name, l.sessionBreak])).toEqual([["vwap", true], ["ema", false], ["piv", true]]);
});

test("fut_vwap MVWAP breaks at sessions unless continuous", () => {
  const engine = { id: "pine.fut_vwap", plots: [{ name: "mvwap", kind: "line", role: "info", pane: "overlay" }] } as unknown as Parameters<typeof plotLayers>[0];
  const plots = { run_id: "r", timeframe: "5m", t: [0], series: { mvwap: [1] }, panel: null } as unknown as Parameters<typeof plotLayers>[1];
  expect(plotLayers(engine, plots, 300, {}, {})[0]!.sessionBreak).toBe(true); // default: session
  expect(plotLayers(engine, plots, 300, {}, { mvwap_reset: "session" })[0]!.sessionBreak).toBe(true);
  expect(plotLayers(engine, plots, 300, {}, { mvwap_reset: "continuous" })[0]!.sessionBreak).toBe(false);
});

test("hidden plots are not drawn", () => {
  const engine = { id: "e", plots: [{ name: "a", kind: "line", role: "neutral", pane: "overlay" }, { name: "b", kind: "line", role: "hidden", pane: "own" }] } as unknown as Parameters<typeof plotLayers>[0];
  const plots = { run_id: "r", timeframe: "5m", t: [0], series: { a: [1], b: [2] }, panel: null } as unknown as Parameters<typeof plotLayers>[1];
  expect(plotLayers(engine, plots, 300, {}).map((l) => l.name)).toEqual(["a"]);
});

test("color plots recolour candles instead of drawing a series", () => {
  const engine = { id: "pine.flow_candles", plots: [{ name: "flow_color", kind: "color", role: "neutral", pane: "overlay" }, { name: "delta", kind: "hist", role: "neutral", pane: "own" }] } as unknown as Parameters<typeof plotLayers>[0];
  const plots = { run_id: "r", timeframe: "5m", t: [0, 300, 600, 900], series: { flow_color: [1, null, 3, 9], delta: [5, 1, -2, 0] }, panel: null } as unknown as Parameters<typeof plotLayers>[1];
  expect(plotLayers(engine, plots, 300, {}).map((l) => l.name)).toEqual(["delta"]);
  const c = barColors(engine, plots);
  expect([...c]).toEqual([[0, FLOW_COLORS[1]], [600, FLOW_COLORS[3]]]); // null and unknown codes: normal candle
  expect(FLOW_COLORS[2]).toBe("#e040fb"); // strong selling: magenta, visible on a dark chart
  const custom = barColors(engine, plots, { color_strong_buy: "#00ffff", color_operator: "not-a-colour" });
  expect(custom.get(0)).toBe("#00ffff");
  expect(custom.get(600)).toBe(FLOW_COLORS[3]); // invalid setting falls back to the default
});

describe("bandFills", () => {
  const layer = (name: string, v: (number | null)[]): PlotLayer => ({ key: `e:${name}`, name, kind: "line", color: "#1b9e4b33", pane: "overlay", t: [60, 120, 180, 240], v, barSec: 60, sessionBreak: false });
  it("pairs near/far edges into shaded runs, split on gaps and kept to candle times", () => {
    const f = bandFills([layer("buy_near", [1, 2, null, 4]), layer("buy_far", [3, 5, 6, 7])], null, new Set([60, 120, 180, 240]));
    expect(f).toHaveLength(1);
    expect(f[0]!.color).toBe("#1b9e4b14");
    expect(f[0]!.pts).toEqual([[{ time: 60, hi: 3, lo: 1 }, { time: 120, hi: 5, lo: 2 }], [{ time: 240, hi: 7, lo: 4 }]]);
    expect(bandFills([layer("buy_near", [1, 2, 3, 4])], null, new Set([60]))).toEqual([]); // far edge hidden => no fill
    expect(bandFills([layer("buy_near", [1, 2, 3, 4]), layer("buy_far", [3, 5, 6, 7])], null, new Set([120]))[0]!.pts).toEqual([[{ time: 120, hi: 5, lo: 2 }]]);
  });
});

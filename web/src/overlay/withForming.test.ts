import { expect, test } from "vitest";
import { type PlotLayer, withForming } from "./layers";

const layer = (name: string, t: number[], v: (number | null)[]): PlotLayer => ({
  key: `pine.nvs_scalper:${name}`, name, kind: "line", color: "#f59e0b", pane: "overlay", t, v, barSec: 300, sessionBreak: false,
});

test("the forming bar's value extends the line past the last finished bar", () => {
  const [vwap, ema] = withForming([layer("vwap", [0, 300], [10, 11]), layer("ema_fast", [0, 300], [9, 9.5])], {
    t: 600,
    byEngine: { "pine.nvs_scalper": { vwap: 11.4 } },
  });
  expect(vwap!.t).toEqual([0, 300, 600]);
  expect(vwap!.v).toEqual([10, 11, 11.4]);
  expect(ema!.t).toEqual([0, 300]); // no live value: unchanged
});

test("a stored value for the same bar wins over the live one", () => {
  const l = layer("vwap", [0, 300, 600], [10, 11, 11.5]);
  expect(withForming([l], { t: 600, byEngine: { "pine.nvs_scalper": { vwap: 11.4 } } })[0]).toBe(l);
});

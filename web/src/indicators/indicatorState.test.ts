import { expect, test } from "vitest";
import type { EngineOut } from "../api/schemas";
import type { UnderlyingOut } from "../underlyings";
import { type IndPrefs, indicatorState } from "./useIndicators";

const eng = (id: string, properties: Record<string, unknown>) => ({ id, params_schema: { properties } }) as unknown as EngineOut;
const engines = [
  eng("pine.nvs_scalper", { len: { type: "integer", default: 9 } }),
  eng("research.distance_entry_v1", { target_pts: { type: "number", default: 10 }, stop_pts: { type: "number", default: 12 } }),
];
const nifty: UnderlyingOut = { name: "NIFTY", index_symbol: "NIFTY 50", prefs_key: "indicators", research_experiments: [10, 20], research_stop_pts: 12, engine_overrides: {} };
const sensex: UnderlyingOut = { ...nifty, name: "SENSEX", index_symbol: "SENSEX", prefs_key: "indicators.SENSEX", engine_overrides: { "research.distance_entry_v1": { target_pts: 30, stop_pts: 36 } } };

test("NIFTY: defaults merged with saved, as before", () => {
  const saved: IndPrefs = { "pine.nvs_scalper": { enabled: false, params: { len: 5 }, ui: {} } };
  const s = indicatorState(engines, saved, nifty);
  expect(s["pine.nvs_scalper"]).toEqual({ enabled: false, params: { len: 5 }, ui: {} });
  expect(s["research.distance_entry_v1"]).toEqual({ enabled: false, params: { target_pts: 10, stop_pts: 12 }, ui: {} });
});

test("SENSEX without saved: override params, NVS enabled", () => {
  const s = indicatorState(engines, undefined, sensex);
  expect(s["research.distance_entry_v1"]!.params).toEqual({ target_pts: 30, stop_pts: 36 });
  expect(s["pine.nvs_scalper"]!.enabled).toBe(true);
});

test("SENSEX with saved target_pts wins over the override; override object not mutated", () => {
  const saved: IndPrefs = { "research.distance_entry_v1": { enabled: true, params: { target_pts: 40 }, ui: {} } };
  const s = indicatorState(engines, saved, sensex);
  expect(s["research.distance_entry_v1"]!.params).toEqual({ target_pts: 40, stop_pts: 36 });
  expect(sensex.engine_overrides["research.distance_entry_v1"]).toEqual({ target_pts: 30, stop_pts: 36 });
});

import { expect, test } from "vitest";
import { type UnderlyingOut, underlyingOf } from "./underlyings";

const nifty: UnderlyingOut = { name: "NIFTY", index_symbol: "NIFTY 50", prefs_key: "indicators", research_experiments: [10, 20], research_stop_pts: 12, engine_overrides: {} };
const sensex: UnderlyingOut = { name: "SENSEX", index_symbol: "SENSEX", prefs_key: "indicators.SENSEX", research_experiments: [30, 60], research_stop_pts: 36, engine_overrides: {} };
const list = [nifty, sensex];

test("underlyingOf: explicit pane.underlying wins", () => {
  expect(underlyingOf({ symbol: "NIFTY 50", tf: "5m", kind: "index", underlying: "SENSEX" }, list)).toBe(sensex);
});

test("underlyingOf: index symbol match, else first", () => {
  expect(underlyingOf({ symbol: "SENSEX", tf: "5m", kind: "index" }, list)).toBe(sensex);
  expect(underlyingOf({ symbol: "NIFTY2511825000CE", tf: "5m", kind: "option" }, list)).toBe(nifty);
});

test("underlyingOf: instrument-id and source-prefixed symbols", () => {
  const of = (symbol: string, ts?: string) => underlyingOf({ symbol, tf: "5m", kind: "index" }, list, ts);
  expect(of("kite:BSE:SENSEX")).toBe(sensex);
  expect(of("SENSEX")).toBe(sensex);
  expect(of("kite:NSE:NIFTY 50")).toBe(nifty);
  expect(of("NIFTY 50")).toBe(nifty);
  expect(of("csv:NIFTY 50")).toBe(nifty);
  expect(of("NIFTY 50", "SENSEX")).toBe(sensex);
});

import { expect, test } from "vitest";
import { type UnderlyingOut, canWriteIndicators, underlyingOf } from "./underlyings";

const nifty: UnderlyingOut = { name: "NIFTY", index_symbol: "NIFTY 50", prefs_key: "indicators", research_experiments: [10, 20], research_stop_pts: 12, engine_overrides: {} };
const sensex: UnderlyingOut = { name: "SENSEX", index_symbol: "SENSEX", prefs_key: "indicators.SENSEX", research_experiments: [30, 60], research_stop_pts: 36, engine_overrides: {} };
const list = [nifty, sensex];

test("underlyingOf: an option pane's explicit underlying wins", () => {
  expect(underlyingOf({ symbol: "kite:BFO:SENSEX2611282000CE", tf: "5m", kind: "option", underlying: "SENSEX" }, list)).toBe(sensex);
  expect(underlyingOf({ symbol: "kite:NFO:NIFTY2611825000CE", tf: "5m", kind: "option", underlying: "NIFTY" }, list)).toBe(nifty);
});

test("underlyingOf: a stale underlying on an index pane is ignored (heals old layouts)", () => {
  expect(underlyingOf({ symbol: "SENSEX", tf: "5m", kind: "index", underlying: "NIFTY" }, list)).toBe(sensex);
  expect(underlyingOf({ symbol: "NIFTY 50", tf: "5m", kind: "index", underlying: "SENSEX" }, list)).toBe(nifty);
});

test("underlyingOf: a futures pane resolves from the instrument's underlying", () => {
  const fut = { symbol: "kite:BFO:SENSEX26DECFUT", tf: "5m", kind: "index" } as const;
  expect(underlyingOf(fut, list, { tradingsymbol: "SENSEX26DECFUT", underlying: "SENSEX" })).toBe(sensex);
  expect(underlyingOf({ ...fut, underlying: "NIFTY" }, list, { tradingsymbol: "SENSEX26DECFUT", underlying: "SENSEX" })).toBe(sensex);
  expect(underlyingOf({ symbol: "NIFTY26DECFUT", tf: "5m", kind: "index" }, list, { tradingsymbol: "NIFTY26DECFUT", underlying: "NIFTY" })).toBe(nifty);
  expect(underlyingOf({ symbol: "SENSEX", tf: "5m", kind: "index" }, list, { tradingsymbol: "SENSEX", underlying: null })).toBe(sensex);
});

test("underlyingOf: index symbol match, else first", () => {
  expect(underlyingOf({ symbol: "SENSEX", tf: "5m", kind: "index" }, list)).toBe(sensex);
  expect(underlyingOf({ symbol: "NIFTY2511825000CE", tf: "5m", kind: "option" }, list)).toBe(nifty);
});

test("underlyingOf: instrument-id and source-prefixed symbols", () => {
  const of = (symbol: string, ts?: string) => underlyingOf({ symbol, tf: "5m", kind: "index" }, list, ts ? { tradingsymbol: ts } : undefined);
  expect(of("kite:BSE:SENSEX")).toBe(sensex);
  expect(of("SENSEX")).toBe(sensex);
  expect(of("kite:NSE:NIFTY 50")).toBe(nifty);
  expect(of("NIFTY 50")).toBe(nifty);
  expect(of("csv:NIFTY 50")).toBe(nifty);
  expect(of("NIFTY 50", "SENSEX")).toBe(sensex);
});

test("canWriteIndicators: only once underlyings loaded and the pane's underlying is certain", () => {
  expect(canWriteIndicators(false, false, true)).toBe(false); // registry still loading: u is the NIFTY fallback
  expect(canWriteIndicators(false, true, false)).toBe(false);
  expect(canWriteIndicators(true, false, false)).toBe(false); // /instruments loading: a SENSEX future would read as NIFTY
  expect(canWriteIndicators(true, false, true)).toBe(true);
  expect(canWriteIndicators(true, true, false)).toBe(true); // option panes carry their own underlying
});

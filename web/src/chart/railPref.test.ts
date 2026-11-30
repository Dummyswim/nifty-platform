import { describe, expect, it } from "vitest";
import { readRailOpen, writeRailOpen } from "./railPref";

describe("railPref", () => {
  it("is open only for '1'", () => {
    expect(readRailOpen({ getItem: () => null })).toBe(false);
    expect(readRailOpen({ getItem: () => "1" })).toBe(true);
    expect(readRailOpen({ getItem: () => "0" })).toBe(false);
  });
  it("swallows storage errors", () => {
    expect(readRailOpen({ getItem: () => { throw new Error(); } })).toBe(false);
    expect(() => writeRailOpen(true, { setItem: () => { throw new Error(); } })).not.toThrow();
  });
});

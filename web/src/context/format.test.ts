import { describe, expect, it } from "vitest";
import type { ContextState } from "../api/schemas";
import { collapsedLine, fmtOi, moveLine, vixLine, wallsLine } from "./format";

const st = (o: Partial<ContextState>) => ({ t: 0, bias: "NONE", candidate: "NONE", ce: {}, pe: {}, flags: [], ...o }) as unknown as ContextState;

describe("fmtOi", () => {
  it("millions with 1 dp", () => {
    expect(fmtOi(6_100_000)).toBe("6.1M");
    expect(fmtOi(1_000_000)).toBe("1.0M");
    expect(fmtOi(12_345_678)).toBe("12.3M");
  });
  it("under 1M -> integer K", () => {
    expect(fmtOi(482_400)).toBe("482K");
    expect(fmtOi(999_400)).toBe("999K");
    expect(fmtOi(999_600)).toBe("1.0M"); // would round to 1000K
  });
});

describe("wallsLine", () => {
  it("both sides with thousands separators", () =>
    expect(wallsLine({ strike: 26300, oi: 6_100_000, edge: false }, { strike: 25900, oi: 4_820_000, edge: false })).toBe("Walls: CE 26,300 (6.1M) · PE 25,900 (4.8M)"));
  it("edge marks the wall as maybe beyond the recorded window", () =>
    expect(wallsLine({ strike: 26300, oi: 6_100_000, edge: true }, { strike: 25700, oi: 900_000, edge: true })).toBe("Walls: CE ≥26,300 (6.1M) · PE ≤25,700 (900K)"));
  it("a missing side is left out; none -> null", () => {
    expect(wallsLine(null, { strike: 25900, oi: 4_820_000, edge: false })).toBe("Walls: PE 25,900 (4.8M)");
    expect(wallsLine(null, undefined)).toBeNull();
  });
});

describe("moveLine", () => {
  it("gap, intraday, expected, used and room", () =>
    expect(moveLine(st({ gap_pts: 190.2, intraday_move_pts: 68, exp_move_pts: 255, used_pct: 26.7, room_left_pts: 187, late: false }))).toBe("Gap +190 · Intraday +68 / ±255 · 27 % · room 187"));
  it("late and negative room", () =>
    expect(moveLine(st({ gap_pts: -20, intraday_move_pts: -280, exp_move_pts: 275, used_pct: 101.8, room_left_pts: -5, late: true }))).toBe("Gap −20 · Intraday −280 / ±275 · 102 % · room −5 · LATE"));
  it("flat gap", () =>
    expect(moveLine(st({ gap_pts: 0.2, intraday_move_pts: 10, exp_move_pts: 275, used_pct: 3.6, room_left_pts: 265, late: false }))).toBe("Gap 0 · Intraday +10 / ±275 · 4 % · room 265"));
  it("missing inputs -> null", () => expect(moveLine(st({ day_move_pts: -160 }))).toBeNull());
});

describe("vixLine", () => {
  it("one ATM IV when both sides carry the same verdict", () =>
    expect(vixLine(st({ vix: 15, vix_rank: 99.6, vix_high: true, ce: { iv: 14.44, verdict: "FAIR" }, pe: { iv: 14.40, verdict: "FAIR" } }))).toBe("VIX 15.0 P100 HIGH · ATM IV 14.4 FAIR"));
  it("the sides are listed apart when their verdicts differ", () =>
    expect(vixLine(st({ vix: 15, vix_rank: 99.6, vix_high: true, ce: { iv: 14.44, verdict: "FAIR" }, pe: { iv: 13.96, verdict: "CHEAP" } }))).toBe("VIX 15.0 P100 HIGH · CE 14.4 FAIR · PE 14.0 CHEAP"));
  it("no rank, one side", () => expect(vixLine(st({ vix: 15.04, ce: { iv: 14.4 }, pe: {} }))).toBe("VIX 15.0 · CE 14.4"));
  it("nothing -> null", () => expect(vixLine(st({ ce: {}, pe: {} }))).toBeNull());
});

describe("collapsedLine", () => {
  it("writers' lean and room", () => expect(collapsedLine(-1, 115.4, false)).toBe("Writers ▼ DOWN · room 115"));
  it("no lean, late", () => expect(collapsedLine(0, -12, true)).toBe("Writers – · room −12 · LATE"));
  it("no reading; no room -> room n/a", () => expect(collapsedLine(null, null, null)).toBe("Writers n/a · room n/a"));
});

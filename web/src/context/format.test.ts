import { describe, expect, it } from "vitest";
import type { ContextState } from "../api/schemas";
import { collapsedLine, fmtOi, moveLine, ruleLine, vixLine, wallsLine } from "./format";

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
  it("VIX, rank, HIGH and both side IVs", () =>
    expect(vixLine(st({ vix: 15, vix_rank: 99.6, vix_high: true, ce: { iv: 14.44, verdict: "FAIR" }, pe: { iv: 13.96, verdict: "CHEAP" } }))).toBe("VIX 15.0 P100 HIGH · CE 14.4 FAIR · PE 14.0 CHEAP"));
  it("no rank, one side", () => expect(vixLine(st({ vix: 15.04, ce: { iv: 14.4 }, pe: {} }))).toBe("VIX 15.0 · CE 14.4"));
  it("nothing -> null", () => expect(vixLine(st({ ce: {}, pe: {} }))).toBeNull());
});

describe("ruleLine", () => {
  it("borderline", () => expect(ruleLine("iv", st({ w_day: 0.45 }), 0.5)).toBe("OI+IV  ▲ UP 0.45 · borderline"));
  it("15m against", () => expect(ruleLine("oi", st({ w_day: 1, no_bias_reason: "15m writing opposes" }), 0.25)).toBe("Raw OI ▲ UP 1.00 · 15m selling against"));
  it("overpriced", () => expect(ruleLine("iv", st({ w_day: -0.6, no_bias_reason: "PE rich" }), 0.5)).toBe("OI+IV  ▼ DOWN 0.60 · PE overpriced"));
  it("signal", () =>
    expect(ruleLine("iv", st({ w_day: -0.883, bias: "BEARISH", bias_since: Date.UTC(2026, 10, 27, 4, 55) / 1000 }), 0.5)).toBe("OI+IV  ▼ DOWN 0.88 ▼ BEARISH · buy PE  10:25"));
  it("weak early score: no arrow", () => expect(ruleLine("oi", st({ w_day: 0.1, no_bias_reason: "before 09:30" }), 0.25)).toBe("Raw OI — 0.10 · before 09:30"));
  it("no side", () => expect(ruleLine("oi", st({ w_day: 0 }), 0.25)).toBe("Raw OI — 0.00 · no clear side"));
  it("IV n/a", () => expect(ruleLine("iv", st({ w_day: 0.8, no_bias_reason: "CE IV n/a" }), 0.5)).toBe("OI+IV  ▲ UP 0.80 · CE IV n/a"));
  it("no score", () => expect(ruleLine("iv", st({}), 0.5)).toBe("OI+IV  NO BIAS"));
});

describe("collapsedLine", () => {
  it("both rules and room", () =>
    expect(collapsedLine([["iv", "BEARISH"], ["oi", "BEARISH"]], 115.4, false)).toBe("▼ BEAR (IV) · ▼ BEAR (OI) · room 115"));
  it("bull / none, late", () =>
    expect(collapsedLine([["iv", "BULLISH"], ["oi", "NONE"]], -12, true)).toBe("▲ BULL (IV) · – NONE (OI) · room −12 · LATE"));
  it("a disabled rule is left out; no room -> room n/a", () =>
    expect(collapsedLine([["oi", "BEARISH"]], null, null)).toBe("▼ BEAR (OI) · room n/a"));
});

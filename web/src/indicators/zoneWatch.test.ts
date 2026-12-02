import { describe, expect, it } from "vitest";
import { ARM_BARS, type Bars, type ZonePlots, zoneEvents, zoneText } from "./zoneWatch";

const T0 = Date.UTC(2026, 11, 2, 4, 0) / 1000; // 09:30 IST
const STEP = 300;

/** bars from closes (high = close + 5, low = close - 5) and per-bar Balu location */
function mk(closes: number[], loc: number[], edge = { dem: 100, sup: 200 }): [Bars, ZonePlots] {
  const t = closes.map((_, i) => T0 + i * STEP);
  return [
    { t, h: closes.map((c) => c + 5), l: closes.map((c) => c - 5), c: closes },
    { t, loc, demandBot: loc.map((x) => (x === 0 ? edge.dem : null)), supplyTop: loc.map((x) => (x === 2 ? edge.sup : null)) },
  ];
}

describe("zoneEvents", () => {
  it("demand tap arms; a later close above the 3-bar high confirms", () => {
    const [b, p] = mk([120, 110, 104, 112, 116], [1, 1, 0, 0, 1]);
    const ev = zoneEvents(b, p);
    expect(ev[0]).toMatchObject({ kind: "arm", side: 1, edge: 100, trigger: 125, t: b.t[2] }); // max high of 120,110,104
    expect(ev).toHaveLength(1); // 112, 116 are not above 125
    const [b2, p2] = mk([120, 110, 104, 126], [1, 1, 0, 1]);
    expect(zoneEvents(b2, p2).map((e) => e.kind)).toEqual(["arm", "held"]);
  });

  it("a close below the demand bottom breaks it; no re-arm while still inside", () => {
    const [b, p] = mk([110, 104, 98, 97], [1, 0, 0, 0]);
    const ev = zoneEvents(b, p);
    expect(ev.map((e) => e.kind)).toEqual(["arm", "broke"]);
    expect(ev[1]).toMatchObject({ t: b.t[2], close: 98 });
  });

  it("expires quietly after ARM_BARS bars", () => {
    const n = ARM_BARS + 3;
    const [b, p] = mk([110, 104, ...Array(n).fill(105)], [1, 0, ...Array(n).fill(1)]);
    expect(zoneEvents(b, p).map((e) => e.kind)).toEqual(["arm"]);
  });

  it("supply mirrors demand", () => {
    const [b, p] = mk([180, 190, 196, 174], [1, 1, 2, 1]);
    const ev = zoneEvents(b, p);
    expect(ev[0]).toMatchObject({ kind: "arm", side: -1, edge: 200, trigger: 175 });
    expect(ev[1]).toMatchObject({ kind: "held", side: -1 });
  });

  it("no lookahead: only the first n bars count", () => {
    const [b, p] = mk([120, 110, 104, 126], [1, 1, 0, 1]);
    expect(zoneEvents(b, p, 3).map((e) => e.kind)).toEqual(["arm"]);
  });
});

describe("zoneText", () => {
  it("arm names the zone edge, the confirm close and the window", () => {
    const [b, p] = mk([25950, 25920, 25875], [1, 1, 0], { dem: 25860, sup: 0 });
    const x = zoneText(zoneEvents(b, p)[0]!, "5m");
    expect(x.title).toBe("▲ Get ready · demand zone · 5m · 09:45");
    expect(x.body).toContain("bottom 25,860.00");
    expect(x.body).toContain("close above 25,955.00");
    expect(x.body).toContain("6 bars (30 min)");
    expect(x.body).toContain("Not a buy signal");
  });
});

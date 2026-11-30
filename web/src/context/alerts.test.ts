import { describe, expect, it } from "vitest";
import type { ContextState } from "../api/schemas";
import { alertText, ruleLevel, shortState, step, type Track } from "./alerts";

const st = (o: Partial<ContextState>) => ({ t: 0, bias: "NONE", candidate: "NONE", ce: {}, pe: {}, flags: [], ...o }) as unknown as ContextState;
const T1320 = Date.UTC(2026, 10, 30, 7, 50) / 1000;

describe("alerts", () => {
  it("levels", () => {
    expect(ruleLevel(st({ w_day: 0.45 }), 0.5)).toEqual({ level: "borderline", dir: 1 });
    expect(ruleLevel(st({ w_day: -0.2 }), 0.5)).toEqual({ level: "none", dir: -1 });
    expect(ruleLevel(st({ w_day: 1, no_bias_reason: "15m writing opposes" }), 0.25)).toEqual({ level: "against", dir: 1 });
    expect(ruleLevel(st({ w_day: 0.6, no_bias_reason: "CE rich" }), 0.5).level).toBe("overpriced");
    expect(ruleLevel(st({ w_day: -0.9, bias: "BEARISH" }), 0.5)).toEqual({ level: "signal", dir: -1 });
    expect(ruleLevel(st({ na_reason: "no option data" }), 0.5).level).toBe("na");
  });
  it("fading VIX-low text is not past the cut-off", () => {
    const x = alertText("iv", st({ w_day: 0.35, t: T1320, no_bias_reason: "VIX not high" }), 0.5, { level: "vix_low", dir: 1 });
    expect(x.body).not.toContain("past");
    expect(x.body).not.toContain("xpected");
    expect(x.body).toContain("0.5");
  });
  it("IV n/a is not no clear side", () => {
    const s = st({ w_day: 0.8, t: T1320, no_bias_reason: "CE IV n/a" });
    const lv = ruleLevel(s, 0.5);
    expect(lv).toEqual({ level: "iv_na", dir: 1 });
    expect(shortState(lv.level, s)).toBe("CE IV n/a");
    expect(alertText("iv", s, 0.5, lv).body).toContain("price (IV) is missing");
    expect(ruleLevel(st({ w_day: 0.8, no_bias_reason: "weird" }), 0.5).level).toBe("other");
  });
  it("short states", () => {
    expect(shortState("overpriced", st({ no_bias_reason: "PE rich" }))).toBe("PE overpriced");
    expect(shortState("confirming", st({ no_bias_reason: "confirming 2/3" }))).toBe("confirming 2/3");
    expect(shortState("signal", st({}))).toBe("");
  });
  it("borderline text never says expected", () => {
    const t = alertText("iv", st({ w_day: 0.48, t: T1320 }), 0.5, { level: "borderline", dir: 1 });
    expect(t.title).toBe("▲ Leaning UP · OI+IV · 13:20");
    expect(t.body).toContain("0.48");
    expect(t.body).toContain("0.5 cut-off");
    expect(t.body).not.toMatch(/expected/i);
  });
  it("overpriced names IV and VIX", () =>
    expect(alertText("oi", st({ w_day: 1, vix: 16.2, ce: { iv: 22.0, verdict: "RICH" }, pe: {}, no_bias_reason: "CE rich" }), 0.25, { level: "overpriced", dir: 1 }).body)
      .toContain("IV 22.0 vs VIX 16.2"));
  it("step_first_is_silent", () => expect(step(undefined, "borderline:1", 1000).fire).toBe(false));
  it("step fires on change after cooldown", () => expect(step({ key: "none:0", lastAt: 0 }, "borderline:1", 300).fire).toBe(true));
  it("step_cooldown_holds_flicker", () => {
    let tr: Track = { key: "borderline:1", lastAt: 0 }, fired = 0;
    ["one:1", "borderline:1", "one:1", "borderline:1"].forEach((k, i) => { const r = step(tr, k, 60 * (i + 1)); tr = r.track!; fired += +r.fire; });
    expect(fired).toBe(0);
    expect(step(tr, "one:1", 360).fire).toBe(true);
  });
  it("na_never_fires", () => expect(step({ key: "borderline:1", lastAt: 0 }, "na:0", 9999).fire).toBe(false));
  it("past the cut-off with no reason is not borderline", () =>
    expect(ruleLevel(st({ w_day: 0.7 }), 0.5).level).toBe("none"));
  it("dir 0 never reads as UP", () => {
    const x = alertText("iv", st({ w_day: 0.45, t: T1320 }), 0.5, { level: "borderline", dir: 0 });
    expect(x.title + x.body).not.toMatch(/UP|PUT/);
  });
  it("na never becomes the baseline", () => expect(step(undefined, "na:0", 1000)).toEqual({ track: undefined, fire: false }));
});

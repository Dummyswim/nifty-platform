import { describe, expect, it } from "vitest";
import type { TrendState } from "../api/schemas";
import { bellStep, BELL_MIN, conflictSuffix, optionLine, pickTrend, priceLine, sellersLine, stateAlert, stateLine } from "./state";

const T = 1764735000; // 2025-12-03 04:10 UTC = 09:40 IST

function st(over: Partial<TrendState> = {}): TrendState {
  return {
    t: T, spot: 25_595, prev_close: 25_670, range_high: 25_820, range_low: 25_723, vwap: 25_690.4,
    checks: { prev_close: -1, range: -1, vwap: -1 }, price_trend: "DOWN",
    raw_state: "CONFLICT", raw_since: T - 120, state: "CONFLICT", state_since: T - 1200,
    scores: { iv: 1.0, oi: 0.28 }, leans: { iv: 1, oi: 1 }, conflict_rules: ["iv", "oi"],
    w_open: { oi: -0.05 }, fut_px_chg_pts: -120, fut_oi_chg: 150_000, fut_build: "short buildup",
    watch: [], ...over,
  };
}

describe("state lines", () => {
  it("shows the confirmed state, and the new raw one while it waits", () => {
    expect(stateLine(st())).toBe("⚠ CONFLICT · stand aside · since 09:20");
    expect(stateLine(st({ raw_state: "BEARISH", raw_since: T - 120 }))).toBe("⚠ CONFLICT · stand aside · since 09:20  → BEARISH (new, 3 min)");
    expect(stateLine(st({ state: "BEARISH", raw_state: "BEARISH" }))).toBe("▼ BEARISH · since 09:20");
  });
  it("puts the price checks in words", () => {
    expect(priceLine(st())).toBe("Price ▼ DOWN: below VWAP 25,690 · below range 25,723 · below prev close 25,670");
    expect(priceLine(st({ vwap: null, range_high: null, range_low: null, checks: { prev_close: 0, range: 0, vwap: null }, price_trend: "n/a" })))
      .toBe("Price n/a: VWAP n/a · range forming · at prev close 25,670");
    expect(priceLine(st({ checks: { prev_close: 1, range: 0, vwap: 1 }, price_trend: "UP" }))).toContain("inside range 25,723–25,820");
  });
  it("lists the sellers, the 09:15 score and futures", () => {
    expect(sellersLine(st())).toBe("Sellers: OI+IV UP +1.00 · Raw OI UP +0.28 · from 09:15 −0.05 · futures short buildup");
    expect(sellersLine(st({ scores: { oi: null }, leans: { oi: 0 }, w_open: {}, fut_build: null }))).toBe("Sellers: Raw OI n/a");
  });
  it("marks a rule line only when that rule leans against price", () => {
    expect(conflictSuffix(st(), "iv")).toBe(" · Conflict: price DOWN → stand aside");
    expect(conflictSuffix(st({ conflict_rules: ["iv"] }), "oi")).toBe("");
    expect(conflictSuffix(null, "iv")).toBe("");
  });
  it("words pop-ups without predicting", () => {
    const a = stateAlert(st(), "CONFLICT");
    expect(a.title).toBe("⚠ Conflict · price DOWN, sellers UP · 09:40");
    expect(a.body).toContain("stand aside until they line up");
    expect(stateAlert(st(), "BEARISH", true).title).toBe("▼ BEARISH (forming) · 09:40");
    for (const s of ["BULLISH", "BEARISH", "CONFLICT", "NO_CLEAR_DIRECTION"]) {
      const { title, body } = stateAlert(st(), s);
      expect(`${title} ${body}`).not.toMatch(/\b(will|opportunity|entry|target)\b/i);
    }
  });
});

describe("bell and cursor", () => {
  it("logs a raw change once it lasted BELL_MIN minutes; first state, jump back and new day are silent", () => {
    let r = bellStep(undefined, st({ raw_state: "BEARISH" }));
    expect(r.log).toBe(false);
    r = bellStep(r.next, st({ t: T + 60, raw_state: "CONFLICT", raw_since: T + 60 }));
    expect(r.log).toBe(false); // 1 minute old
    r = bellStep(r.next, st({ t: T + 60 * BELL_MIN, raw_state: "CONFLICT", raw_since: T + 60 }));
    expect(r.log).toBe(true);
    expect(bellStep(r.next, st({ t: T + 600, raw_state: "CONFLICT", raw_since: T + 60 })).log).toBe(false); // logged once
    expect(bellStep(r.next, st({ t: T - 600, raw_state: "BULLISH", raw_since: T - 900 })).log).toBe(false); // jump back
    expect(bellStep(r.next, st({ t: T + 86_400, raw_state: "BULLISH", raw_since: T })).log).toBe(false); // new day
  });
  it("picks the state whose bar closed by the cursor", () => {
    const s = [st({ t: T }), st({ t: T + 60 })];
    expect(pickTrend(s, null)?.t).toBe(T + 60);
    expect(pickTrend(s, T + 60)?.t).toBe(T);
    expect(pickTrend(s, T + 30)).toBeNull();
  });
});

describe("option pane line", () => {
  const bull = st({ state: "BULLISH", raw_state: "BULLISH" });
  it("a direction favours its own side and is against the other", () => {
    expect(optionLine(bull, "CE", { iv: 17.04, verdict: "RICH" })).toBe("NIFTY ▲ BULLISH · favours CE · CE IV 17.0 RICH");
    expect(optionLine(bull, "PE")).toBe("NIFTY ▲ BULLISH · against this PE");
    expect(optionLine(st({ state: "BEARISH", raw_state: "BEARISH" }), "PE")).toBe("NIFTY ▼ BEARISH · favours PE");
  });
  it("no direction or conflict: stand aside, with a forming state", () => {
    expect(optionLine(st({ state: "NO_CLEAR_DIRECTION", raw_state: "BEARISH" }), "PE", { iv: 17, verdict: null }))
      .toBe("NIFTY – NO CLEAR DIRECTION · stand aside · → BEARISH (new, 3 min) · PE IV 17.0");
    expect(optionLine(st(), "CE")).toBe("NIFTY ⚠ CONFLICT · stand aside");
    expect(optionLine(null, "CE")).toBeNull();
  });
});

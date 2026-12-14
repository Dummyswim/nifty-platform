import { describe, expect, it } from "vitest";
import { builtLine, flowAlert, LEAN_GAP_S, leanStep, strikeRows, todayLine, writersLine, type Writers } from "./flow";
import { flow, writers } from "./flow.fixture";

const T = 1764735000; // 2025-12-03 04:10 UTC = 09:40 IST

describe("writer lines", () => {
  it("says what each side did, how large it was and how it sits with price", () => {
    expect(writersLine(writers())).toBe("Writers 30m ▲ UP: puts +1.2M −0 · calls +200K −300K · 6.0% of OI · with price +79");
    expect(writersLine(writers({ vs_price: "against", against_min: 12, price_move_pts: -31 }))).toContain("· against price −31, 12 min");
    expect(writersLine(writers({ recent: flow({ lean: 0, size_pct: 12.6 }), vs_price: "quiet", price_move_pts: 45 }))).toBe("Writers 30m –: puts +1.2M −0 · calls +200K −300K · 13% of OI · price +45");
  });
  it("names a short window early in the session and a missing reading", () => {
    expect(writersLine(writers({ recent_min: 12, price_move_pts: null, vs_price: null }))).toBe("Writers 12m ▲ UP: puts +1.2M −0 · calls +200K −300K · 6.0% of OI");
    expect(writersLine(writers({ na_reason: "no option data" }))).toBe("Writers n/a: no option data");
    expect(todayLine(writers({ na_reason: "no option data" }))).toBeNull();
  });
  it("adds the futures buildup to the day line", () =>
    expect(todayLine(writers(), "short buildup")).toBe("Writers today ▼ DOWN: puts +3.0M −800K · calls +12.0M −900K · 30% of OI · futures short buildup"));
  it("names the strike each side is building and how much was added", () => {
    expect(builtLine(writers())).toBe("Built today: CE 25,800 (+2.4M) · PE 25,750 (+5.8M)");
    expect(builtLine(writers({ support: null }))).toBe("Built today: CE 25,800 (+2.4M)");
    expect(builtLine(writers({ resistance: null, support: null }))).toBeNull();
  });
  it("reads call OI added as DOWN and put OI added as UP, strike by strike", () => {
    const rows = strikeRows(writers(), 25_790);
    expect(rows.map((r) => [r.strike, r.atm])).toEqual([["25,750", false], ["25,800", true], ["25,850", false]]);
    expect(rows[0].ceRecent).toEqual({ text: "−2.8M", dir: "up" }); // calls removed
    expect(rows[0].peDay).toEqual({ text: "+5.8M", dir: "up" });
    expect(rows[1].ceDay).toEqual({ text: "+2.4M", dir: "down" });
    expect(rows[1].peRecent).toEqual({ text: "0", dir: undefined });
    expect(rows[2].peDay).toEqual({ text: "–", dir: undefined }); // leg not recorded
  });
  it("words pop-ups without predicting", () => {
    const a = flowAlert(writers(), T);
    expect(a.title).toBe("▲ Writers lean UP · 09:40");
    expect(a.body).toBe("Last 30 min near spot: puts +1.2M −0 · calls +200K −300K (6.0% of OI near spot). Mostly put OI added or call OI removed. Price +79 over the same minutes: writers are with the move.");
    expect(flowAlert(writers({ recent: flow({ lean: 0 }), vs_price: "quiet" }), T).title).toBe("– Writers: no lean · 09:40");
    for (const w of [writers(), writers({ recent: flow({ lean: -1 }), vs_price: "against" }), writers({ recent: flow({ lean: 0 }), vs_price: null })]) {
      const { title, body } = flowAlert(w, T);
      expect(`${title} ${body}`).not.toMatch(/\b(will|opportunity|entry|target|reversal)\b/i);
    }
  });
});

describe("writer pop-up decision", () => {
  const lean = (l: number, o: Partial<Writers> = {}) => writers({ recent: flow({ lean: l }), ...o });
  it("waits for a full window, takes the first reading silently, then fires on the first change", () => {
    expect(leanStep(undefined, lean(1, { recent_min: 20 }), T, 30)).toEqual({ track: undefined, fire: false });
    expect(leanStep(undefined, lean(1, { na_reason: "no option data" }), T, 30).track).toBeUndefined();
    const base = leanStep(undefined, lean(1), T, 30);
    expect(base.fire).toBe(false);
    expect(leanStep(base.track, lean(1), T + 60, 30).fire).toBe(false); // unchanged
    expect(leanStep(base.track, lean(-1), T + 60, 30).fire).toBe(true);
  });
  it("fires at most once per 30 minutes and skips a flip that has reverted by then", () => {
    let tr = leanStep(leanStep(undefined, lean(1), T, 30).track, lean(-1), T + 60, 30).track;
    const fired: number[] = [];
    [1, 0, 1, -1].forEach((l, i) => { const r = leanStep(tr, lean(l), T + 60 * (i + 2), 30); tr = r.track; if (r.fire) fired.push(i); });
    expect(fired).toEqual([]); // inside the gap
    expect(leanStep(tr, lean(1), T + LEAN_GAP_S, 30).fire).toBe(false); // 29 minutes after the pop-up
    expect(leanStep(tr, lean(-1), T + 60 + LEAN_GAP_S, 30).fire).toBe(false); // back where the last pop-up left it
    expect(leanStep(tr, lean(1), T + 60 + LEAN_GAP_S, 30).fire).toBe(true);
  });
  it("a missing reading keeps the track", () => {
    const tr = leanStep(undefined, lean(1), T, 30).track;
    expect(leanStep(tr, null, T + 60, 30)).toEqual({ track: tr, fire: false });
  });
});

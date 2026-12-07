import { describe, expect, it } from "vitest";
import type { EventsOut, SuggestOut } from "../api/schemas";
import { MELT_TEXT, TIP, buyText, latestToday, meltLevel, signalsOf } from "./suggest";

const ev = (id: string, iso: string, type: string, payload: Record<string, unknown>, c: "confirmed" | "provisional" = "confirmed") =>
  ({ event_id: id, bar_start_utc: iso, event_type: type, payload, confirmed_or_provisional: c });
const evs = (...e: ReturnType<typeof ev>[]) => ({ run_id: "r", events: e }) as unknown as EventsOut;
const sug = { underlying: "NIFTY", ce: { strike: 25550, premium: 118.3, level: "ok" }, pe: { strike: 25450, premium: 96, level: "red" } } as SuggestOut;

describe("signalsOf", () => {
  it("takes NVS BUY/SELL signals and Balu pressure alerts, confirmed only, oldest first", () => {
    const nvs = evs(ev("n1", "2026-12-07T04:00:00Z", "signal", { side: "SELL" }), ev("n2", "2026-12-07T05:00:00Z", "signal", { side: "BUY" }, "provisional"));
    const balu = evs(ev("b1", "2026-12-07T03:50:00Z", "alert", { kind: "press_buy" }), ev("b2", "2026-12-07T04:10:00Z", "alert", { kind: "regime_bull" }));
    expect(signalsOf(nvs, balu).map((s) => [s.id, s.side])).toEqual([["b1", 1], ["n1", -1]]);
    expect(signalsOf(undefined, undefined)).toEqual([]);
  });
  it("adds Balu v3 signals with their stop/target line and NO TRADE notes with the reason", () => {
    const v3 = evs(
      ev("v1", "2026-12-07T04:05:00Z", "signal", { side: "SELL", text: "Buy PE: stop 25,610" }),
      ev("v2", "2026-12-07T04:20:00Z", "alert", { kind: "no_trade", side: "BUY", reason: "Target too close" }),
      ev("v3", "2026-12-07T04:25:00Z", "alert", { kind: "press_buy" }),
    );
    const s = signalsOf(undefined, undefined, v3);
    expect(s.map((x) => [x.id, x.side, x.detail, x.noTrade])).toEqual([["v1", -1, "Buy PE: stop 25,610", undefined], ["v2", 1, undefined, "Target too close"]]);
  });
});

describe("latestToday", () => {
  it("keeps the newest signal only on its own IST day", () => {
    const t = Date.parse("2026-12-07T04:00:00Z") / 1000;
    const s = [{ id: "a", t: t - 600, side: 1 as const }, { id: "b", t, side: -1 as const }];
    expect(latestToday(s, t + 3600)?.id).toBe("b");
    expect(latestToday(s, t + 86400)).toBeNull();
    expect(latestToday([], t)).toBeNull();
  });
});

describe("badge text", () => {
  it("uses Indian grouping, rupees and CE for long / PE for short", () => {
    expect(buyText(1, sug)).toBe("Buy 25,550 CE at about ₹118");
    expect(buyText(-1, sug)).toBe("Buy 25,450 PE at about ₹96");
    expect(buyText(1, { underlying: "NIFTY", ce: { strike: 125000, premium: 1234.6, level: "ok" } } as SuggestOut)).toBe("Buy 1,25,000 CE at about ₹1,235");
    expect(buyText(1, undefined)).toBeNull();
  });
  it("warns only on amber/red decay", () => {
    expect(meltLevel(1, sug)).toBeNull();
    expect(meltLevel(-1, sug)).toBe("red");
  });
  it("has no jargon in visible text", () => {
    for (const s of [MELT_TEXT, TIP, buyText(1, sug)!]) expect(s).not.toMatch(/delta|theta|\bIV\b|greek|ATM|ITM|OTM/i);
  });
});

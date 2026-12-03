import { describe, expect, it } from "vitest";
import { nvsTrendEvents, nvsTrendText, trendBefore } from "./nvsTrend";

const T = Date.UTC(2026, 11, 2, 5, 0) / 1000; // 10:30 IST, 2 Dec
const days = (n: number, px: (i: number) => number) => ({
  dates: Array.from({ length: n }, (_, i) => new Date(Date.UTC(2026, 9, 1) + i * 86400000).toISOString().slice(0, 10)),
  closes: Array.from({ length: n }, (_, i) => px(i)),
});

describe("trend before the session", () => {
  it("uses only closes before the session date", () => {
    const d = days(62, (i) => 100 + i); // 1 Oct .. 1 Dec; the session is 2 Dec
    expect(trendBefore(d, T)).toEqual({ prev: 161, sma: (112 + 161) / 2 });
    d.dates.push("2026-12-02"); d.closes.push(999); // today's close is never used
    expect(trendBefore(d, T)!.prev).toBe(161);
  });
  it("null with fewer than 50 earlier closes", () => expect(trendBefore(days(49, () => 1), T)).toBeNull());
});

describe("events", () => {
  const bars = { t: Array.from({ length: 20 }, (_, i) => T - (19 - i) * 300), o: Array(20).fill(100), h: Array(20).fill(104), l: Array(20).fill(96), c: Array(20).fill(100) };
  const up = days(62, (i) => 100 + i);
  it("with the trend: stop beyond the bar, paper trade; against: skip", () => {
    const [buy, sell] = nvsTrendEvents([{ t: T, side: 1 }, { t: T, side: -1 }], bars, up);
    expect(buy).toMatchObject({ with: true, close: 100 });
    expect(buy!.stop).toBeCloseTo(100 - 8); // ATR 8 > bar distance 4 + 0.25 ATR
    expect(sell!.with).toBe(false);
    expect(nvsTrendText(buy!).title).toBe("▲ NVS 5m + trend · paper buy CE · 10:35");
    expect(nvsTrendText(buy!).body).toContain("hold until 15:15");
    expect(nvsTrendText(sell!).title).toContain("against the trend · skip");
  });
});

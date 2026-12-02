import { describe, expect, it } from "vitest";
import { type OHLC, openingRanges, orbEvents, orbText, to15 } from "./openingRange";

const D0 = Date.UTC(2026, 11, 2, 3, 45) / 1000; // 09:15 IST
const DAY = 86400;

/** 5m bars from 09:15 for `n` bars; `px(i)` = close, high/low = close +- 4, open = previous close */
function day(start: number, n: number, px: (i: number) => number): OHLC {
  const t = Array.from({ length: n }, (_, i) => start + i * 300);
  const c = t.map((_, i) => px(i));
  return { t, o: c.map((x, i) => (i ? c[i - 1]! : x)), h: c.map((x) => x + 4), l: c.map((x) => x - 4), c };
}
const join = (...ds: OHLC[]): OHLC => ({
  t: ds.flatMap((d) => d.t), o: ds.flatMap((d) => d.o), h: ds.flatMap((d) => d.h), l: ds.flatMap((d) => d.l), c: ds.flatMap((d) => d.c),
});

describe("opening range", () => {
  it("09:15-09:30 high/low, lines from 09:30 to 15:30", () => {
    const b = day(D0, 12, (i) => (i < 3 ? 100 + i * 2 : 105));
    const [r] = openingRanges(b, 300);
    expect(r).toMatchObject({ hi: 108, lo: 96 });
    expect(r!.from).toBe(D0 + 900);
    expect(r!.to).toBe(D0 + 6 * 3600 + 900);
  });

  it("no range for a day that starts late or has not reached 09:30", () => {
    expect(openingRanges(day(D0 + 600, 10, () => 100), 300)).toEqual([]);
    expect(openingRanges(day(D0, 3, () => 100), 300)).toEqual([]);
  });

  it("15m buckets anchored at 09:15; the forming bucket is left out", () => {
    const b15 = to15(day(D0, 8, (i) => 100 + i), 300)!;
    expect(b15.t).toEqual([D0, D0 + 900]); // 3rd bucket has 2 of 3 bars
    expect(b15.c).toEqual([102, 105]);
    expect(b15.last).toEqual([D0 + 600, D0 + 1500]);
    expect(to15(day(D0, 3, () => 1), 420)).toBeNull();
  });
});

describe("breakout", () => {
  // a warm-up day for ATR, then a day that breaks out above its opening range at the 10:00-10:15 bar
  const warm = day(D0 - DAY, 75, (i) => 100 + (i % 6));
  const brk = day(D0, 30, (i) => (i < 3 ? 100 + i : i < 9 ? 101 : 125));
  const all = join(warm, brk);
  const ev = () => orbEvents(to15(all, 300)!, openingRanges(all, 300));

  it("first close beyond the range, once per side, with stop and 2R target", () => {
    const e = ev();
    expect(e).toHaveLength(1);
    expect(e[0]).toMatchObject({ side: 1, hi: 106, close: 125, t: D0 + 2700, skip: false });
    expect(e[0]!.target - e[0]!.close).toBeCloseTo(2 * (e[0]!.close - e[0]!.stop));
  });

  it("wording says paper trade and not proven", () => {
    const x = orbText(ev()[0]!);
    expect(x.title).toBe("▲ Opening-range breakout · paper buy CE · 10:15");
    expect(x.body).toContain("above the 09:15–09:30 high 106.00");
    expect(x.body).toContain("not proven: paper trade only");
  });
});

import { expect, test } from "vitest";
import { istDay, lastQuote } from "./quote";

const u = (d: number, h: number, m: number) => Date.UTC(2026, 10, d, h, m) / 1000;

test("empty input gives no quote", () => {
  expect(lastQuote([], [])).toBeNull();
});

test("one session only has no previous close", () => {
  expect(lastQuote([u(26, 3, 45), u(26, 3, 46)], [100, 101])).toEqual({
    last: 101,
    prevClose: null,
    change: null,
    pct: null,
  });
});

test("change is measured against the previous session's last close", () => {
  const q = lastQuote([u(25, 9, 58), u(25, 9, 59), u(26, 3, 45), u(26, 3, 46)], [100, 102, 105, 104]);
  expect(q?.last).toBe(104);
  expect(q?.prevClose).toBe(102);
  expect(q?.change).toBe(2);
  expect(q?.pct).toBeCloseTo(1.9608, 3);
});

test("IST day boundary: 18:31Z belongs to the next IST day", () => {
  expect(istDay(u(25, 18, 31))).toBe(istDay(u(26, 3, 45)));
});

test("daily bars compare with the prior day", () => {
  const q = lastQuote([u(25, 3, 45), u(26, 3, 45)], [200, 210]);
  expect(q?.prevClose).toBe(200);
  expect(q?.change).toBe(10);
});

test("the official close of the previous session beats its last bar", () => {
  const q = lastQuote([u(25, 9, 58), u(25, 9, 59), u(26, 3, 45)], [100, 102, 105], { "2026-11-25": 110 });
  expect(q?.prevClose).toBe(110);
  expect(q?.change).toBe(-5);
});

test("an official close for another day is not used when the previous session has bars", () => {
  const q = lastQuote([u(25, 9, 59), u(26, 3, 45)], [102, 105], { "2026-11-24": 90 });
  expect(q?.prevClose).toBe(102);
});

test("without earlier bars, the latest official close before the day is the previous close", () => {
  const q = lastQuote([u(26, 3, 45), u(26, 3, 46)], [100, 101], { "2026-11-24": 90, "2026-11-25": 95, "2026-11-26": 99 });
  expect(q?.prevClose).toBe(95);
  expect(q?.change).toBe(6);
});

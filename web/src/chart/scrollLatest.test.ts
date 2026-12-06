import { expect, test } from "vitest";
import { latestOffscreen } from "./scrollLatest";

test("button shows only while the newest bar is off the right edge", () => {
  expect(latestOffscreen(129, 100)).toBe(false); // at real time (30 empty bars of right offset)
  expect(latestOffscreen(99, 100)).toBe(false); // newest bar exactly at the edge
  expect(latestOffscreen(98.4, 100)).toBe(true); // scrolled back
  expect(latestOffscreen(null, 100)).toBe(false);
  expect(latestOffscreen(10, 0)).toBe(false); // no bars
  expect(latestOffscreen(40, 60)).toBe(true); // replay: only 60 bars drawn so far
});

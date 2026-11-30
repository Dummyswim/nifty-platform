import { expect, test } from "vitest";
import { useReplay } from "./store";

test("open survives the cursor reaching the end; exit closes it", () => {
  useReplay.getState().set({ open: true, cursor: 120 });
  useReplay.getState().set({ cursor: null });
  expect(useReplay.getState().open).toBe(true);
  useReplay.getState().exit();
  expect(useReplay.getState().open).toBe(false);
  expect(useReplay.getState().cursor).toBeNull();
});

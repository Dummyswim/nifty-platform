import { describe, expect, it } from "vitest";
import { step, type Track } from "./alerts";

describe("alerts", () => {
  it("step_first_is_silent", () => expect(step(undefined, "BEARISH", 1000).fire).toBe(false));
  it("step fires on change after cooldown", () => expect(step({ key: "NO_CLEAR_DIRECTION", lastAt: 0 }, "BEARISH", 300).fire).toBe(true));
  it("step_cooldown_holds_flicker", () => {
    let tr: Track = { key: "BEARISH", lastAt: 0 }, fired = 0;
    ["BULLISH", "BEARISH", "BULLISH", "BEARISH"].forEach((k, i) => { const r = step(tr, k, 60 * (i + 1)); tr = r.track!; fired += +r.fire; });
    expect(fired).toBe(0);
    expect(step(tr, "BULLISH", 360).fire).toBe(true);
  });
});

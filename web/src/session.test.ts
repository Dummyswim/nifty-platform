import { describe, expect, it } from "vitest";
import { sessionState } from "./session";

// IST = UTC+05:30
const ist = (iso: string) => new Date(`${iso}+05:30`);

describe("sessionState", () => {
  it("is before the open on a weekday morning", () => {
    const s = sessionState(ist("2026-12-02T08:45:00"));
    expect(s.phase).toBe("before");
    expect(s.text).toBe("Trading hours start at 09:15, in 30 min.");
    expect(s.frac).toBe(0);
  });

  it("tracks progress through trading hours", () => {
    const s = sessionState(ist("2026-12-02T12:22:30"));
    expect(s.phase).toBe("trading");
    expect(s.time).toBe("12:22");
    expect(s.frac).toBeCloseTo(187 / 375);
    expect(s.text).toBe("In trading hours. The close is in 3 h 8 min.");
  });

  it("is after the close at 15:30 and on weekends", () => {
    expect(sessionState(ist("2026-12-02T15:30:00")).phase).toBe("after");
    expect(sessionState(ist("2026-12-05T11:00:00")).phase).toBe("weekend");
  });
});

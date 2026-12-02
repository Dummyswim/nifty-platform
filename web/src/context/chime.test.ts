import { describe, expect, it } from "vitest";
import { chime, setSoundOn, shouldRing, soundOn } from "./chime";

describe("chime", () => {
  it("rings at most once per 2 s", () => {
    expect(shouldRing(5000, 3000)).toBe(true);
    expect(shouldRing(4999, 3000)).toBe(false);
  });
  it("mute setting round-trips; no audio device is not an error", () => {
    const mem = new Map<string, string>();
    globalThis.localStorage = { getItem: (k: string) => mem.get(k) ?? null, setItem: (k: string, v: string) => void mem.set(k, v) } as Storage;
    expect(soundOn()).toBe(true);
    setSoundOn(false);
    expect(soundOn()).toBe(false);
    setSoundOn(true);
    expect(() => chime()).not.toThrow(); // vitest has no AudioContext
  });
});

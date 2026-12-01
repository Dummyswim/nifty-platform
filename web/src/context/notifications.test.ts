import { beforeEach, describe, expect, it } from "vitest";
import { type Note, addNote, sortedNotes, useNotes } from "./notifications";

const note = (id: string, t: number): Note => ({ id, rule: "iv", level: "borderline", title: `T${id}`, body: "b", t, replay: false });

describe("notes", () => {
  beforeEach(() => useNotes.getState().clear());

  it("newest first, capped", () => {
    let l: Note[] = [];
    for (let i = 0; i < 5; i++) l = addNote(l, note(String(i), 100 + i), 3);
    expect(l.map((x) => x.id)).toEqual(["4", "3", "2"]);
  });

  it("drawer order is by market time, newest first", () => {
    expect(sortedNotes([note("a", 100), note("b", 300), note("c", 200)]).map((x) => x.id)).toEqual(["b", "c", "a"]);
  });

  it("remove one, clear all, unseen count", () => {
    const s = useNotes.getState();
    s.add(note("a", 1));
    s.add(note("b", 2));
    expect(useNotes.getState().unseen).toBe(2);
    useNotes.getState().markSeen();
    expect(useNotes.getState().unseen).toBe(0);
    useNotes.getState().remove("a");
    expect(useNotes.getState().items.map((x) => x.id)).toEqual(["b"]);
    useNotes.getState().clear();
    expect(useNotes.getState().items).toEqual([]);
  });

  it("saved for the next page load", () => {
    const mem = new Map<string, string>();
    globalThis.localStorage = { getItem: (k: string) => mem.get(k) ?? null, setItem: (k: string, v: string) => void mem.set(k, v) } as Storage;
    useNotes.getState().add(note("x", 5));
    const saved = JSON.parse(localStorage.getItem("nifty.notifications") ?? "{}") as { items: Note[] };
    expect(saved.items.map((x) => x.id)).toEqual(["x"]);
  });
});

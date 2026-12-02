import { create } from "zustand";
import { chime } from "./chime";
import { type Note, useNotes } from "./notifications";

/** One app-wide pop-up stack (top right): newest first, at most MAX, each closes after LIFE_MS. */
export interface Popup { id: string; rule: Note["rule"]; level: string; title: string; body: string }

export const MAX = 3;
export const LIFE_MS = 60_000;
const timers = new Map<string, ReturnType<typeof setTimeout>>();

interface Popups {
  items: Popup[];
  close: (id: string) => void;
}

export const usePopups = create<Popups>((set) => ({
  items: [],
  close: (id) => {
    clearTimeout(timers.get(id));
    timers.delete(id);
    set((s) => ({ items: s.items.filter((x) => x.id !== id) }));
  },
}));

/** Show pop-ups and keep each in the notification drawer (`t` = market time, `replay` = not live). */
export function raise(ps: (Popup & { t: number; replay: boolean })[]): void {
  if (!ps.length) return;
  const { close } = usePopups.getState();
  if (ps.some((p) => !timers.has(p.id))) chime(); // something new is about to show
  for (const p of ps) {
    useNotes.getState().add({ id: p.id, rule: p.rule, level: p.level, title: p.title, body: p.body, t: p.t, replay: p.replay });
    if (timers.has(p.id)) continue; // already on screen
    timers.set(p.id, setTimeout(() => close(p.id), LIFE_MS));
  }
  usePopups.setState((s) => {
    const fresh = ps.filter((p) => !s.items.some((x) => x.id === p.id)).map(({ t: _t, replay: _r, ...p }) => p);
    const items = [...fresh.reverse(), ...s.items].slice(0, MAX);
    for (const id of [...timers.keys()]) if (!items.some((x) => x.id === id)) { clearTimeout(timers.get(id)); timers.delete(id); }
    return { items };
  });
}

import { create } from "zustand";

/** One pop-up that was shown, kept for the notification drawer. */
export interface Note {
  id: string;
  rule: "iv" | "oi" | "zone" | "orb" | "nvs" | "state" | "flow";
  level: string;
  title: string;
  body: string;
  /** market time of the state that raised it, UTC epoch seconds */
  t: number;
  /** raised while replaying history, not live */
  replay: boolean;
}

export const NOTES_MAX = 200;
const KEY = "nifty.notifications";

/** Newest first (by market time, then arrival), capped. */
export function addNote(list: Note[], n: Note, max = NOTES_MAX): Note[] {
  return [n, ...list.filter((x) => x.id !== n.id)].slice(0, max);
}

/** Drawer order: newest market time first; equal times keep arrival order. */
export const sortedNotes = (list: Note[]): Note[] => [...list].sort((a, b) => b.t - a.t);

function load(): { items: Note[]; unseen: number } {
  try {
    const v = JSON.parse(localStorage.getItem(KEY) ?? "null") as { items?: Note[]; unseen?: number } | null;
    if (v && Array.isArray(v.items)) return { items: v.items.slice(0, NOTES_MAX), unseen: Math.max(0, Number(v.unseen) || 0) };
  } catch {
    /* private window or corrupt value: start empty */
  }
  return { items: [], unseen: 0 };
}

interface Notes {
  items: Note[];
  /** notes added since the drawer was last opened */
  unseen: number;
  add: (n: Note) => void;
  remove: (id: string) => void;
  clear: () => void;
  markSeen: () => void;
}

export const useNotes = create<Notes>((set) => ({
  ...load(),
  add: (n) => set((s) => ({ items: addNote(s.items, n), unseen: Math.min(s.unseen + 1, NOTES_MAX) })),
  remove: (id) => set((s) => ({ items: s.items.filter((x) => x.id !== id) })),
  clear: () => set({ items: [], unseen: 0 }),
  markSeen: () => set({ unseen: 0 }),
}));

useNotes.subscribe((s) => {
  try {
    localStorage.setItem(KEY, JSON.stringify({ items: s.items, unseen: s.unseen }));
  } catch {
    /* storage full or blocked: the drawer still works for this page */
  }
});

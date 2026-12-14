import type { TrendState } from "../api/schemas";
import { step, type Track } from "./alerts";
import { fmtOi, hhmm, plus } from "./format";

/** Writer flows beside the price state (display only): what option open interest did near spot.
 * UP = put OI added or call OI removed; DOWN = call OI added or put OI removed. OI cannot say who
 * started a trade, so "writers" is a reading convention. Describes the present; never predicts. */
export type Writers = NonNullable<TrendState["writers"]>;
type Flow = Writers["recent"];

/** A changed lean pops up at most once per this many seconds. */
export const LEAN_GAP_S = 1800;

export const leanWord = (lean: number): string => (lean > 0 ? "▲ UP" : lean < 0 ? "▼ DOWN" : "–");

const qty = (v: number) => (Math.round(v / 1e3) === 0 ? "0" : fmtOi(v));
const delta = (v: number | null | undefined) => (v == null ? "–" : Math.round(v / 1e3) === 0 ? "0" : `${v > 0 ? "+" : "−"}${fmtOi(Math.abs(v))}`);
const sides = (f: Flow) => `puts +${qty(f.put_added)} −${qty(f.put_removed)} · calls +${qty(f.call_added)} −${qty(f.call_removed)}`;
const share = (f: Flow) => (f.size_pct == null ? null : `${f.size_pct < 10 ? f.size_pct.toFixed(1) : Math.round(f.size_pct)}% of OI`);
const strike = (k: number) => k.toLocaleString("en-US", { maximumFractionDigits: 2 });

function priceWords(w: Writers): string | null {
  if (w.price_move_pts == null) return null;
  const move = plus(w.price_move_pts);
  if (w.vs_price === "with") return `with price ${move}`;
  if (w.vs_price === "against") return `against price ${move}, ${w.against_min} min`;
  return `price ${move}`;
}

/** Hover help for the two writer lines. */
export const WRITERS_HELP = "Open interest near spot: + added, − removed, weighted by nearness to spot. UP = puts added or calls removed; DOWN = calls added or puts removed. % = the net change as a share of the open interest near spot. Shown beside the price state; it never changes it.";

/** Writers 30m ▲ UP: puts +11.3M −1.6M · calls +5.5M −7.8M · 26% of OI · with price +79
 * (the window is shorter early in the session; quantities are weighted by nearness to spot). */
export function writersLine(w: Writers): string {
  if (w.na_reason) return `Writers n/a: ${w.na_reason}`;
  const parts = [sides(w.recent), share(w.recent), priceWords(w)].filter(Boolean);
  return `Writers ${w.recent_min}m ${leanWord(w.recent.lean)}: ${parts.join(" · ")}`;
}

/** Writers today ▼ DOWN: puts +3.0M −800K · calls +12.0M −900K · 30% of OI · futures short buildup. */
export function todayLine(w: Writers, futBuild?: string | null): string | null {
  if (w.na_reason) return null;
  const parts = [sides(w.day), share(w.day), futBuild ? `futures ${futBuild}` : null].filter(Boolean);
  return `Writers today ${leanWord(w.day.lean)}: ${parts.join(" · ")}`;
}

/** Built today: CE 25,800 (+2.4M) · PE 25,500 (+5.8M): per side, the out-of-the-money strike
 * with the most OI added since the open. */
export function builtLine(w: Writers): string | null {
  const one = (name: "CE" | "PE", b: Writers["resistance"]) => (b ? `${name} ${strike(b.strike)} (${delta(b.added)})` : null);
  const parts = [one("CE", w.resistance), one("PE", w.support)].filter(Boolean);
  return parts.length ? `Built today: ${parts.join(" · ")}` : null;
}

export interface StrikeCell { text: string; dir: "up" | "down" | undefined }
export interface StrikeRow { strike: string; atm: boolean; ceRecent: StrikeCell; ceDay: StrikeCell; peDay: StrikeCell; peRecent: StrikeCell }

/** OI change per strike near spot, low to high; call OI added reads DOWN, put OI added reads UP. */
export function strikeRows(w: Writers, spot: number): StrikeRow[] {
  const cell = (v: number | null | undefined, call: boolean): StrikeCell => {
    const sign = v == null || Math.round(v / 1e3) === 0 ? 0 : Math.sign(v) * (call ? -1 : 1);
    return { text: delta(v), dir: sign > 0 ? "up" : sign < 0 ? "down" : undefined };
  };
  const atm = w.levels.reduce<number | null>((best, l) => (best === null || Math.abs(l.strike - spot) < Math.abs(best - spot) ? l.strike : best), null);
  return w.levels.map((l) => ({
    strike: strike(l.strike), atm: l.strike === atm,
    ceRecent: cell(l.ce_recent, true), ceDay: cell(l.ce_day, true), peDay: cell(l.pe_day, false), peRecent: cell(l.pe_recent, false),
  }));
}

/** Pop-up / bell text for a writer lean. */
export function flowAlert(w: Writers, t: number): { title: string; body: string } {
  const lean = w.recent.lean;
  const head = lean > 0 ? "▲ Writers lean UP" : lean < 0 ? "▼ Writers lean DOWN" : "– Writers: no lean";
  const size = share(w.recent);
  const what = `Last ${w.recent_min} min near spot: ${sides(w.recent)}${size ? ` (${size} near spot)` : ""}.`;
  const why = lean > 0 ? " Mostly put OI added or call OI removed." : lean < 0 ? " Mostly call OI added or put OI removed." : " Not one-sided, or too small to count.";
  const move = w.price_move_pts == null ? "" : ` Price ${plus(w.price_move_pts)} over the same minutes`;
  const vs = !move ? "" : w.vs_price === "with" ? `${move}: writers are with the move.` : w.vs_price === "against" ? `${move}: writers are against the move.` : `${move}.`;
  return { title: `${head} · ${hhmm(t)}`, body: `${what}${why}${vs}` };
}

/** Writer pop-up decision. No reading and a window that is not full yet are skipped; the first
 * full reading is a silent baseline; afterwards a changed lean fires, at most one per LEAN_GAP_S. */
export function leanStep(prev: Track | undefined, w: Writers | null | undefined, t: number, windowMin: number): { track: Track | undefined; fire: boolean } {
  if (!w || w.na_reason || w.recent_min < windowMin) return { track: prev, fire: false };
  const key = String(w.recent.lean);
  if (!prev) return { track: { key, lastAt: t - LEAN_GAP_S }, fire: false };
  return step(prev, key, t, LEAN_GAP_S);
}

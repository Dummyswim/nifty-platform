/** "What to buy" badge (pure). The strike comes from GET /options/suggest (the option that moves about
 *  half a point per Nifty point); the signal from NVS (BUY/SELL signals), Balu (buy/sell pressure alerts) or
 *  Balu v3 (BUY/SELL signals with stop and target; its NO TRADE alerts show their reason instead).
 *  Visible text stays jargon-free. */

import type { EventsOut, SuggestOut } from "../api/schemas";

export const PREF = "chart.show_buy_hint";

/** `detail`: stop/target line (Balu v3); `noTrade`: the plain reason a Balu v3 setup was skipped. */
export interface Signal { id: string; t: number; side: 1 | -1; detail?: string; noTrade?: string }

/** Confirmed long/short signals of NVS, Balu and Balu v3 (plus v3's NO TRADE notes), oldest first. */
export function signalsOf(nvs: EventsOut | undefined, balu: EventsOut | undefined, v3?: EventsOut): Signal[] {
  const out: Signal[] = [];
  for (const e of nvs?.events ?? []) {
    const s = e.payload?.side;
    if (e.event_type === "signal" && e.confirmed_or_provisional === "confirmed" && (s === "BUY" || s === "SELL"))
      out.push({ id: e.event_id, t: Date.parse(e.bar_start_utc) / 1000, side: s === "BUY" ? 1 : -1 });
  }
  for (const e of balu?.events ?? []) {
    const k = e.payload?.kind;
    if (e.event_type === "alert" && e.confirmed_or_provisional === "confirmed" && (k === "press_buy" || k === "press_sell"))
      out.push({ id: e.event_id, t: Date.parse(e.bar_start_utc) / 1000, side: k === "press_buy" ? 1 : -1 });
  }
  for (const e of v3?.events ?? []) {
    if (e.confirmed_or_provisional !== "confirmed") continue;
    const p = e.payload ?? {};
    const side = p.side === "BUY" ? 1 : p.side === "SELL" ? -1 : null;
    if (side === null) continue;
    const t = Date.parse(e.bar_start_utc) / 1000;
    if (e.event_type === "signal") out.push({ id: e.event_id, t, side, detail: typeof p.text === "string" ? p.text : undefined });
    else if (e.event_type === "alert" && p.kind === "no_trade") out.push({ id: e.event_id, t, side, noTrade: String(p.reason ?? "") });
  }
  return out.sort((a, b) => a.t - b.t);
}

const istDay = (t: number) => Math.floor((t + 19800) / 86400);

/** The newest signal on the same IST day as `now` (null = none today). */
export function latestToday(sigs: Signal[], now: number): Signal | null {
  const last = sigs.length ? sigs[sigs.length - 1]! : null;
  return last && istDay(last.t) === istDay(now) ? last : null;
}

const rupees = (x: number) => `₹${x.toLocaleString("en-IN", { maximumFractionDigits: x < 10 ? 1 : 0 })}`;

/** "Buy 25,550 CE at about ₹118"; null when no option qualifies on that side. */
export function buyText(side: 1 | -1, s: SuggestOut | undefined): string | null {
  const p = side === 1 ? s?.ce : s?.pe;
  if (!p) return null;
  return `Buy ${p.strike.toLocaleString("en-IN")} ${side === 1 ? "CE" : "PE"} at about ${rupees(p.premium)}`;
}

export function meltLevel(side: 1 | -1, s: SuggestOut | undefined): "amber" | "red" | null {
  const lv = (side === 1 ? s?.ce : s?.pe)?.level;
  return lv === "amber" || lv === "red" ? lv : null;
}

export const MELT_TEXT = "Losing value fast today: take profit quickly or skip";
export const TIP =
  "Why this one: it rises about ₹0.5 for every 1 point Nifty moves your way, and it is not too costly. " +
  "Late in the day and on expiry day it loses value faster, even if Nifty does not move.";

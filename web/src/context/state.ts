import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import type { StateSeriesOut, TrendState } from "../api/schemas";
import { writersLine } from "./flow";
import { hhmm } from "./format";

/** C23 price-first state (display only): words for the box, pop-ups and bell. Price alone sets the
 * state. Describes the present and the state's own conditions; never predicts. */

export const STATE_LABEL: Record<string, string> = {
  BULLISH: "BULLISH",
  BEARISH: "BEARISH",
  NO_CLEAR_DIRECTION: "NO CLEAR DIRECTION",
};
const ARROW: Record<string, string> = { BULLISH: "▲", BEARISH: "▼", NO_CLEAR_DIRECTION: "–" };
/** Minutes a raw state must last before the bell logs it (1–2 minute flicker stays out). */
export const BELL_MIN = 3;

const lvl = (x: number) => x.toLocaleString("en-US", { maximumFractionDigits: 0 });

/** BEARISH / NO CLEAR DIRECTION · stand aside. */
export function stateWords(st: string): string {
  const l = STATE_LABEL[st] ?? st;
  return st === "NO_CLEAR_DIRECTION" ? `${l} · stand aside` : l;
}

/** Minutes the raw state has lasted at this state's minute (the minute itself included). */
export const rawMinutes = (s: TrendState) => Math.round((s.t - s.raw_since) / 60) + 1;

/** First box line: ▼ BEARISH · since 10:12, plus → BULLISH (new, 3 min) while unconfirmed. */
export function stateLine(s: TrendState): string {
  const head = `${ARROW[s.state] ?? ""} ${stateWords(s.state)} · since ${hhmm(s.state_since)}`;
  return s.raw_state !== s.state ? `${head}  → ${STATE_LABEL[s.raw_state] ?? s.raw_state} (new, ${rawMinutes(s)} min)` : head;
}

function checkWords(s: TrendState): string[] {
  const c = s.checks;
  const out: string[] = [];
  out.push(s.vwap == null ? "VWAP n/a" : `${c.vwap === 1 ? "above" : c.vwap === -1 ? "below" : "at"} VWAP ${lvl(s.vwap)}`);
  if (s.range_high == null || s.range_low == null) out.push("range forming");
  else out.push(c.range === 1 ? `above range ${lvl(s.range_high)}` : c.range === -1 ? `below range ${lvl(s.range_low)}` : `inside range ${lvl(s.range_low)}–${lvl(s.range_high)}`);
  out.push(s.prev_close == null ? "prev close n/a" : `${c.prev_close === 1 ? "above" : c.prev_close === -1 ? "below" : "at"} prev close ${lvl(s.prev_close)}`);
  return out;
}

const TREND: Record<string, string> = { UP: "▲ UP", DOWN: "▼ DOWN", MIXED: "MIXED", "n/a": "n/a" };

/** `Price ▼ DOWN: below VWAP 25,690 · below range 25,723 · below prev close 25,670`. */
export const priceLine = (s: TrendState): string => `Price ${TREND[s.price_trend] ?? s.price_trend}: ${checkWords(s).join(" · ")}`;

/** Pop-up / bell text for a state. `forming`: a raw state not confirmed yet (bell only). */
export function stateAlert(s: TrendState, st: string, forming = false): { title: string; body: string } {
  const title = `${ARROW[st] ?? ""} ${stateWords(st)}${forming ? " (forming)" : ""} · ${hhmm(s.t)}`;
  const writers = s.writers && !s.writers.na_reason ? ` ${writersLine(s.writers)}.` : "";
  const tail = st === "NO_CLEAR_DIRECTION" ? " Price has no clear direction: stand aside." : "";
  return { title, body: `${priceLine(s)}.${writers}${tail}` };
}

export interface BellSeen { raw: string; day: string; t: number }

const istDay = (t: number) => new Date((t + 19800) * 1000).toISOString().slice(0, 10);

/** Bell-only log of raw-state changes: the first state seen (or a jump back / new day) is a silent
 * baseline; afterwards a different raw state is logged once it has lasted BELL_MIN minutes. */
export function bellStep(prev: BellSeen | undefined, s: TrendState): { next: BellSeen; log: boolean } {
  const day = istDay(s.t);
  if (!prev || s.t < prev.t || day !== prev.day) return { next: { raw: s.raw_state, day, t: s.t }, log: false };
  if (s.raw_state !== prev.raw && rawMinutes(s) >= BELL_MIN) return { next: { raw: s.raw_state, day, t: s.t }, log: true };
  return { next: { ...prev, t: s.t }, log: false };
}

/** State at the replay cursor: as `pickState` (a state keyed by bar start is known at bar end). */
/** One line for a NIFTY option pane: `NIFTY ▲ BULLISH · favours CE · CE IV 17.0 RICH`. The state is
 * NIFTY's (C23, display only); a direction "favours" the option on its side, else "against". */
export function optionLine(s: TrendState | null, side: "CE" | "PE", iv?: { iv?: number | null; verdict?: string | null }): string | null {
  if (!s) return null;
  const parts = [`NIFTY ${ARROW[s.state] ?? ""} ${STATE_LABEL[s.state] ?? s.state}`];
  if (s.state === "BULLISH" || s.state === "BEARISH") {
    const fav = s.state === "BULLISH" ? "CE" : "PE";
    parts.push(fav === side ? `favours ${side}` : `against this ${side}`);
  } else parts.push("stand aside");
  if (s.raw_state !== s.state) parts.push(`→ ${STATE_LABEL[s.raw_state] ?? s.raw_state} (new, ${rawMinutes(s)} min)`);
  if (iv?.iv != null) parts.push(`${side} IV ${iv.iv.toFixed(1)}${iv.verdict ? ` ${iv.verdict}` : ""}`);
  return parts.join(" · ");
}

export function pickTrend(series: TrendState[], cursor: number | null): TrendState | null {
  if (cursor === null) return series[series.length - 1] ?? null;
  let found: TrendState | null = null;
  for (const s of series) {
    if (s.t + 60 > cursor) break;
    found = s;
  }
  return found;
}

/** Live polls every 15 s (server picks today); History fetches once for `date`. */
export function useMarketState(live: boolean, date: string | undefined, enabled = true): { data?: StateSeriesOut; error?: unknown } {
  const q = useQuery({
    queryKey: ["context-state", date ?? null, live],
    queryFn: () => api<StateSeriesOut>(`/context/state?underlying=NIFTY${!live && date ? `&date=${date}` : ""}`),
    enabled,
    refetchInterval: live ? 15_000 : false,
  });
  return { data: q.data, error: q.error };
}

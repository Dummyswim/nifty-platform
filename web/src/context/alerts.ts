import type { ContextState } from "../api/schemas";
import { hhmm, signed } from "./format";

export type Level = "na" | "early" | "none" | "borderline" | "against" | "vix_low" | "overpriced" | "iv_na" | "other" | "confirming" | "signal";
export type Dir = -1 | 0 | 1;

/** Plain level of one rule's state. Score >0 is PUT selling (UP), <0 is CALL selling (DOWN). */
export function ruleLevel(s: ContextState, wMin: number): { level: Level; dir: Dir } {
  if (s.na_reason || s.w_day == null) return { level: "na", dir: 0 };
  const sgn = Math.sign(s.w_day) as Dir;
  if (s.bias === "BULLISH") return { level: "signal", dir: 1 };
  if (s.bias === "BEARISH") return { level: "signal", dir: -1 };
  const r = s.no_bias_reason ?? "";
  const lc = r.toLowerCase();
  if (lc.startsWith("before")) return { level: "early", dir: sgn };
  if (lc.includes("15m writing opposes")) return { level: "against", dir: sgn };
  if (lc.includes("vix not high")) return { level: "vix_low", dir: sgn };
  if (lc.includes("ce rich") || lc.includes("pe rich")) return { level: "overpriced", dir: sgn };
  if (lc.startsWith("confirming")) return { level: "confirming", dir: sgn };
  const a = Math.abs(s.w_day);
  if (lc.includes("iv n/a") && a >= 0.8 * wMin) return { level: "iv_na", dir: sgn };
  if (r && !lc.startsWith("writing <") && a >= 0.8 * wMin) return { level: "other", dir: sgn };
  return { level: a >= 0.8 * wMin && a < wMin ? "borderline" : "none", dir: sgn };
}

/** Direction a box line shows: none while the score is under the borderline (0.8 x cut-off),
 * so a weak score does not read UP/DOWN while the Sellers line says no side. */
export function shownDir(s: ContextState, wMin: number): Dir {
  const { level, dir } = ruleLevel(s, wMin);
  return level === "signal" || Math.abs(s.w_day ?? 0) >= 0.8 * wMin ? dir : 0;
}

export const dirLabel = (dir: Dir): string => (dir > 0 ? "▲ UP" : dir < 0 ? "▼ DOWN" : "—");

/** Box-line suffix after the score; empty when the existing text already says it. */
export function shortState(level: Level, s: ContextState): string {
  const r = s.no_bias_reason ?? "";
  switch (level) {
    case "early": return r || "before 09:30";
    case "none": return "no clear side";
    case "borderline": return "borderline";
    case "against": return "15m selling against";
    case "vix_low": return "VIX low";
    case "overpriced": return /pe rich/i.test(r) ? "PE overpriced" : "CE overpriced";
    case "iv_na": return /pe/i.test(r) ? "PE IV n/a" : "CE IV n/a";
    case "other": return r;
    case "confirming": return r;
    default: return "";
  }
}

const cut = (w: number) => String(Number(w.toPrecision(6)));

export function alertText(rule: "iv" | "oi", s: ContextState, wMin: number, lv: { level: Level; dir: Dir }): { title: string; body: string } {
  const { level, dir } = lv;
  const up = dir > 0;
  const side = dir > 0 ? "UP" : dir < 0 ? "DOWN" : "no side";
  const arrow = dir > 0 ? "▲" : dir < 0 ? "▼" : "—";
  const w = s.w_day ?? 0;
  const score = signed(w, 2);
  const abs = signed(Math.abs(w), 2);
  const cutBare = cut(wMin);
  const cutoff = `${cutBare} cut-off`;
  const selling = dir > 0 ? "PUT selling" : dir < 0 ? "CALL selling" : "Selling";
  const lead = up ? "calls" : "puts";
  const buy = up ? "CE" : "PE";
  const buySide = up ? s.ce : s.pe;
  const headline: Record<Level, string> = {
    na: "No reading",
    early: "Too early",
    none: "No clear side",
    borderline: `Leaning ${side}`,
    against: `Day leans ${side} · dip`,
    vix_low: `Sellers lean ${side} · VIX low`,
    overpriced: `Sellers lean ${side} · ${lead} overpriced`,
    iv_na: `Sellers lean ${side} · price check missing`,
    other: `Sellers lean ${side} · not confirmed`,
    confirming: `Confirming ${side}`,
    signal: `BUY ${buy}`,
  };
  const bodies: Record<Level, string> = {
    na: "There is not enough option data for this rule right now.",
    early: `The market opened recently, so the rule waits for enough data before it gives a side. Score ${score}, cut-off ${cutBare}.`,
    none: `Score ${score} against the ${cutoff}: no bias yet, so no clear side to lean on.`,
    borderline: `${selling} ${abs}, just under the ${cutoff}: borderline. Sellers lean ${side}; not confirmed yet.`,
    against: `The day leans ${side} (${score}), but in the last 15 minutes sellers sold ${up ? "calls" : "puts"}: a short-term dip. The day isn't ${up ? "bearish" : "bullish"}; wait for it to line up again.`,
    vix_low: Math.abs(w) >= wMin
      ? `${selling} ${abs} is past the ${cutoff}, so sellers lean ${side}, but VIX is not high. Moves tend to be small; wait for VIX to rise.`
      : `${selling} ${abs} is now under the ${cutoff}, so the ${side} lean is fading, and VIX is not high. Wait for a clearer picture.`,
    overpriced: `Sellers lean ${side} (${score}), but ${lead} are overpriced (IV ${buySide.iv != null ? buySide.iv.toFixed(1) : "n/a"} vs VIX ${s.vix != null ? s.vix.toFixed(1) : "n/a"}). Expect big swings; use smaller size.`,
    iv_na: `Sellers lean ${side} (${score}), but the ${buy} price (IV) is missing, so the price check can't run; no buy setup yet.`,
    other: `Sellers lean ${side} (${score}), but not every check is met${s.no_bias_reason ? ` (${s.no_bias_reason})` : ""}; no buy setup yet.`,
    confirming: `${selling} ${abs} is past the ${cutoff}: sellers lean ${side}. Waiting for the next checks to confirm${s.no_bias_reason ? ` (${s.no_bias_reason})` : ""}.`,
    signal: `All checks pass: sellers lean ${side}, VIX high, ${lead} fairly priced. Buy-${buy} setup${s.bias_since != null ? ` since ${hhmm(s.bias_since)}` : ""}.`,
  };
  const label = rule === "iv" ? "OI+IV" : "Raw OI";
  return { title: `${arrow} ${headline[level]} · ${label} · ${hhmm(s.t)}`, body: bodies[level] };
}

export interface Track { key: string; lastAt: number }

/** Pop-up decision: silent baseline, then fire on a changed key once the cool-down has passed. */
export function step(prev: Track | undefined, key: string, t: number, cooldownS = 300): { track: Track | undefined; fire: boolean } {
  if (key.startsWith("na:")) return { track: prev, fire: false };
  if (!prev) return { track: { key, lastAt: t }, fire: false };
  if (key !== prev.key && t - prev.lastAt >= cooldownS) return { track: { key, lastAt: t }, fire: true };
  return { track: prev, fire: false };
}

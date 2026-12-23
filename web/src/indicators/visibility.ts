import type { El } from "../overlay/pick";

type Bag = Record<string, unknown>;
const off = (v: unknown) => v === false;

const NVS_BANDS = new Set(["buy_near", "buy_far", "sell_near", "sell_far"]);
const NVS_LEVELS = new Set(["stop", "target"]);

/** Should this engine plot be drawn? `ui` = the display switches, `params` = engine params. */
export function plotVisible(engineId: string, plot: string, ui: Bag, params: Bag): boolean {
  if (engineId === "pine.nvs_scalper") {
    if (NVS_BANDS.has(plot)) return !off(ui.show_bands);
    if (NVS_LEVELS.has(plot)) return !off(ui.show_levels);
    if (plot === "ema_fast" || plot === "ema_slow") return !off(ui.show_ema);
  }
  if (engineId === "pine.balu_zone") {
    if (plot === "golden" || plot === "gold_val") return !off(ui.show_gold);
    if (plot === "moving_line" || plot === "moving_line_raw") return !off(ui.show_cvd);
    if (plot === "or_high" || plot === "or_low") return !off(params.show_key_levels) && !off(params.kl_or);
  }
  if (engineId === "pine.ladder_zones") {
    if (plot === "daily_pivot") return !off(ui.show_daily_pivot);
    if (plot === "weekly_pivot") return !off(ui.show_weekly_pivot);
    if (plot === "weekly_open") return !off(ui.show_weekly_open);
  }
  if (engineId === "pine.fut_vwap") {
    if (plot === "vwap" || plot === "twap") return !off(ui.show_vwap);
    if (plot === "mvwap") return !off(ui.show_mvwap);
  }
  if (engineId === "pine.flow_candles" && plot === "delta") return ui.show_delta === true;
  // every engine that colours candles has this switch, so only one of them needs to do it
  if (plot === "flow_color") return !off(ui.show_colors);
  return true;
}

/** The overlay to draw, or null when its display switch is off (zone labels lose their text). */
export function overlayFor(engineId: string, el: El, ui: Bag, params: Bag): El | null {
  if (engineId === "pine.nvs_scalper") {
    if (el.id.endsWith(":stop") || el.id.endsWith(":target")) return off(ui.show_levels) ? null : el;
    if (el.id.endsWith(":exit")) return off(ui.show_exit_labels) ? null : el;
    if (el.id.endsWith(":signal") || el.id.endsWith(":entry")) return off(ui.show_labels) ? null : el;
  }
  if (engineId === "research.balu_v3" && /^z\d+$/.test(el.id)) {
    if (off(ui.show_zones)) return null;
    return off(ui.show_zone_lbl) ? { ...el, text: null } : el;
  }
  if (engineId === "pine.balu_zone") {
    if (/^z\d+$/.test(el.id)) {
      if (off(ui.show_zones)) return null;
      return off(ui.show_zone_lbl) ? { ...el, text: null } : el;
    }
    if (el.id.startsWith("kl:")) return off(params.show_key_levels) ? null : el;
  }
  if (engineId === "pine.flow_candles" && el.id.endsWith(":bubble")) {
    if (off(ui.show_bubbles)) return null;
    const key = el.style.role === "buy" ? "color_bubble_buy" : "color_bubble_sell";
    const c = ui[key];
    return typeof c === "string" ? { ...el, style: { ...el.style, color: c } } : el;
  }
  if (engineId === "research.scalp_map" && el.id.startsWith("nt:") && off(ui.show_rejected)) return null;
  // display only (the setup still reacts at FVGs): a hidden box becomes a dotted line at the gap's middle
  if (engineId === "research.scalp_map" && el.id.startsWith("fvg:") && off(ui.show_fvg)) {
    const top = typeof el.meta.top === "number" ? el.meta.top : el.p0;
    const bot = typeof el.meta.bot === "number" ? el.meta.bot : (el.p1 ?? el.p0);
    if (top === null || bot === null) return null;
    return { ...el, kind: "hline", p0: (top + bot) / 2, p1: null, style: { ...el.style, dashed: false, dotted: true } };
  }
  if (engineId === "pine.zone_reader") {
    if (el.id.startsWith("zr:read:")) return off(ui.show_labels) ? null : el;
    if (el.id.startsWith("zr:pat:")) return off(ui.show_patterns) ? null : el;
  }
  return el;
}

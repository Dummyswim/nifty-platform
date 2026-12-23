import { describe, expect, it } from "vitest";
import type { El } from "../overlay/pick";
import { overlayFor, plotVisible } from "./visibility";

const el = (id: string): El => ({ id, ver: 0, deleted: false, avail: 0, kind: "zone", t0: 0, t1: null, p0: 1, p1: 0, style: {}, text: "Supply", meta: {} });

describe("indicator display switches", () => {
  it("flow candles and futures VWAP switches", () => {
    expect(plotVisible("pine.flow_candles", "flow_color", {}, {})).toBe(true);
    expect(plotVisible("pine.flow_candles", "flow_color", { show_colors: false }, {})).toBe(false);
    expect(plotVisible("pine.flow_candles", "delta", {}, {})).toBe(false); // off unless asked
    expect(plotVisible("pine.flow_candles", "delta", { show_delta: true }, {})).toBe(true);
    expect(plotVisible("pine.fut_vwap", "twap", { show_vwap: false }, {})).toBe(false);
    expect(plotVisible("pine.fut_vwap", "mvwap", { show_mvwap: false }, {})).toBe(false);
    const b = { ...el("flow:2026-12-01T04:00:00+00:00:bubble"), kind: "marker" as const };
    expect(overlayFor("pine.flow_candles", b, { show_bubbles: false }, {})).toBeNull();
    expect(overlayFor("pine.flow_candles", b, {}, {})).toBe(b);
    const sell = { ...b, style: { role: "sell" } };
    expect(overlayFor("pine.flow_candles", sell, { color_bubble_sell: "#ff00ff" }, {})?.style.color).toBe("#ff00ff");
  });

  it("zone reader: colours, readings and patterns switch off separately; the scalp map's colours too", () => {
    expect(plotVisible("pine.zone_reader", "flow_color", {}, {})).toBe(true);
    expect(plotVisible("pine.zone_reader", "flow_color", { show_colors: false }, {})).toBe(false);
    expect(plotVisible("research.scalp_map", "flow_color", { show_colors: false }, {})).toBe(false);
    expect(plotVisible("research.scalp_map", "tl_sup", { show_colors: false }, {})).toBe(true);
    const fvg = { ...el("fvg:2026-12-01T04:00:00+00:00:d"), kind: "band" as const };
    const ob = el("ob:2026-12-01T04:00:00+00:00:d");
    const nt = { ...el("nt:2026-12-01T04:00:00+00:00"), kind: "marker" as const };
    expect(overlayFor("research.scalp_map", nt, {}, {})).toBe(nt);
    expect(overlayFor("research.scalp_map", nt, { show_rejected: false }, {})).toBeNull();
    expect(overlayFor("research.scalp_map", ob, { show_rejected: false }, {})).toBe(ob);
    expect(overlayFor("research.scalp_map", fvg, {}, {})).toBe(fvg);
    const line = overlayFor("research.scalp_map", { ...fvg, meta: { top: 110, bot: 100 }, style: { role: "demand", dashed: true } }, { show_fvg: false }, {});
    expect(line).toMatchObject({ kind: "hline", p0: 105, p1: null, style: { role: "demand", dotted: true, dashed: false } });
    expect(overlayFor("research.scalp_map", ob, { show_fvg: false }, {})).toBe(ob);
    const read = { ...el("zr:read:2026-12-01T04:00:00+00:00"), kind: "label" as const };
    const tag = { ...el("zr:pat:2026-12-01T04:00:00+00:00:M:tag"), kind: "marker" as const };
    expect(overlayFor("pine.zone_reader", read, { show_labels: false }, {})).toBeNull();
    expect(overlayFor("pine.zone_reader", tag, { show_labels: false }, {})).toBe(tag);
    expect(overlayFor("pine.zone_reader", tag, { show_patterns: false }, {})).toBeNull();
    expect(overlayFor("pine.zone_reader", read, { show_patterns: false }, {})).toBe(read);
  });

  it("hides Balu gold and moving lines, keeps others", () => {
    expect(plotVisible("pine.balu_zone", "golden", { show_gold: false }, {})).toBe(false);
    expect(plotVisible("pine.balu_zone", "moving_line", { show_cvd: false }, {})).toBe(false);
    expect(plotVisible("pine.balu_zone", "moving_line", {}, {})).toBe(true);
    expect(plotVisible("pine.balu_zone", "or_high", {}, { show_key_levels: false })).toBe(false);
    expect(plotVisible("pine.balu_zone", "or_high", {}, { kl_or: false })).toBe(false);
    expect(plotVisible("pine.ladder_zones", "weekly_pivot", { show_weekly_pivot: false }, {})).toBe(false);
    expect(plotVisible("pine.ladder_zones", "daily_pivot", { show_weekly_pivot: false }, {})).toBe(true);
  });
  it("hides NVS bands and levels", () => {
    expect(plotVisible("pine.nvs_scalper", "buy_near", { show_bands: false }, {})).toBe(false);
    expect(plotVisible("pine.nvs_scalper", "stop", { show_levels: false }, {})).toBe(false);
    expect(plotVisible("pine.nvs_scalper", "vwap", { show_bands: false }, {})).toBe(true);
  });
  it("zones: off hides them, labels off strips the text, key levels follow the param", () => {
    expect(overlayFor("pine.balu_zone", el("z5"), { show_zones: false }, {})).toBeNull();
    expect(overlayFor("pine.balu_zone", el("z5"), { show_zone_lbl: false }, {})?.text).toBeNull();
    expect(overlayFor("pine.balu_zone", el("z5"), {}, {})?.text).toBe("Supply");
    expect(overlayFor("pine.balu_zone", el("kl:PDH:2026-11-16"), {}, { show_key_levels: false })).toBeNull();
  });
  it("NVS labels and levels", () => {
    expect(overlayFor("pine.nvs_scalper", el("nvs:t:exit"), { show_exit_labels: false }, {})).toBeNull();
    expect(overlayFor("pine.nvs_scalper", el("nvs:t:signal"), { show_labels: false }, {})).toBeNull();
    expect(overlayFor("pine.nvs_scalper", el("nvs:t:stop"), { show_levels: false }, {})).toBeNull();
    expect(overlayFor("pine.nvs_scalper", el("nvs:t:stop"), {}, {})).not.toBeNull();
  });
});

describe("fut_vwap switches are independent", () => {
  it("VWAP (with its TWAP fallback) and MVWAP hide separately", () => {
    const vis = (ui: Record<string, unknown>) => ["vwap", "twap", "mvwap"].map((p) => plotVisible("pine.fut_vwap", p, ui, {}));
    expect(vis({})).toEqual([true, true, true]);
    expect(vis({ show_vwap: false })).toEqual([false, false, true]);
    expect(vis({ show_mvwap: false })).toEqual([true, true, false]);
  });
});

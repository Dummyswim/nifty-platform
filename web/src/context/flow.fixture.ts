import type { Writers } from "./flow";

/** Test data: one minute of writer flows (30-minute window full, leaning UP with price). */
export const flow = (o: Partial<Writers["recent"]> = {}): Writers["recent"] => ({ score: 0.87, size_pct: 6.04, put_added: 1_200_000, put_removed: 0, call_added: 200_000, call_removed: 300_000, lean: 1, ...o });

export function writers(o: Partial<Writers> = {}): Writers {
  return {
    day: flow({ score: -0.6, size_pct: 30.4, put_added: 3_000_000, put_removed: 800_000, call_added: 12_000_000, call_removed: 900_000, lean: -1 }),
    recent: flow(), recent_min: 30, price_move_pts: 79.4, vs_price: "with", against_min: 0,
    levels: [
      { strike: 25_750, ce_day: -260_000, pe_day: 5_810_000, ce_recent: -2_760_000, pe_recent: 2_230_000 },
      { strike: 25_800, ce_day: 2_350_000, pe_day: 1_920_000, ce_recent: 210_000, pe_recent: 0 },
      { strike: 25_850, ce_day: 1_600_000, pe_day: null, ce_recent: 270_000, pe_recent: null },
    ],
    resistance: { strike: 25_800, added: 2_350_000 }, support: { strike: 25_750, added: 5_810_000 }, edge: false, na_reason: null, ...o,
  };
}

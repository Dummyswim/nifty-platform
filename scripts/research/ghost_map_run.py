"""Run research.ghost_map (step 1a) at 3m over all stored NIFTY sessions and count what it reads
(descriptive; changes nothing). Checks the engine runs without error on real data.

Run: cd backend && ../.venv/bin/python ../scripts/research/ghost_map_run.py [--tf 3m]
"""

import argparse
import json
from collections import Counter

from nifty.cli import _find
from nifty.db.bars import read_bars
from nifty.db.fut_flow import fut_flow_for
from nifty.db.fut_volume import fut_volume_for
from nifty.db.session import get_engine
from nifty.engines.base import load_builtin_engines
from nifty.engines.ghost_map.state import PHASES
from nifty.engines.runner import run_batch
from nifty.timeutil import Calendar


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tf", default="3m")
    ap.add_argument("--params", default="{}", help="extra params (JSON)")
    a = ap.parse_args()
    load_builtin_engines()
    cal = Calendar.load()
    with get_engine().connect() as conn:
        ins = _find(conn, "NIFTY 50")
        assert ins is not None
        bars = read_bars(conn, ins.instrument_id, "1m", None, None)
        flow = fut_flow_for(conn, ins, bars, cal, "volume")
        vol = fut_volume_for(conn, ins, bars, cal, "volume")
    p = {"show_candles": True, "show_colors": True} | json.loads(a.params)
    r = run_batch("research.ghost_map", p, bars, a.tf, instrument=ins, calendar=cal,
                  fut_flow_1m=flow, proxy_volume_1m=vol)  # fmt: skip
    sess = sorted({cal.session_date(b.bar_start_utc) for b in bars})
    print(f"sessions {len(sess)} {sess[0]}..{sess[-1]}; chart bars {len(r.plots)}")
    assert r.panel is not None
    for row in r.panel["rows"]:
        print(f"  panel | {row['label']}: {row['value']}")
    ph = Counter(PHASES[int(q["phase"])] for _, q in r.plots if q["phase"] is not None)
    print("bars by phase:", dict(ph.most_common()))
    comp = Counter(o.meta.get("type") for o in r.overlays if o.id.startswith("gm:ov:"))
    print("compression days by type:", dict(comp), "of", len(sess))
    kinds = Counter(o.meta["rule"] for o in r.overlays)
    print("overlays by rule:", dict(sorted(kinds.items())))
    tags = Counter(str(o.text) for o in r.overlays if o.id.endswith(":tag"))
    print("M / W tags:", dict(tags.most_common()))
    cols = Counter(int(q["gm_color"]) for _, q in r.plots if q["gm_color"] is not None)
    print("coloured bars by code:", dict(cols))


if __name__ == "__main__":
    main()

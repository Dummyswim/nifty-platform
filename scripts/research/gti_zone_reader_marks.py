"""Descriptive count of pine.zone_reader's GTI marks on the stored NIFTY sessions (analysis only;
changes nothing in the engines or the DB). Report: docs/research/gti-zone-reader-marks.md.

Move = close N chart bars after the bar that completes a mark minus that bar's close, signed in the
mark's direction (M and short marks: down is positive), same session only. Stall marks have no
direction: their move is |move|. No costs, no held-out split: describes, does not test an edge.

Run: cd backend && ../.venv/bin/python ../scripts/research/gti_zone_reader_marks.py [--params JSON]
"""

import argparse
import json
import statistics as st
from collections import defaultdict
from typing import Any

from nifty.cli import _find
from nifty.db.bars import read_bars
from nifty.db.fut_flow import fut_flow_for
from nifty.db.fut_volume import fut_volume_for
from nifty.db.session import get_engine
from nifty.engines.base import load_builtin_engines
from nifty.engines.runner import run_batch
from nifty.timeutil import Calendar


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--params", default='{"stall_marks": true, "proxy_colors": true}')
    ap.add_argument("--tf", default="3m")
    a = ap.parse_args()
    load_builtin_engines()
    cal = Calendar.load()
    with get_engine().connect() as conn:
        ins = _find(conn, "NIFTY 50")
        assert ins is not None
        bars = read_bars(conn, ins.instrument_id, "1m", None, None)
        flow = fut_flow_for(conn, ins, bars, cal, "volume")
        vol = fut_volume_for(conn, ins, bars, cal, "volume")
    sess = sorted({cal.session_date(b.bar_start_utc) for b in bars})
    flow_sess = {cal.session_date(t) for t in (flow or {})}
    print(f"sessions {len(sess)} {sess[0]}..{sess[-1]}; with futures flow {len(flow_sess)}")
    r = run_batch("pine.zone_reader", json.loads(a.params), bars, a.tf, instrument=ins,
                  calendar=cal, proxy_volume_1m=vol, fut_flow_1m=flow)  # fmt: skip
    cb = r.bars
    end_idx = {b.bar_end_utc: i for i, b in enumerate(cb)}
    sd = [cal.session_date(b.bar_start_utc) for b in cb]
    closes = [b.close for b in cb]

    def fwd(i: int, n: int) -> float | None:
        j = i + n
        return None if j >= len(cb) or sd[j] != sd[i] else closes[j] - closes[i]

    groups: dict[str, list[tuple[int, float | None, float | None, bool]]] = defaultdict(list)
    labels: dict[str, int] = defaultdict(int)
    for o in r.overlays:
        m: dict[str, Any] = o.meta or {}
        if o.id.startswith("zr:read:"):
            labels["proxy" if m.get("proxy") else "flow"] += 1
            continue
        if o.kind != "marker" or not o.id.startswith("zr:pat:") or "rule" not in m:
            continue
        if "pattern" in m:
            key = m["pattern"] + (" FAKE" if m["fake"] else "")
            key += (" whale" if m.get("whale") else "") + (
                " shark" if m.get("shark") and not m["fake"] else ""
            )
            d = -1 if m["pattern"] == "M" else 1
        else:
            key, d = ("stall (any)" if m["rule"] == "T-08" else str(o.text)), int(m["d"])
        i = end_idx.get(o.avail_at_utc) if o.avail_at_utc else None
        if i is not None:
            groups[key].append((d, fwd(i, 5), fwd(i, 10), sd[i] in flow_sess))
    print("read labels:", dict(labels))
    for n in (5, 10):
        base = [abs(x) for i in range(len(cb)) if (x := fwd(i, n)) is not None]
        print(f"baseline mean |move| {n} bars {st.mean(base):.1f} pts")
    print("| mark | n | per session | in flow sessions | move 5 | > 0 | move 10 | > 0 |")
    for k, v in sorted(groups.items()):
        cells = []
        for ix in (1, 2):
            xs = [(abs(x[ix]) if x[0] == 0 else x[0] * x[ix]) for x in v if x[ix] is not None]
            cells += (
                [f"{st.mean(xs):+.1f}", f"{sum(x > 0 for x in xs) / len(xs):.0%}"]
                if xs
                else ["n/a", "n/a"]
            )
        print(f"| {k} | {len(v)} | {len(v) / len(sess):.2f} | {sum(x[3] for x in v)} | "
              + " | ".join(cells) + " |")  # fmt: skip


if __name__ == "__main__":
    main()

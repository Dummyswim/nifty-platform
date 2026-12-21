"""Descriptive count of pine.flow_candles' GTI marks (version 2, all switches on) on the stored
NIFTY sessions (analysis only; changes nothing in the engines or the DB).
Report: docs/research/gti-flow-candles-marks.md.

Move = close N chart bars after the bar that completes a mark minus that bar's close, signed in the
mark's direction (role buy +1, sell -1), same session only. Neutral marks (lock box, whipsaw, sweep,
mixed cluster) use |move|. No costs, no held-out split: describes, does not test an edge.

Run: cd backend && ../.venv/bin/python ../scripts/research/gti_flow_marks.py [--tf 3m]
"""

import argparse
import json
import statistics as st
from collections import defaultdict

from nifty.cli import _find
from nifty.db.bars import read_bars
from nifty.db.fut_flow import fut_flow_for
from nifty.db.session import get_engine
from nifty.engines.base import load_builtin_engines
from nifty.engines.runner import run_batch
from nifty.timeutil import Calendar

SWITCHES = ("show_lock", "show_trap", "show_fuel", "show_retest", "show_end", "show_bubble_check",
            "show_cluster", "show_two_black")  # fmt: skip


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tf", default="3m")
    ap.add_argument("--params", default="{}", help="extra params (JSON), e.g. st_dir")
    a = ap.parse_args()
    load_builtin_engines()
    cal = Calendar.load()
    with get_engine().connect() as conn:
        ins = _find(conn, "NIFTY 50")
        assert ins is not None
        bars = read_bars(conn, ins.instrument_id, "1m", None, None)
        flow = fut_flow_for(conn, ins, bars, cal, "volume")
    sess = sorted({cal.session_date(b.bar_start_utc) for b in bars})
    flow_sess = sorted({cal.session_date(t) for t in (flow or {})})
    print(f"sessions {len(sess)} {sess[0]}..{sess[-1]}; with futures flow {len(flow_sess)}"
          + (f" {flow_sess[0]}..{flow_sess[-1]}" if flow_sess else ""))  # fmt: skip
    params = dict.fromkeys(SWITCHES, True) | json.loads(a.params)
    r = run_batch("pine.flow_candles", params, bars, a.tf, instrument=ins, calendar=cal,
                  fut_flow_1m=flow)  # fmt: skip
    cb = r.bars
    end_idx = {b.bar_end_utc: i for i, b in enumerate(cb)}
    sd = [cal.session_date(b.bar_start_utc) for b in cb]
    closes = [b.close for b in cb]

    def fwd(i: int, n: int) -> float | None:
        j = i + n
        return None if j >= len(cb) or sd[j] != sd[i] else closes[j] - closes[i]

    groups: dict[str, list[tuple[int, float | None, float | None]]] = defaultdict(list)
    for o in r.overlays:
        if not o.id.startswith("flow:gti:"):
            continue
        m = o.meta or {}
        role = (o.style or {}).get("role", "neutral")
        d = {"buy": 1, "sell": -1}.get(role, 0)
        key = str(o.text) if m.get("gti") not in ("fuel_n",) else "fuel count"
        if m.get("gti") == "bubble_ok":
            key = f"bubble {role} {'valid' if m['valid'] else 'invalid'}"
        if m.get("gti") == "lock":
            key, d = "yellow lock box", 0
        i = end_idx.get(o.avail_at_utc) if o.avail_at_utc else None
        if i is not None:
            groups[key].append((d, fwd(i, 5), fwd(i, 10)))
    fs = set(flow_sess)
    for n in (5, 10):
        base = [abs(x) for i in range(len(cb)) if sd[i] in fs and (x := fwd(i, n)) is not None]
        if base:
            print(f"baseline mean |move| {n} bars (flow sessions) {st.mean(base):.1f} pts")
    print("| mark | n | per flow session | move 5 | > 0 | move 10 | > 0 |")
    for k, v in sorted(groups.items()):
        cells = []
        for ix in (1, 2):
            xs = [(abs(x[ix]) if x[0] == 0 else x[0] * x[ix]) for x in v if x[ix] is not None]
            cells += (
                [f"{st.mean(xs):+.1f}", f"{sum(x > 0 for x in xs) / len(xs):.0%}"]
                if xs
                else ["n/a", "n/a"]
            )
        per = len(v) / max(1, len(flow_sess))
        print(f"| {k} | {len(v)} | {per:.2f} | " + " | ".join(cells) + " |")


if __name__ == "__main__":
    main()

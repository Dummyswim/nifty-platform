"""Phase 2 must not change Ghost Map's output at defaults: plots, events, overlays and trades of
the 1b engine pinned before any Phase 2 change (the panel gains rows, so it is not pinned)."""

import hashlib
import json
import os
from pathlib import Path
from typing import Any

import pytest

from nifty.engines.runner import RunResult
from tests.unit.engines.ghost_map.test_engine import market, run

GOLDEN = Path(__file__).parent / "ghost_golden_1b.json"
ID_FIELDS = {"engine_version", "config_hash", "event_id"}  # identity: changes with the version


def _canon(r: RunResult) -> str:
    def strip(d: dict[str, Any]) -> dict[str, Any]:
        return {k: v for k, v in d.items() if k not in ID_FIELDS}

    return json.dumps(
        {
            "plots": [[t.isoformat(), p] for t, p in r.plots],
            "events": [strip(e.model_dump(mode="json")) for e in r.events],
            "overlays": [strip(o.model_dump(mode="json")) for o in r.overlays],
            "trades": [strip(t.model_dump(mode="json")) for t in r.trades],
        },
        sort_keys=True,
        default=str,
    )


def test_defaults_reproduce_1b() -> None:
    bars, ff = market(45, seed=5, flow_days=3)
    cases: dict[str, tuple[str, dict[str, Any]]] = {
        "3m": ("3m", {}),
        "3m min_conf 1": ("3m", {"min_conf": 1}),
        "5m min_conf 1, loose": ("5m", {"min_conf": 1, "one_side": False, "max_trades": 99}),
    }
    got = {}
    for name, (tf, p) in cases.items():
        r = run(bars, ff, tf, **p)
        got[name] = {"sha256": hashlib.sha256(_canon(r).encode()).hexdigest(),
                     "trades": len(r.trades), "overlays": len(r.overlays)}  # fmt: skip
    if os.environ.get("GM_WRITE_GOLDEN") == "1":
        GOLDEN.write_text(json.dumps(got, indent=1, sort_keys=True) + "\n")
        pytest.skip("golden written")
    assert got == json.loads(GOLDEN.read_text())

"""kite-backfill-heavyweights: one kite_backfill per listed stock; a failure does not stop the rest."""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import pytest

import nifty.cli as cli
import nifty.worker.handlers as handlers


class _Eng:
    @contextmanager
    def begin(self) -> Iterator[None]:
        yield None


def test_backfill_loops_every_symbol_and_continues_after_a_failure(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    seen: list[dict[str, Any]] = []

    def fake(conn: Any, payload: dict[str, Any]) -> str:
        seen.append(payload)
        if payload["symbol"] == "INFY":
            raise ValueError("no data")
        return "10 bars"

    monkeypatch.setattr(handlers, "kite_backfill", fake)
    monkeypatch.setattr("nifty.db.session.get_engine", _Eng)
    monkeypatch.setenv("HEAVYWEIGHTS", "TCS,INFY,RELIANCE")
    rc = cli.main(["kite-backfill-heavyweights", "--from", "2024-01-01", "--to", "2024-01-31"])
    out = capsys.readouterr().out
    assert [p["symbol"] for p in seen] == ["TCS", "INFY", "RELIANCE"]
    assert seen[0]["from_date"] == "2024-01-01" and seen[0]["to_date"] == "2024-01-31"
    assert "TCS: 10 bars" in out and "INFY: FAIL no data" in out and "RELIANCE: 10 bars" in out
    assert rc == 2

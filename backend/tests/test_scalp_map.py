"""research.scalp_map: detectors, the reaction setup and its trade (pure core), and D14 through
the runner (batch == incremental == restart, no lookahead)."""

import hashlib
import json
import math
import os
import random
from dataclasses import replace
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

import nifty.engines.scalp_map  # noqa: F401
from nifty.contracts import Bar, Instrument
from nifty.engines.base import get_engine, list_engines
from nifty.engines.runner import RunResult, run_batch, run_incremental, run_with_restart
from nifty.engines.scalp_map.core import (
    BUY,
    SELL,
    TRAP,
    BarIn,
    Out,
    Params,
    ScalpMap,
    candle_color,
    reversal,
)
from nifty.engines.scalp_map.engine import ScalpMapParams
from tests.helpers import CAL, bar

EID = "research.scalp_map"
INDEX = Instrument(
    instrument_id="csv:T", provider="csv", tradingsymbol="T", tick_size=0.05,
    instrument_type="INDEX",
)  # fmt: skip
OPEN = 555  # 09:15 IST, minutes after midnight
Row = tuple[float, float, float, float]


def feed(
    core: ScalpMap,
    rows: list[Row],
    prior: tuple[float, float, float] | None = None,
    flows: dict[int, tuple[float, float]] | None = None,
    day: str = "2026-11-03",
    k0: int = 0,
) -> list[Out]:
    """3m bars from 09:15; bar k is named <day>#k (the core treats times as opaque labels)."""
    outs = []
    for k, (o, h, lo, c) in enumerate(rows, start=k0):
        m = OPEN + 3 * k
        outs.append(
            core.step(
                BarIn(t=f"{day}#{k}", end=f"{day}#{k}e", day=day, start_min=m, end_min=m + 3, o=o,
                      h=h, lo=lo, c=c, flow=(flows or {}).get(k), prior=prior)
            )
        )  # fmt: skip
    return outs


def draws(outs: list[Out], prefix: str) -> list[dict[str, Any]]:
    return [d for o in outs for d in o.draws if d["id"].startswith(prefix)]


def events(outs: list[Out], kind: str) -> list[dict[str, Any]]:
    return [p for o in outs for typ, p in o.events if (p.get("kind") or typ) == kind]


# ---- candles ---------------------------------------------------------------------------------
def test_candle_colours_follow_flow_candles() -> None:
    assert candle_color(2.5, 0.0, 9, 100, 106, 99, 105, 2.0, 0.3) == BUY
    assert candle_color(-2.5, 0.0, -9, 105, 106, 99, 100, 2.0, 0.3) == SELL
    assert candle_color(2.5, 0.0, 9, 105, 106, 99, 100, 2.0, 0.3) == 0  # buying on a down bar
    assert candle_color(0.5, 2.2, -5, 100, 106, 99, 105, 2.0, 0.3) == TRAP  # volume against it
    assert candle_color(0.0, 2.0, 5, 100, 104, 96, 101, 2.0, 0.3) == TRAP  # big volume, small body
    assert candle_color(None, None, 9, 100, 106, 99, 105, 2.0, 0.3) == 0


def test_reversal_candles() -> None:
    assert reversal(100, 101, 90, 100.5, 100, 100) == (True, False)  # hammer
    assert reversal(100, 110, 99, 99.5, 100, 100) == (False, True)  # shooting star
    assert reversal(98, 104, 97.5, 103, 102, 99) == (True, False)  # engulfs a down body
    assert reversal(103, 103.5, 97, 98, 99, 102) == (False, True)
    assert reversal(100, 104, 98, 102, 100, 101) == (False, False)
    assert reversal(100, 100, 100, 100, 100, 100) == (False, False)


# ---- structure, order blocks, gaps -----------------------------------------------------------
def test_bos_then_choch_with_order_blocks() -> None:
    core = ScalpMap(Params(atr_len=3, swing_len=1, comp_len=50))
    rows: list[Row] = [
        (100, 104, 98, 102),
        (102, 110, 101, 108),  # swing high 110
        (108, 109, 103, 104),
        (104, 106, 100, 101),  # swing low 100; the last down candle before the break
        (101, 107, 100.5, 106),
        (106, 113, 105, 112),  # closes above 110: BOS up
        (112, 114, 108, 109),
        (109, 110, 98, 99),  # closes below 100: CHoCH down
    ]
    outs = feed(core, rows)
    (bos,) = draws(outs[5:6], "st:")
    assert (bos["text"], bos["p0"], bos["style"]["role"]) == ("BOS", 110, "bull")
    assert bos["t0"].endswith("#1") and bos["t1"].endswith("#5")
    (ob,) = draws(outs[5:6], "ob:")
    assert (ob["kind"], ob["p0"], ob["p1"], ob["t1"]) == ("zone", 106, 100, None)
    assert ob["t0"].endswith("#3") and ob["style"]["role"] == "demand"
    (choch,) = draws(outs[7:], "st:")
    assert (choch["text"], choch["p0"], choch["style"]["role"]) == ("CHoCH", 100, "bear")
    ended, supply = draws(outs[7:], "ob:")
    assert ended["id"] == ob["id"] and ended["ver"] == 1 and ended["t1"] is not None
    assert ended["meta"]["status"] == "mitigated"  # a close below the block ends it
    assert (supply["p0"], supply["p1"], supply["style"]["role"]) == (113, 105, "supply")
    assert [o.plots["trend"] for o in outs[4:]] == [0, 1, 1, -1]


def test_fair_value_gap_is_drawn_touched_and_filled() -> None:
    core = ScalpMap(Params(atr_len=3, swing_len=5, comp_len=50))
    rows: list[Row] = [
        (100, 103, 99, 102),
        (102, 105, 101, 104),
        (104, 112, 103, 111),
        (111, 116, 109, 115),  # low 109 above the high 105 two bars back
        (115, 116, 107, 113),  # dips into the gap
        (113, 114, 104, 106),  # trades through it
    ]
    outs = feed(core, rows)
    (gap,) = draws(outs[3:4], "fvg:")
    assert (gap["kind"], gap["p0"], gap["p1"], gap["text"]) == ("band", 109, 105, "FVG")
    assert gap["t0"].endswith("#2") and gap["style"]["role"] == "demand"
    assert "bullish FVG" in core.snapshot()["view"]["loc"] or draws(outs[5:], "fvg:")
    (filled,) = draws(outs[5:], "fvg:")
    assert filled["id"] == gap["id"] and filled["t1"] is not None
    assert core.snapshot()["zones"] == []


# ---- levels ----------------------------------------------------------------------------------
def test_level_sweep_and_breaks_are_marked_once_and_a_sweep_is_yellow() -> None:
    core = ScalpMap(Params(atr_len=3, swing_len=5, comp_len=50))
    rows: list[Row] = [
        (95, 97, 93, 96),
        (96, 98, 92, 93),
        (93, 94, 91, 92),
        (92, 93, 88, 91.5),  # wick below PDL 90, close back above
        (91.5, 101, 91, 100.5),  # closes above PDC 100
        (100.5, 101, 88.5, 89),  # closes below PDL
    ]
    outs = feed(core, rows, prior=(120, 90, 100))
    names = {d["meta"]["level"] for d in draws(outs[:1], "lv:")}
    assert names == {"PDH", "PDL", "PDC"}
    (sweep,) = draws(outs[3:4], "sw:")
    assert sweep["text"] == "sweep PDL" and sweep["p0"] == 88 and sweep["style"]["role"] == "demand"
    assert outs[3].plots["flow_color"] == TRAP and outs[2].plots["flow_color"] is None
    assert [d["text"] for d in draws(outs[3:4], "lv:")] == ["PDL swept"]
    assert [d["text"] for d in draws(outs[4:5], "br:")] == ["break PDC"]
    assert [d["text"] for d in draws(outs[5:], "br:")] == ["break PDL"]
    orl = [d for d in draws(outs, "lv:") if d["meta"]["level"] == "ORL"]
    assert orl and orl[0]["p0"] == 88  # the opening range is the first 15 minutes


def test_levels_expire_at_the_next_session() -> None:
    core = ScalpMap(Params(atr_len=3, swing_len=5, comp_len=50))
    feed(core, [(95, 97, 93, 96)] * 6, prior=(120, 90, 100))
    out = feed(core, [(95, 97, 93, 96)], prior=(97, 93, 96), day="2026-11-04")[0]
    old = [d for d in out.draws if d["meta"].get("state") == "expired"]
    assert {d["meta"]["level"] for d in old} == {"PDH", "PDL", "PDC", "ORH", "ORL"}
    assert all(d["t1"] == "2026-11-03#5e" for d in old)


# ---- compression, trendlines -----------------------------------------------------------------
BOX: list[Row] = [
    (100, 106, 100, 105),
    (105, 111, 104, 110),
    (110, 116, 109, 115),
    (115, 117, 114, 116),
    (116, 117.5, 114.5, 115),
    (115, 117, 114, 116),
    (116, 117, 114.5, 115.5),  # four bars inside 114..117.5: the box opens here
    (115.5, 117, 114.5, 116),  # still inside
    (116, 121, 115, 120.5),  # closes above it
]


def test_compression_box_is_orange_and_its_break_is_marked() -> None:
    outs = feed(ScalpMap(Params(atr_len=3, swing_len=5, comp_len=4)), BOX)
    (box,) = draws(outs[6:7], "box:")
    assert (box["p0"], box["p1"], box["text"], box["t1"]) == (117.5, 114, "compression", None)
    assert box["t0"].endswith("#3") and box["style"]["role"] == "warn"
    assert not draws(outs[7:8], "box:")  # nothing to redraw while it stays compression
    closed, mark = draws(outs[8:], "box:") + draws(outs[8:], "exp:")
    assert closed["t1"] is not None and closed["text"] == "compression"
    assert (mark["text"], mark["style"]["role"]) == ("compression break", "bull")


def test_one_sided_flow_inside_the_box_turns_it_into_accumulation_or_distribution() -> None:
    def boxes(flows: dict[int, tuple[float, float]]) -> list[tuple[str, str]]:
        outs = feed(ScalpMap(Params(atr_len=3, swing_len=5, comp_len=4)), BOX, flows=flows)
        return [(d["text"], d["style"]["role"]) for d in draws(outs, "box:")]

    buying = dict.fromkeys(range(3, 7), (700.0, 300.0))
    assert boxes(buying) == [("accumulation", "strong_buy")] * 2  # opened and closed as such
    selling = dict.fromkeys(range(3, 7), (300.0, 700.0))
    assert boxes(selling) == [("distribution", "strong_sell")] * 2
    # balanced while it forms, then heavy buying on a bar inside it: relabelled while open
    late = {**dict.fromkeys(range(3, 7), (500.0, 500.0)), 7: (3000.0, 500.0)}
    assert boxes(late) == [
        ("compression", "warn"),
        ("accumulation", "strong_buy"),
        ("accumulation", "strong_buy"),
    ]
    # buying only on the bar that breaks out is not accumulation
    burst = {**dict.fromkeys(range(3, 8), (500.0, 500.0)), 8: (9000.0, 500.0)}
    assert boxes(burst) == [("compression", "warn")] * 2


def test_trendline_through_rising_lows_with_channel_then_broken() -> None:
    core = ScalpMap(Params(atr_len=3, swing_len=1, comp_len=50))
    rows: list[Row] = [
        (100, 103, 99, 102),
        (102, 104, 98, 103),  # swing low 98
        (103, 108, 101, 107),
        (107, 109, 104, 105),
        (105, 106, 102, 103),  # swing low 102, three bars later
        (103, 110, 103, 109),
        (109, 111, 104, 104.5),
        (104.5, 105, 99, 100),  # closes far below the line
    ]
    outs = feed(core, rows)
    (seg,) = draws(outs, "tl:")  # drawn from the first anchor to the bar after it is confirmed
    assert (seg["kind"], seg["p0"], seg["style"]["role"]) == ("line", 98, "demand")
    assert seg["t0"].endswith("#1") and seg["t1"].endswith("#5e")
    assert seg["p1"] == pytest.approx(102 + 8 / 3)
    line = [o.plots["tl_sup"] for o in outs[4:]]  # the plot takes over from the next bar
    assert line == [None, None, pytest.approx(102 + 8 / 3), None]
    assert outs[6].plots["ch_top"] == pytest.approx(102 + 8 / 3 + (108 - (98 + 4 / 3)))


# ---- the setup and its trade -----------------------------------------------------------------
SETUP = Params(atr_len=3, swing_len=5, comp_len=50, or_minutes=3)
PRIOR = (25300.0, 25000.0, 25100.0)
LEAD: list[Row] = [
    (25060, 25070, 25040, 25050),  # opening range 25040..25070
    (25050, 25055, 25030, 25035),
    (25035, 25040, 25015, 25020),
    (25020, 25025, 25004, 25008),
]
PIN: Row = (25008, 25012, 24990, 25010)  # ends 09:30: sweeps PDL 25000 and closes back up


def test_reversal_at_a_swept_level_is_a_signal_and_the_trade_locks_the_floor() -> None:
    core = ScalpMap(SETUP)
    rows = [
        *LEAD, PIN,
        (25011, 25030, 25005, 25028),  # entry at the open 25011
        (25028, 25045, 25024, 25040),  # +34: stop locks at entry + max(20, 34 - 10)
        (25040, 25052, 25033, 25036),  # trades back to 25035
    ]  # fmt: skip
    outs = feed(core, rows, prior=PRIOR)
    (sig,) = events(outs, "signal")
    assert (sig["side"], sig["option"], sig["stop"], sig["risk_pts"]) == ("BUY", "CE", 24988, 22)
    assert sig["where"] == ["sweep of PDL"] and sig["trap"] and sig["room_to"] == "ORL"
    assert sig["room_pts"] == 30 and sig["target"] == 25030
    assert [d["text"] for d in draws(outs[4:5], "sg:")] == ["⚡ Buy CE"]
    assert [o.plots["action"] for o in outs[3:]] == [0, 1, 2, 2, 3]
    assert (outs[5].plots["trade_stop"], outs[5].plots["trade_floor"]) == (24988, 25031)
    assert (outs[6].plots["trade_stop"], outs[6].plots["trade_floor"]) == (25035, None)
    (trade,) = outs[7].trades
    assert (trade["entry"], trade["exit"], trade["reason"]) == (25011, 25035, "TARGET")
    assert trade["gross"] == 24 and trade["minutes"] == 9
    assert trade["cost"] == pytest.approx(3.1 + 0.9) and trade["net"] == pytest.approx(20.0)
    assert trade["mfe"] == 34 and trade["sig"].endswith("#4")  # stop first on the exit bar
    assert core.snapshot()["cnt"] == {"trades": 1, "stops": 0}
    assert core.panel()[0][1].startswith("EXIT CE: trailing stop hit")


def test_stop_out_counts_towards_the_daily_stop_and_a_gap_is_not_entered() -> None:
    core = ScalpMap(Params(atr_len=3, swing_len=5, comp_len=50, or_minutes=3, max_stopouts=1))
    outs = feed(core, [*LEAD, PIN, (25011, 25015, 24985, 24990), (24990, 24995, 24980, 24985)],
                prior=PRIOR)  # fmt: skip
    (trade,) = outs[5].trades
    assert (trade["exit"], trade["reason"], trade["gross"]) == (24988, "SL", -23)
    assert trade["mae"] == 23 and core.snapshot()["cnt"] == {"trades": 1, "stops": 1}
    assert core.panel()[0][1] == "NO TRADE: stopped for the day (1 stop-outs)"

    gap = ScalpMap(SETUP)
    outs = feed(gap, [*LEAD, PIN, (24980, 24985, 24970, 24975)], prior=PRIOR)
    assert [e["reason"] for e in events(outs, "skip")] == [
        "The next candle opened beyond the stop."
    ]
    assert not outs[5].trades and gap.snapshot()["cnt"]["trades"] == 0


def test_rejections_say_no_trade_in_plain_words() -> None:
    def reasons(params: Params, lead: list[Row], pin: Row, **kw: Any) -> list[str]:
        outs = feed(ScalpMap(params), [*lead, pin], **kw)
        assert not events(outs, "signal")
        return [e["reason"] for e in events(outs, "no_trade")]

    # PDC 20 points above the close
    assert reasons(SETUP, LEAD, PIN, prior=(25300.0, 25000.0, 25030.0)) == [
        "No room: PDC is only 20 points away (needs 25)."
    ]
    marked = feed(ScalpMap(SETUP), [*LEAD, PIN], prior=(25300.0, 25000.0, 25030.0))
    assert [(d["text"], d["p0"]) for d in draws(marked, "nt:")] == [("✕ no room", 24990)]
    assert reasons(SETUP, LEAD, (25008, 25012, 24975, 25010), prior=PRIOR) == [
        "Candle too big: the stop would be 37 points away (limit 25)."
    ]
    flows = {0: (500.0, 500.0), 1: (520.0, 480.0), 2: (480.0, 520.0), 3: (510.0, 490.0),
             4: (100.0, 900.0)}  # fmt: skip
    vetoed = Params(atr_len=3, swing_len=5, comp_len=50, or_minutes=3, z_min=3)
    (why,) = reasons(vetoed, LEAD, PIN, prior=PRIOR, flows=flows)
    assert why.startswith("Futures flow is against it (delta z -2.0)")
    # a quiet market is an idle state: nothing is marked
    quiet = Params(atr_len=3, swing_len=5, comp_len=50, or_minutes=3, min_range30=200)
    core = ScalpMap(quiet)
    outs = feed(core, [*LEAD, PIN], prior=PRIOR)
    assert not events(outs, "signal") and not events(outs, "no_trade")
    assert core.panel()[0][1].startswith("NO TRADE: market too quiet: the last 30 minutes moved 80")


def test_snapshot_survives_json_and_rejects_other_versions() -> None:
    core = ScalpMap(SETUP)
    feed(core, [*LEAD, PIN], prior=PRIOR)
    twin = ScalpMap(SETUP)
    twin.restore(core.snapshot())
    nxt: list[Row] = [(25011, 25030, 25005, 25028)]
    a, b = feed(core, nxt, prior=PRIOR)[0], feed(twin, nxt, prior=PRIOR)[0]
    assert (a.plots, a.draws, a.events) == (b.plots, b.draws, b.events)
    with pytest.raises(ValueError, match="version"):
        twin.restore({**core.snapshot(), "v": 99})


# ---- through the runner ----------------------------------------------------------------------
def walk(
    days: list[date], seed: int = 11, sd: float = 7.0
) -> tuple[list[Bar], dict[datetime, Any]]:
    """1m random walk with futures flow loosely tied to each bar's direction."""
    rnd, px = random.Random(seed), 25000.0
    bars: list[Bar] = []
    flow: dict[datetime, Any] = {}
    for d in days:
        px += rnd.gauss(0, 40)
        start = CAL.session_bounds(d)[0]
        for i in range(375):
            o, c = px, px + rnd.gauss(0, sd)
            h, lo = max(o, c) + abs(rnd.gauss(0, sd / 2)), min(o, c) - abs(rnd.gauss(0, sd / 2))
            b = bar(start + timedelta(minutes=i), round(o, 2), round(h, 2), round(lo, 2),
                    round(c, 2), 0.0, volume_kind="absent")  # fmt: skip
            bars.append(b)
            px = c
            base, tilt = 4000 + rnd.random() * 3000, (c - o) * 150 + rnd.gauss(0, 600)
            flow[b.bar_start_utc] = (max(base + tilt, 0.0), max(base - tilt, 0.0))
    return bars, flow


DAYS = [date(2026, 11, 2) + timedelta(days=k) for k in range(5)]  # Monday to Friday
KW: dict[str, Any] = {"instrument": INDEX, "calendar": CAL, "source_id": "t"}


def view(r: RunResult) -> tuple[Any, ...]:
    return r.plots, r.events, r.overlays, r.trades, r.panel


def no_error(r: RunResult) -> bool:
    return r.panel is not None and r.panel["rows"][0]["label"] == "Action"


def test_batch_equals_incremental_and_restart() -> None:
    bars, flow = walk(DAYS)
    batch = run_batch(EID, {}, bars, "3m", fut_flow_1m=flow, **KW)
    assert no_error(batch) and len(batch.plots) == 5 * 125
    kinds = {o.kind for o in batch.overlays}
    assert {"hline", "zone", "band", "line", "marker", "label"} <= kinds
    assert batch.trades and {p["flow_color"] for _, p in batch.plots} == {None, BUY, SELL, TRAP}
    assert view(run_incremental(EID, {}, bars, "3m", fut_flow_1m=flow, **KW)) == view(batch)
    for cut in (3, 40, 126, 300, 499):  # warm-up, mid-session, a session boundary, later days
        rs = run_with_restart(EID, {}, bars, "3m", cut=cut, fut_flow_1m=flow, **KW)
        assert view(rs) == view(batch), cut


def test_no_lookahead_and_runs_without_flow() -> None:
    bars, flow = walk(DAYS[:3])
    full = run_batch(EID, {}, bars, "3m", fut_flow_1m=flow, **KW)
    part = run_batch(EID, {}, bars[:600], "3m", fut_flow_1m=flow, **KW)
    assert part.plots == full.plots[:200] and part.overlays == full.overlays[: len(part.overlays)]
    bare = run_batch(EID, {}, bars, "3m", **KW)  # backtests load no futures flow
    assert no_error(bare) and all(p["delta_z"] is None for _, p in bare.plots)
    assert {p["flow_color"] for _, p in bare.plots} == {None, TRAP}  # sweeps only


def test_trades_are_whole_and_costed_by_minutes_held() -> None:
    bars, flow = walk(DAYS)
    r = run_batch(EID, {}, bars, "3m", fut_flow_1m=flow, **KW)
    signals = {e.bar_start_utc for e in r.events if e.event_type == "signal"}
    for t in r.trades:
        assert t.signal_bar_start in signals and t.entry_time == t.signal_bar_start + timedelta(
            minutes=3
        )
        minutes = (t.exit_time - t.entry_time).total_seconds() / 60
        assert 0 < minutes <= 60 and t.cost_pts == pytest.approx(3.1 + 0.1 * minutes)
        assert t.net_pts == pytest.approx(t.gross_pts - t.cost_pts)
        assert t.exit_reason in {"SL", "TARGET", "TIME", "EOD"}
        assert (t.exit_reason == "TARGET") == (t.mfe_pts >= 20)


def test_registered_ready_with_its_own_timeframe_and_colours() -> None:
    spec = get_engine(EID)
    assert spec.ready and spec.cls.default_timeframe == "3m" and spec.cls.uses_fut_flow
    assert EID in {e["id"] for e in list_engines()}
    p = ScalpMapParams.model_validate({})
    assert (p.ui.color_strong_buy, p.ui.color_strong_sell, p.ui.color_operator) == (
        "#2962ff", "#e040fb", "#ffd600",
    )  # fmt: skip
    with pytest.raises(ValueError):
        ScalpMapParams.model_validate({"entry_from": "9.30"})


# ---- defaults unchanged (GTI step 2): today's output pinned before any GTI change -------------
GOLDEN = Path(__file__).parent / "scalp_map_golden_v1.json"
DAYS30 = [d for k in range(45) if CAL.is_session_day(d := date(2026, 10, 5) + timedelta(days=k))][
    :30
]


ID_FIELDS = {"engine_version", "config_hash", "event_id"}  # identity: changes with the version


def canon(r: RunResult) -> str:
    def strip(d: dict[str, Any]) -> dict[str, Any]:
        return {k: v for k, v in d.items() if k not in ID_FIELDS}

    return json.dumps(
        {
            "plots": [[t.isoformat(), p] for t, p in r.plots],
            "events": [strip(e.model_dump(mode="json")) for e in r.events],
            "overlays": [strip(o.model_dump(mode="json")) for o in r.overlays],
            "trades": [strip(t.model_dump(mode="json")) for t in r.trades],
            "panel": r.panel,
        },
        sort_keys=True,
        default=str,
    )


def fingerprint(params: dict[str, Any]) -> dict[str, Any]:
    bars, flow = walk(DAYS30)
    out = {}
    for name, ff in (("flow", flow), ("no flow", None)):
        r = run_batch(EID, params, bars, "3m", fut_flow_1m=ff, **KW)
        out[name] = {
            "sha256": hashlib.sha256(canon(r).encode()).hexdigest(),
            "trades": len(r.trades),
            "events": len(r.events),
            "overlays": len(r.overlays),
        }
    return out


def test_defaults_reproduce_v1() -> None:
    got = fingerprint({})
    if os.environ.get("SM_WRITE_GOLDEN") == "1":
        GOLDEN.write_text(json.dumps(got, indent=1, sort_keys=True) + "\n")
        pytest.skip("golden written")
    assert got == json.loads(GOLDEN.read_text())


# ---- GTI gates (step 2): golden line, magnet, score, colour rule, option-stop cap -------------
def gti(**kw: Any) -> Params:
    return replace(SETUP, **kw)


def seed_week(core: ScalpMap, golden: float, atr_d: float = math.nan) -> None:
    """Pretend a whole week (that of 2026-11-03) is under way with this open and daily ATR."""
    zt = core.zt
    zt.wk, zt.whole, zt.w = [2026, 45], True, [golden] * 4
    zt.datr.value = atr_d


def tags(outs: list[Out]) -> list[str]:
    return [e["tag"] for e in events(outs, "no_trade")]


def test_golden_veto_blocks_a_long_below_the_line() -> None:
    core = ScalpMap(gti(golden_mode="veto"))
    seed_week(core, 25100.0)
    outs = feed(core, [*LEAD, PIN], prior=PRIOR)
    assert tags(outs) == ["golden"] and not events(outs, "signal")
    assert "golden line" in events(outs, "no_trade")[0]["reason"]
    off = ScalpMap(SETUP)
    seed_week(off, 25100.0)
    assert events(feed(off, [*LEAD, PIN], prior=PRIOR), "signal")


def test_magnet_vetoes_trades_away_from_the_line() -> None:
    core = ScalpMap(gti(k_mag=1.5))
    seed_week(core, 24900.0, atr_d=50.0)  # close 25010 is 2.2 daily ATRs above the line
    assert tags(feed(core, [*LEAD, PIN], prior=PRIOR)) == ["magnet"]
    near = ScalpMap(gti(k_mag=1.5))
    seed_week(near, 24990.0, atr_d=50.0)
    assert events(feed(near, [*LEAD, PIN], prior=PRIOR), "signal")


FLOWS_AGAINST = {0: (500.0, 500.0), 1: (520.0, 480.0), 2: (480.0, 520.0), 3: (510.0, 490.0),
                 4: (100.0, 900.0)}  # fmt: skip


def test_score_mode_turns_the_vetoes_into_items() -> None:
    base = {"z_min": 3, "use_score": True}
    outs = feed(ScalpMap(gti(**base)), [*LEAD, PIN], prior=PRIOR, flows=FLOWS_AGAINST)
    assert tags(outs) == ["score"]  # zone + pattern (the sweep) - flow against = 1 of 3
    assert events(outs, "no_trade")[0]["reason"].startswith("Only 1 of 3 confirmations")
    outs = feed(ScalpMap(gti(min_conf=2, **base)), [*LEAD, PIN], prior=PRIOR, flows=FLOWS_AGAINST)
    assert tags(outs) == ["score"]  # flow strongly against costs one confirmation
    assert "flow against (delta z -2.0)" in events(outs, "no_trade")[0]["reason"]
    outs = feed(ScalpMap(gti(min_conf=1, **base)), [*LEAD, PIN], prior=PRIOR, flows=FLOWS_AGAINST)
    (sig,) = events(outs, "signal")  # no longer a hard veto
    assert sig["score"] == 1 and sig["items"] == ["zone", "pattern"]
    plain = feed(ScalpMap(SETUP), [*LEAD, PIN], prior=PRIOR)
    assert "score" not in events(plain, "signal")[0]  # default payload unchanged


def test_option_stop_cap_applies_only_with_gti_rules_on() -> None:
    outs = feed(ScalpMap(gti(delta=1.0, golden_mode="score")), [*LEAD, PIN], prior=PRIOR)
    assert tags(outs) == ["option stop"]
    v1 = feed(ScalpMap(gti(delta=1.0)), [*LEAD, PIN], prior=PRIOR)  # a version 1 setting set
    assert events(v1, "signal") and not tags(v1)
    assert events(outs, "no_trade")[0]["reason"] == (
        "Option stop too wide: 22 index points is about 22 premium points at delta 1.00 (limit 20)."
    )


def test_actor_colour_rule_and_price_only_colours() -> None:
    down = (25008.0, 25012.0, 25001.0, 25003.0)  # a down bar with heavy buying
    flows = {0: (500.0, 500.0), 1: (520.0, 480.0), 2: (480.0, 520.0), 3: (510.0, 490.0),
             4: (1900.0, 100.0)}  # fmt: skip
    p = gti(z_min=3, z_k=1.5)
    agree = feed(ScalpMap(p), [*LEAD, down], flows=flows)
    actor = feed(ScalpMap(replace(p, color_rule="actor")), [*LEAD, down], flows=flows)
    assert (agree[4].plots["flow_color"], actor[4].plots["flow_color"]) == (TRAP, BUY)
    big = (25000.0, 25060.0, 24998.0, 25058.0)  # body 58 of a 62 range vs ~25-point ranges
    assert feed(ScalpMap(SETUP), [*LEAD, big])[4].plots["flow_color"] is None
    assert feed(ScalpMap(gti(proxy_colors=True)), [*LEAD, big])[4].plots["flow_color"] == BUY


# ---- GTI setups (step 2): stop orders, C-09, T-09, X-01 / X-02 --------------------------------
def stop_order(trigger: float, stop: float, left: int | None = 3) -> dict[str, Any]:
    return {"side": 1, "t": "2026-11-03#3", "stop": stop, "trigger": trigger, "left": left,
            "until": None, "setup": "C-09"}  # fmt: skip


def test_stop_order_fills_on_its_trigger_or_expires() -> None:
    core = ScalpMap(SETUP)
    feed(core, LEAD)
    core.s["pending"] = stop_order(25100.0, 25000.0)
    below = [(25008.0, 25012.0, 25004.0, 25010.0)] * 3
    outs = feed(core, below, k0=4)
    assert [o.plots["action"] for o in outs] == [4, 4, 0]
    (skip,) = events(outs, "skip")
    assert skip["reason"] == "The stop order at 25,100 was not triggered within 3 bars."
    assert core.s["pending"] is None and not events(outs, "entry")

    for row, fill in (((25020.0, 25040.0, 25015.0, 25035.0), 25030.0),
                      ((25035.0, 25040.0, 25033.0, 25036.0), 25035.0)):  # fmt: skip
        core = ScalpMap(SETUP)
        feed(core, LEAD)
        core.s["pending"] = stop_order(25030.0, 25000.0)
        outs = feed(core, [row], k0=4)
        (entry,) = events(outs, "entry")
        assert (entry["entry"], entry["setup"]) == (fill, "C-09")
        assert core.s["trade"]["entry"] == fill and core.s["trade"]["stop0"] == 25000


def test_pending_stop_order_is_dropped_when_the_session_ends() -> None:
    core = ScalpMap(SETUP)
    feed(core, LEAD)
    core.s["pending"] = stop_order(25100.0, 25000.0, left=None)
    outs = feed(core, [(25008.0, 25012.0, 25004.0, 25010.0)], day="2026-11-04")
    (skip,) = events(outs, "skip")
    assert skip["reason"] == "The stop order at 25,100 lapsed: the session ended."
    assert core.s["pending"] is None


C09: list[Row] = [
    *LEAD,
    (25008, 25010, 24960, 24965),  # strong down: body 43 of 50
    (24965, 24970, 24962, 24968),  # weak: range 8
    (24967, 24970, 24961, 24962),  # breaks the weak low: arm a buy stop at its high 24970
    (24963, 24975, 24962, 24974),  # takes 24970
]


def test_c09_strong_weak_failed_break_arms_a_buy_stop() -> None:
    core = ScalpMap(gti(setup_c09=True))
    outs = feed(core, C09, prior=(25300.0, 24965.0, 25100.0))  # PDL 24965: support
    (sig,) = events(outs, "signal")
    assert (sig["setup"], sig["side"], sig["trigger"], sig["stop"]) == ("C-09", "BUY", 24970, 24958)
    assert sig["risk_pts"] == 12 and outs[6].plots["action"] == 1
    (entry,) = events(outs, "entry")
    assert entry["entry"] == 24970 and core.s["trade"]["side"] == 1
    off = feed(ScalpMap(SETUP), C09, prior=(25300.0, 24965.0, 25100.0))
    assert not events(off, "signal")


def test_c09_needs_support_a_weak_bar_and_a_tight_stop() -> None:
    far = feed(ScalpMap(gti(setup_c09=True)), C09, prior=PRIOR)  # PDL 25000: 40 points away
    assert not events(far, "signal")
    big_weak = [*C09[:5], (24965.0, 24990.0, 24962.0, 24968.0), *C09[6:]]
    assert not events(feed(ScalpMap(gti(setup_c09=True)), big_weak,
                           prior=(25300.0, 24965.0, 25100.0)), "signal")  # fmt: skip
    tight = feed(ScalpMap(gti(setup_c09=True, c09_sl_opt=5.0)), C09,
                 prior=(25300.0, 24965.0, 25100.0))  # fmt: skip
    assert tags(tight) == ["C-09 stop too wide"] and not events(tight, "signal")


TRAP2: list[Row] = [
    (25010, 25020, 25002, 25012),
    (25010, 25015, 24995, 25005),  # sweeps PDL 25000 (before the entry window)
    (25005, 25015, 25003, 25012),
    (25012, 25020, 25008, 25015),
    (25015, 25022, 25010, 25018),
    (25022, 25036, 25018, 25029),  # sweeps PDH 25030: sell below its low
]


def test_double_trap_arms_a_stop_against_the_second_sweep() -> None:
    p = gti(setup_trap2=True, min_range30=0.0)
    outs = feed(ScalpMap(p), TRAP2, prior=(25030.0, 25000.0, 25010.0))
    (sig,) = events(outs, "signal")
    assert (sig["setup"], sig["side"], sig["trigger"], sig["stop"]) == (
        "T-09",
        "SELL",
        25018,
        25038,
    )
    assert not events(feed(ScalpMap(replace(p, setup_trap2=False)), TRAP2,
                           prior=(25030.0, 25000.0, 25010.0)), "signal")  # fmt: skip


class StubZones:
    """Ladder zones and a golden line set by hand (the real tracker needs weeks of bars)."""

    def __init__(self, day: Any, week: Any, golden: float) -> None:
        self.day_zones, self.week_zones, self.g, self.atr_d = day, week, golden, 100.0

    def step(self, *a: Any) -> None:
        pass

    def golden(self, src: str) -> float:
        return self.g

    def state(self) -> dict[str, Any]:
        return {}


DAY_Z = {"demand_target": (24900.0, 24910.0), "demand": (24995.0, 25045.0),
         "supply": (25100.0, 25110.0), "supply_target": (25200.0, 25210.0)}  # fmt: skip
WEEK_Z = {"demand_target": (24700.0, 24710.0), "demand": (24800.0, 24810.0),
          "supply": (25030.0, 25060.0), "supply_target": (25300.0, 25310.0)}  # fmt: skip
YESTERDAY: list[Row] = [(25000, 25005, 24995, 25002), (25002, 25008, 24998, 25004),
                        (25004, 25009, 24999, 25001)]  # fmt: skip
FIRST: Row = (25000, 25040, 24998, 25038)  # a big up first bar (price-only colour: blue)


def first_bar(p: Params, week: Any = WEEK_Z, golden: float = 24900.0) -> list[Out]:
    core = ScalpMap(p)
    core.zt = StubZones(DAY_Z, week, golden)  # type: ignore[assignment]
    feed(core, YESTERDAY, day="2026-11-02")
    return feed(core, [FIRST], day="2026-11-03")


def test_first_candle_breakout_needs_compression_the_golden_side_and_colour() -> None:
    p = gti(setup_first=True, proxy_colors=True)
    (sig,) = events(first_bar(p), "signal")
    assert (sig["setup"], sig["side"], sig["trigger"]) == ("X-01", "BUY", 25040.05)
    assert sig["stop"] == 25028  # max(weekly supply bottom 25030 - 2, trigger - 25)
    apart = {**WEEK_Z, "supply": (25500.0, 25510.0)}
    assert not events(first_bar(p, week=apart), "signal")  # no compression
    assert not events(first_bar(p, golden=25100.0), "signal")  # below the golden line
    assert not events(first_bar(replace(p, proxy_colors=False)), "signal")  # no colour


# ---- GTI exits (step 2): unstructured candle (C-06) and stall (T-08) while in profit ----------
def test_unstructured_candle_books_a_winner_at_the_next_open() -> None:
    loose = (25011.0, 25026.0, 25009.0, 25018.0)  # body 7 of 17, no dominant wick: +7 at close
    nxt = (25019.0, 25022.0, 25015.0, 25020.0)
    outs = feed(ScalpMap(gti(exit_unstructured=True)), [*LEAD, PIN, loose, nxt], prior=PRIOR)
    (trade,) = outs[6].trades
    assert (trade["exit"], trade["reason"]) == (25019, "UNSTRUCTURED")
    assert events(outs, "exit")[0]["exit_t"] == "2026-11-03#6"
    losing = (25011.0, 25014.0, 24997.0, 25004.0)  # also unstructured, but below the entry
    assert not feed(ScalpMap(gti(exit_unstructured=True)), [*LEAD, PIN, losing, nxt],
                    prior=PRIOR)[6].trades  # fmt: skip
    assert not feed(ScalpMap(SETUP), [*LEAD, PIN, loose, nxt], prior=PRIOR)[6].trades


def test_stall_exit_on_an_inside_bar_in_profit() -> None:
    entry = (25011.0, 25030.0, 25005.0, 25028.0)  # a money candle: structured
    inside = (25027.0, 25029.0, 25015.0, 25020.0)
    nxt = (25021.0, 25024.0, 25016.0, 25022.0)
    outs = feed(ScalpMap(gti(exit_stall=True)), [*LEAD, PIN, entry, inside, nxt], prior=PRIOR)
    (trade,) = outs[7].trades
    assert (trade["exit"], trade["reason"]) == (25021, "STALL")
    assert not feed(ScalpMap(SETUP), [*LEAD, PIN, entry, inside, nxt], prior=PRIOR)[7].trades


# ---- every GTI switch on, through the runner ---------------------------------------------------
ALL_ON: dict[str, Any] = {
    "golden_mode": "score", "use_score": True, "min_conf": 2, "k_mag": 1.5, "color_rule": "actor",
    "proxy_colors": True, "setup_c09": True, "setup_trap2": True, "setup_first": True,
    "exit_unstructured": True, "exit_stall": True,
    "c09_sl_opt": 12.5,  # the walk's bars are wide: 7 premium points (14 index) almost never fits
}  # fmt: skip
EXITS = {"SL", "TARGET", "TIME", "EOD", "UNSTRUCTURED", "STALL"}


def test_all_switches_batch_equals_incremental_and_restart() -> None:
    bars, flow = walk(DAYS30)
    batch = run_batch(EID, ALL_ON, bars, "3m", fut_flow_1m=flow, **KW)
    assert no_error(batch) and batch.trades
    setups = {e.payload.get("setup") for e in batch.events if e.event_type == "signal"}
    assert {"C-09", "T-09"} <= setups, setups
    assert view(run_incremental(EID, ALL_ON, bars, "3m", fut_flow_1m=flow, **KW)) == view(batch)
    for cut in (3, 126, 2000, 5000, 9001):
        rs = run_with_restart(EID, ALL_ON, bars, "3m", cut=cut, fut_flow_1m=flow, **KW)
        assert view(rs) == view(batch), cut


def test_all_switches_no_lookahead_and_without_flow() -> None:
    bars, flow = walk(DAYS30)
    full = run_batch(EID, ALL_ON, bars, "3m", fut_flow_1m=flow, **KW)
    part = run_batch(EID, ALL_ON, bars[:6000], "3m", fut_flow_1m=flow, **KW)
    assert part.plots == full.plots[:2000] and part.overlays == full.overlays[: len(part.overlays)]
    bare = run_batch(EID, ALL_ON, bars, "3m", **KW)
    assert no_error(bare) and bare.trades


def test_all_switches_trades_are_whole() -> None:
    bars, flow = walk(DAYS30)
    r = run_batch(EID, ALL_ON, bars, "3m", fut_flow_1m=flow, **KW)
    sig = {e.bar_start_utc: e.payload for e in r.events if e.event_type == "signal"}
    for t in r.trades:
        assert t.signal_bar_start in sig and t.exit_reason in EXITS
        assert t.entry_time > t.signal_bar_start and t.exit_time >= t.entry_time
        assert t.net_pts == pytest.approx(t.gross_pts - t.cost_pts)
        assert t.exit_time.date() == t.entry_time.date()  # intraday only


def test_unknown_switch_is_rejected() -> None:
    with pytest.raises(ValueError):
        ScalpMapParams.model_validate({"setup_x": True})
    with pytest.raises(ValueError):
        ScalpMapParams.model_validate({"golden_mode": "maybe"})

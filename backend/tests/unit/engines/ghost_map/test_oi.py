"""Ghost Map Phase 3 OI helpers: build-up direction, the OI window (never across sessions),
pole-and-flag breaks (T-10 / T-11) and the opening-IV rank (S-07)."""

import json

from nifty.engines.ghost_map.oi import FlagBreak, IvRank, OiWin, PoleFlag, build_dir

NaN = float("nan")
LEAD = (100.0, 100.2, 99.8, 100.0)
POLE = [(100.0, 100.6, 99.9, 100.5), (100.5, 101.1, 100.4, 101.0), (101.0, 101.6, 100.9, 101.5),
        (101.5, 102.1, 101.4, 102.0)]  # fmt: skip
FLAG = [(102.0, 102.05, 101.7, 101.8), (101.8, 101.9, 101.6, 101.7),
        (101.7, 101.8, 101.5, 101.6)]  # fmt: skip
BREAK = (101.6, 102.5, 101.6, 102.3)


def test_build_dir() -> None:
    assert build_dir(110.0, 100.0, 50.0, 49.0) == 1  # OI up, price up: long build-up
    assert build_dir(110.0, 100.0, 48.0, 49.0) == -1  # OI up, price down: short build-up
    assert build_dir(90.0, 100.0, 50.0, 49.0) == 0  # OI down: unwinding, no build-up
    assert build_dir(None, 100.0, 50.0, 49.0) == 0
    assert build_dir(NaN, 100.0, 50.0, 49.0) == 0


def test_oi_window_never_spans_sessions() -> None:
    w = OiWin(2)
    assert [w.update("d1", 100.0 + i, 50.0 + i) for i in range(3)] == [0, 0, 1]
    assert w.update("d2", 5000.0, 60.0) == 0  # a new session (or a roll) starts a new window
    assert w.update("d2", 5001.0, 61.0) == 0
    assert w.update("d2", None, 62.0) == 0  # a missing minute clears it too
    assert w.update("d2", 5003.0, 63.0) == 0


def feed(pf: PoleFlag, rows: list[tuple[float, float, float, float]], day: str = "d1",
         oi0: float = 1000.0, doi: float = 10.0) -> list[FlagBreak | None]:  # fmt: skip
    out: list[FlagBreak | None] = []
    for i, (o, h, lo, c) in enumerate(rows):
        out.append(pf.step(day, f"t{i}", o, h, lo, c, 1.0, oi0 + doi * i))
    return out


def test_pole_flag_break_up() -> None:
    got = feed(PoleFlag(), [LEAD, *POLE, *FLAG, BREAK])
    assert all(x is None for x in got[:-1])
    b = got[-1]
    assert b is not None
    assert b.d == 1 and b.brk == 102.3 and abs(b.risk_f - (102.3 - 101.5)) < 1e-9
    assert b.flag_hi == 102.05 and b.flag_lo == 101.5
    assert b.doi == 70.0  # OI at the break (bar 8) minus OI at the pole's first bar (bar 1)


def test_pole_flag_break_down_mirrors() -> None:
    def flip(r: tuple[float, float, float, float]) -> tuple[float, float, float, float]:
        o, h, lo, c = r
        return (200 - o, 200 - lo, 200 - h, 200 - c)

    b = feed(PoleFlag(), [flip(x) for x in (LEAD, *POLE, *FLAG, BREAK)], doi=-5.0)[-1]
    assert b is not None and b.d == -1 and b.doi == -35.0


def test_pole_flag_retrace_too_deep_is_none() -> None:
    deep = (101.8, 101.9, 100.7, 100.9)  # 60 % of the pole
    assert all(x is None for x in feed(PoleFlag(), [LEAD, *POLE, deep, BREAK]))


def test_pole_flag_missing_oi_gives_nan_doi() -> None:
    pf = PoleFlag()
    rows = [LEAD, *POLE, *FLAG, BREAK]
    got = [pf.step("d1", f"t{i}", *r, 1.0, None) for i, r in enumerate(rows)]
    b = got[-1]
    assert b is not None and b.doi != b.doi


def test_iv_rank_na_then_rank() -> None:
    r = IvRank(hist=60, min_n=3, pct=20.0)
    assert [r.add(x) for x in (15.0, 14.0, 16.0)] == [None, None, None]
    assert r.add(None) is None and len(r.hist) == 3  # a day without IV adds nothing
    assert r.add(13.0) is True and r.add(20.0) is False


def test_state_round_trips() -> None:
    pf, w, r = PoleFlag(), OiWin(2), IvRank(60, 3, 20.0)
    rows = [LEAD, *POLE, *FLAG]
    feed(pf, rows)
    w.update("d1", 1.0, 2.0)
    r.add(15.0)
    pf2, w2, r2 = PoleFlag(), OiWin(2), IvRank(60, 3, 20.0)
    pf2.load(json.loads(json.dumps(pf.state(), allow_nan=False)))
    w2.load(json.loads(json.dumps(w.state(), allow_nan=False)))
    r2.load(json.loads(json.dumps(r.state(), allow_nan=False)))
    assert pf2.step("d1", "t8", *BREAK, 1.0, 1080.0) == pf.step("d1", "t8", *BREAK, 1.0, 1080.0)
    assert w2.update("d1", 3.0, 4.0) == w.update("d1", 3.0, 4.0)
    assert r2.hist == r.hist


def test_pole_flag_rejected_flag_keeps_the_counter_bar() -> None:
    """Review minor: the bar that rejects a flag (too deep) starts the next run, so a down pole of
    exactly pole_min bars that begins on it still counts."""
    deep = (102.0, 102.0, 100.4, 100.5)  # 75 % of the up pole: no flag, first bar of a down run
    down = [(100.5, 100.6, 99.9, 100.0), (100.0, 100.1, 99.4, 99.5)]
    flag = [(99.5, 99.8, 99.45, 99.7), (99.7, 99.75, 99.5, 99.6)]
    brk = (99.6, 99.6, 98.9, 99.0)
    got = feed(PoleFlag(), [LEAD, *POLE, deep, *down, *flag, brk])
    b = got[-1]
    assert b is not None and b.d == -1
    assert b.doi == 50.0  # OI from the deep bar (bar 5) to the break (bar 10)

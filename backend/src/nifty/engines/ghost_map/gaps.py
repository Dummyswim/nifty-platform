"""Gaps and trendlines (Part B G-01..G-05, G-07), across sessions (lines span days).

G-01: a gap up is a bar whose low is above the previous bar's high and whose high is above the
current leg's high (mirror down); fill status is ignored [S].
G-02: a gap in the other direction restarts the count at 1 [S].
G-03: at count 2, the line through the wick extremes of the two gap bars: lows for an up line,
highs for a down line ("gap_bars" anchoring; his "two top points" variant is not built) [S/I].
G-04: a touch is a visit (consecutive touching bars count once) within touch_atr ATR of the line
that closes on its side; touch 3 = no new trend entries, touch 4 arms the break [S].
G-05: the line is invalid once a close is valid_pts or more from its second point (300 NIFTY) and
broken by a close through it [S numbers, G reference point].
G-07: count 4 is reported (the 4th gap fills, a context for step 1b) [S].
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


@dataclass
class GapHit:
    kind: str  # gap | line | touch | broken | invalid
    d: int  # +1 up / -1 down
    t: datetime
    p: float
    extra: dict[str, Any] = field(default_factory=dict)


class Gaps:
    def __init__(self, touch_atr: float, valid_pts: float) -> None:
        self.touch_atr, self.valid_pts = touch_atr, valid_pts
        self.cnt, self.cnt_dir = 0, 0
        self.first: list[Any] | None = None  # [n, t, p] of the first gap bar of the count
        self.line: dict[str, Any] | None = None
        self.touching = False

    def value(self, n: int) -> float:
        ln = self.line
        assert ln is not None
        return float(ln["p1"] + (ln["p2"] - ln["p1"]) * (n - ln["n1"]) / (ln["n2"] - ln["n1"]))

    def step(
        self, n: int, t: datetime, o: float, h: float, lo: float, c: float,
        prev_h: float, prev_l: float, leg_hi: float, leg_lo: float, atr: float,
    ) -> list[GapHit]:  # fmt: skip
        out: list[GapHit] = []
        ln = self.line
        if ln is not None and n > ln["n2"]:
            d, lv = ln["d"], self.value(n)
            if abs(c - ln["p2"]) >= self.valid_pts:
                out.append(GapHit("invalid", d, t, c))
                self.line = None
            elif (d > 0 and c < lv) or (d < 0 and c > lv):
                out.append(GapHit("broken", d, t, c))
                self.line = None
            else:
                tol = self.touch_atr * atr if atr == atr else 0.0
                near = 0.0 if lo <= lv <= h else min(abs(lo - lv), abs(h - lv))
                touch = near <= tol
                if touch and not self.touching:
                    ln["touches"] += 1
                    k = ln["touches"]
                    out.append(GapHit("touch", d, t, lv, {"n": k, "arm": k == 4, "t1": ln["t1"]}))
                self.touching = touch
        d = 1 if lo > prev_h and h > leg_hi else -1 if h < prev_l and lo < leg_lo else 0
        if d:
            self.cnt = self.cnt + 1 if d == self.cnt_dir else 1
            self.cnt_dir = d
            p = lo if d > 0 else h
            out.append(GapHit("gap", d, t, p, {"cnt": self.cnt}))
            if self.cnt == 1:
                self.first = [n, t, p]
            elif self.cnt == 2 and self.first is not None:
                n1, t1, p1 = self.first
                self.line = {"d": d, "n1": n1, "t1": t1, "p1": p1, "n2": n, "t2": t, "p2": p,
                             "touches": 0}  # fmt: skip
                self.touching = False
                out.append(GapHit("line", d, t, p, dict(self.line)))
        return out

    def state(self) -> dict[str, Any]:
        ln = None
        if self.line is not None:
            ln = self.line | {"t1": self.line["t1"].isoformat(), "t2": self.line["t2"].isoformat()}
        first = None if self.first is None else [self.first[0], self.first[1].isoformat(),
                                                    self.first[2]]  # fmt: skip
        return {"cnt": self.cnt, "dir": self.cnt_dir, "first": first, "line": ln,
                "touching": self.touching}  # fmt: skip

    def load(self, st: dict[str, Any]) -> None:
        self.cnt, self.cnt_dir, self.touching = st["cnt"], st["dir"], st["touching"]
        f = st["first"]
        self.first = None if f is None else [f[0], datetime.fromisoformat(f[1]), f[2]]
        ln = st["line"]
        self.line = None if ln is None else ln | {
            "t1": datetime.fromisoformat(ln["t1"]), "t2": datetime.fromisoformat(ln["t2"])
        }  # fmt: skip

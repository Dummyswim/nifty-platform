"""Balu v3 params: every Balu v2.2 setting (its zones feed v3 unchanged) plus sweep/exit rules."""

from pydantic import Field

from nifty.engines.balu.params import BaluParams

V3_FIELDS = ("cost_pts", "min_rr", "stop_buf_pts", "target_fresh_only", "allow_projected_zones")


class BaluV3Params(BaluParams):
    cost_pts: float = Field(3.0, ge=0.0, le=50.0, title="Round-trip cost, points")
    min_rr: float = Field(1.5, ge=0.1, le=10.0, title="Minimum reward/risk after cost")
    stop_buf_pts: float = Field(2.0, ge=0.0, le=50.0, title="Stop this far beyond the sweep wick")
    # targets: only levels whose stops are still resting (fresh) or any level still on the chart
    target_fresh_only: bool = True
    # projected zones are drawn at a distance cap, not at a real swing level
    allow_projected_zones: bool = False

    def balu(self) -> BaluParams:
        return BaluParams(**self.model_dump(exclude=set(V3_FIELDS)))

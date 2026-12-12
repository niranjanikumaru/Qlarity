"""FastAPI router for coupled statistical timing analysis and quantum timing closure."""

from __future__ import annotations

from typing import Dict, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from .physics.timing import get_timing_preset, list_timing_presets
from .quantum.timing_opt import analyze_and_optimize_timing

router = APIRouter(prefix="/api/timing", tags=["timing"])


class TimingClosureRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    preset: str = Field(default="coupled_setup_hold_leakage", max_length=64)
    t_clk_ps: Optional[float] = Field(default=None, gt=200.0, le=2000.0)
    include_leakage_in_oracle: bool = Field(default=False)
    n_qaoa_stages: int = Field(default=4, ge=3, le=5)
    qaoa_reps: int = Field(default=2, ge=1, le=3)
    overflow_map: Optional[Dict[str, float]] = None
    seed: int = Field(default=42, ge=0, le=2147483647)


@router.get("/presets")
def timing_presets() -> dict:
    """List available coupled setup/hold/leakage macro presets."""
    return {"presets": list_timing_presets()}


@router.post("/analyze-and-optimize")
def timing_analyze_and_optimize(req: TimingClosureRequest) -> dict:
    """Run baseline STA -> MLAE/IQAE & Grover corner search -> QAOA repair -> post-opt verification."""
    try:
        macro = get_timing_preset(req.preset)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    if req.t_clk_ps is not None or req.overflow_map is not None:
        macro = macro.with_overrides(t_clk_ps=req.t_clk_ps, overflow_map=req.overflow_map)

    return analyze_and_optimize_timing(
        macro=macro,
        overflow_map=req.overflow_map,
        include_leakage_in_oracle=req.include_leakage_in_oracle,
        n_qaoa_stages=req.n_qaoa_stages,
        qaoa_reps=req.qaoa_reps,
        seed=req.seed,
    )

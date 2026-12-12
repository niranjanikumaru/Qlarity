"""FastAPI router for Challenge 4: Critical Path Identification, Setup/Hold Reduction,
and 8-Qubit Grover Root-Cause Attribution."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from .physics.critical_paths import get_critical_path_preset, list_critical_path_presets
from .quantum.grover_root_cause import analyze_critical_paths

router = APIRouter(prefix="/api/critical-paths", tags=["critical-paths"])


class CriticalPathAnalyzeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    preset: str = Field(default="balanced_setup_hold", max_length=64)
    t_clk_ps: Optional[float] = Field(default=None, gt=250.0, le=2000.0)
    grover_k: int = Field(default=2, ge=1, le=2)
    seed: int = Field(default=42, ge=0, le=2147483647)


@router.get("/presets")
def critical_path_presets() -> dict:
    """List available setup/hold critical-path diagnostic presets."""
    return {"presets": list_critical_path_presets()}


@router.post("/analyze")
def analyze_critical_paths_endpoint(req: CriticalPathAnalyzeRequest) -> dict:
    """Run signoff STA + 8-qubit Grover root-cause audit + ECO setup/hold closure."""
    try:
        macro = get_critical_path_preset(req.preset)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    if req.t_clk_ps is not None:
        macro = macro.with_overrides(t_clk_ps=req.t_clk_ps)

    return analyze_critical_paths(
        macro=macro,
        grover_k=req.grover_k,
        seed=req.seed,
    )

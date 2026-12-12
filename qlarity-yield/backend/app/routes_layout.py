"""routes_layout.py — Isolated FastAPI APIRouter for Challenges 1 & 2 (Density + Routing Congestion).

Endpoints:
  GET  /api/layout/presets   — list available 4x4 physical design presets
  POST /api/layout/optimize  — run Density QAOA -> Routing Congestion QAOA protocol
"""

from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from .physics.layout_congestion import (
    PRESET_SPECS,
    build_layout_scenario,
    evaluate_layout,
    get_presets,
)
from .quantum.qaoa_layout import (
    solve_density_qaoa,
    solve_routing_congestion_qaoa,
)


router = APIRouter(prefix="/api/layout", tags=["layout-congestion"])


class LayoutOptimizeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    preset_id: str = Field(default="center_hotspot", description="Physical design preset identifier")
    target_util: float = Field(
        default=0.72,
        ge=0.40,
        le=0.95,
        description="Target tile placement utilization (0.40 - 0.95)",
    )
    qaoa_reps: int = Field(default=1, ge=1, le=2, description="Shallow QAOA ansatz depth (1 or 2)")
    shots: int = Field(default=1024, ge=128, le=8192, description="Sampler shots per circuit evaluation")
    seed: int = Field(default=42, ge=0, le=2147483647, description="Deterministic RNG seed")
    beta_delay: float = Field(
        default=0.18,
        ge=0.0,
        le=2.0,
        description="Congestion-to-wire-delay slope beta in 1 + beta * overflow",
    )
    backend_mode: Literal["simulator", "ibm_runtime"] = Field(
        default="simulator",
        description="Execution backend ('simulator' default or 'ibm_runtime' if credentials exist)",
    )


def run_layout_protocol(req: LayoutOptimizeRequest) -> Dict[str, Any]:
    """Execute Challenge 1 (Density QAOA) followed by Challenge 2 (Routing Congestion QAOA)."""
    if req.preset_id not in PRESET_SPECS:
        raise ValueError(f"Unknown preset_id {req.preset_id!r}. Available: {list(PRESET_SPECS)}")

    initial_block = build_layout_scenario(
        preset_id=req.preset_id,
        target_util=req.target_util,
        seed=req.seed,
        beta_delay=req.beta_delay,
    )
    before_snapshot = evaluate_layout(initial_block)

    post_density_block, density_report = solve_density_qaoa(
        initial_block,
        reps=req.qaoa_reps,
        shots=req.shots,
        seed=req.seed,
        backend_mode=req.backend_mode,
    )
    after_density_snapshot = evaluate_layout(post_density_block)

    final_block, routing_report = solve_routing_congestion_qaoa(
        post_density_block,
        reps=req.qaoa_reps,
        shots=req.shots,
        seed=req.seed,
        backend_mode=req.backend_mode,
    )
    after_snapshot = evaluate_layout(final_block)

    bm = before_snapshot["metrics"]
    am = after_snapshot["metrics"]

    peak_before = float(bm["peak_utilization"])
    peak_after = float(am["peak_utilization"])
    peak_red_pct = ((peak_before - peak_after) / peak_before * 100.0) if peak_before > 0 else 0.0

    ov_before = float(bm["total_routing_overflow_tracks"])
    ov_after = float(am["total_routing_overflow_tracks"])
    ov_cleared_pct = ((ov_before - ov_after) / ov_before * 100.0) if ov_before > 0 else 0.0

    dov_before = float(bm["total_density_overflow"])
    dov_after = float(am["total_density_overflow"])
    dov_cleared_pct = ((dov_before - dov_after) / dov_before * 100.0) if dov_before > 0 else 0.0

    wl_before = float(bm["total_wirelength_um"])
    wl_after = float(am["total_wirelength_um"])
    wl_delta_pct = ((wl_after - wl_before) / wl_before * 100.0) if wl_before > 0 else 0.0

    return {
        "schema_version": "1.0.0",
        "preset": PRESET_SPECS[req.preset_id],
        "parameters": req.model_dump(),
        "before": before_snapshot,
        "after_density": after_density_snapshot,
        "after": after_snapshot,
        "density_solver": density_report,
        "routing_solver": routing_report,
        "summary": {
            "peak_utilization_before": peak_before,
            "peak_utilization_after": peak_after,
            "peak_density_reduction_pct": round(peak_red_pct, 2),
            "density_overflow_before": dov_before,
            "density_overflow_after": dov_after,
            "density_overflow_cleared_pct": round(dov_cleared_pct, 2),
            "total_overflow_before": ov_before,
            "total_overflow_after": ov_after,
            "overflow_cleared_pct": round(ov_cleared_pct, 2),
            "peak_edge_congestion_before": bm["peak_edge_congestion_ratio"],
            "peak_edge_congestion_after": am["peak_edge_congestion_ratio"],
            "congested_edges_before": bm["congested_edge_count"],
            "congested_edges_after": am["congested_edge_count"],
            "wirelength_before_um": wl_before,
            "wirelength_after_um": wl_after,
            "wirelength_delta_pct": round(wl_delta_pct, 2),
            "mean_delay_multiplier_before": bm["mean_congestion_delay_multiplier"],
            "mean_delay_multiplier_after": am["mean_congestion_delay_multiplier"],
            "max_delay_multiplier_before": bm["max_congestion_delay_multiplier"],
            "max_delay_multiplier_after": am["max_congestion_delay_multiplier"],
            "density_approx_ratio": density_report["approximation_ratio"],
            "routing_approx_ratio": routing_report["approximation_ratio"],
        },
    }


@router.get("/presets")
async def list_layout_presets() -> Dict[str, Any]:
    """Return available physical design layout presets."""
    return {
        "schema_version": "1.0.0",
        "presets": get_presets(),
    }


@router.post("/optimize")
async def optimize_layout(req: LayoutOptimizeRequest) -> Dict[str, Any]:
    """Run Density QAOA -> Routing Congestion QAOA protocol synchronously."""
    try:
        return run_layout_protocol(req)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

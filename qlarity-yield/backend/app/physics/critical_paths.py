"""Critical path identification, setup/hold cross-coupling physics, and ECO solver.

Reuses Qlarity's MOSFET leakage (``physics/leakage.py``) and Sakurai-Newton / RC
delay primitives (``physics/timing.py``) without altering any existing module.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Literal, Optional, Sequence, Tuple

import numpy as np
from qiskit import QuantumCircuit
from qiskit.circuit.library import QAOAAnsatz
from qiskit.primitives import StatevectorSampler
from qiskit.quantum_info import SparsePauliOp
from qiskit.transpiler.preset_passmanagers import generate_preset_pass_manager
from scipy.optimize import minimize

from .leakage import NominalDevice, OperatingPoint, compute_leakage
from .timing import compute_hold_slack_ps, compute_setup_slack_ps, gate_delay_ps, wire_delay_ps


class EcoAction(str, Enum):
    SVT = "SVT"
    LVT_SWAP = "LVT_SWAP"
    GATE_UPSIZE = "GATE_UPSIZE"
    WIRE_BUFFER = "WIRE_BUFFER"
    DELAY_BUFFER = "DELAY_BUFFER"
    HVT_SWAP = "HVT_SWAP"


_ECO_SPEC: Dict[EcoAction, Dict[str, Any]] = {
    EcoAction.SVT: {
        "badge": "",
        "label": "SVT (Baseline)",
        "dvth_mV": 0.0,
        "width_scale": 1.0,
        "drive_mult": 1.0,
        "wire_rc_mult": 1.0,
        "buf_max_ps": 0.0,
        "buf_min_ps": 0.0,
        "direction": "neutral",
    },
    EcoAction.LVT_SWAP: {
        "badge": "SVT→LVT",
        "label": "SVT → LVT Swap",
        "dvth_mV": -82.0,
        "width_scale": 1.35,
        "drive_mult": 0.88,
        "wire_rc_mult": 1.0,
        "buf_max_ps": 0.0,
        "buf_min_ps": 0.0,
        "direction": "setup",
    },
    EcoAction.GATE_UPSIZE: {
        "badge": "Upsize +2x",
        "label": "Gate Upsize +2x",
        "dvth_mV": -48.0,
        "width_scale": 1.85,
        "drive_mult": 0.78,
        "wire_rc_mult": 0.94,
        "buf_max_ps": 0.0,
        "buf_min_ps": 0.0,
        "direction": "setup",
    },
    EcoAction.WIRE_BUFFER: {
        "badge": "Wire Buf",
        "label": "Repeater Wire Buffer",
        "dvth_mV": -18.0,
        "width_scale": 1.30,
        "drive_mult": 0.95,
        "wire_rc_mult": 0.48,
        "buf_max_ps": 0.0,
        "buf_min_ps": 0.0,
        "direction": "setup",
    },
    EcoAction.DELAY_BUFFER: {
        "badge": "+BUF",
        "label": "Delay Buffer Insertion",
        "dvth_mV": 15.0,
        "width_scale": 1.20,
        "drive_mult": 1.0,
        "wire_rc_mult": 1.0,
        "buf_max_ps": 38.0,
        "buf_min_ps": 34.0,
        "direction": "hold",
    },
    EcoAction.HVT_SWAP: {
        "badge": "→HVT",
        "label": "SVT → HVT Swap",
        "dvth_mV": 75.0,
        "width_scale": 0.85,
        "drive_mult": 1.12,
        "wire_rc_mult": 1.0,
        "buf_max_ps": 14.0,
        "buf_min_ps": 12.0,
        "direction": "hold",
    },
}


@dataclass(frozen=True)
class CriticalStage:
    stage_id: str
    label: str
    col: int
    row: int
    k_gate: float
    c_load_fF: float
    t_rc_0_ps: float
    default_overflow: float = 0.0
    beta_congestion: float = 0.35
    base_width_um: float = 1.0
    alpha_power: float = 1.35
    eco_action: EcoAction = EcoAction.SVT

    def with_action(self, action: EcoAction) -> "CriticalStage":
        return CriticalStage(
            stage_id=self.stage_id,
            label=self.label,
            col=self.col,
            row=self.row,
            k_gate=self.k_gate,
            c_load_fF=self.c_load_fF,
            t_rc_0_ps=self.t_rc_0_ps,
            default_overflow=self.default_overflow,
            beta_congestion=self.beta_congestion,
            base_width_um=self.base_width_um,
            alpha_power=self.alpha_power,
            eco_action=action,
        )


@dataclass(frozen=True)
class CriticalPathDef:
    path_id: str
    label: str
    nominal_role: Literal["setup_critical", "hold_critical", "dual_coupled", "balanced"]
    stage_ids: Tuple[str, ...]
    base_skew_ps: float = 0.0
    t_clk_q_max_ps: float = 68.0
    t_clk_q_min_ps: float = 50.0
    t_setup_ps: float = 40.0
    t_hold_ps: float = 34.0


@dataclass(frozen=True)
class CriticalPathMacro:
    preset_id: str
    name: str
    description: str
    t_clk_ps: float
    v_dd_V: float = 1.0
    temperature_K: float = 300.0
    sigma_vth_mV: float = 22.0
    sigma_leff_nm: float = 3.5
    gamma_leff: float = 2.0
    wire_rc_scale: float = 1.0
    hold_skew_offset_ps: float = 0.0
    i_leak_limit_nW: float = 6.5
    stages: Tuple[CriticalStage, ...] = ()
    paths: Tuple[CriticalPathDef, ...] = ()
    device: NominalDevice = field(default_factory=NominalDevice)

    def stage_map(self) -> Dict[str, CriticalStage]:
        return {s.stage_id: s for s in self.stages}

    def with_overrides(
        self,
        t_clk_ps: Optional[float] = None,
        stage_actions: Optional[Dict[str, EcoAction]] = None,
    ) -> "CriticalPathMacro":
        new_stages = tuple(
            s.with_action(stage_actions[s.stage_id]) if (stage_actions and s.stage_id in stage_actions) else s
            for s in self.stages
        )
        return CriticalPathMacro(
            preset_id=self.preset_id,
            name=self.name,
            description=self.description,
            t_clk_ps=float(t_clk_ps) if t_clk_ps is not None else self.t_clk_ps,
            v_dd_V=self.v_dd_V,
            temperature_K=self.temperature_K,
            sigma_vth_mV=self.sigma_vth_mV,
            sigma_leff_nm=self.sigma_leff_nm,
            gamma_leff=self.gamma_leff,
            wire_rc_scale=self.wire_rc_scale,
            hold_skew_offset_ps=self.hold_skew_offset_ps,
            i_leak_limit_nW=self.i_leak_limit_nW,
            stages=new_stages,
            paths=self.paths,
            device=self.device,
        )


def _base_stages() -> Tuple[CriticalStage, ...]:
    return (
        CriticalStage("ST_ALU_PRE", "ALU_Precharge", col=0, row=0, k_gate=3.20, c_load_fF=10.5, t_rc_0_ps=28.0, default_overflow=0.35),
        CriticalStage("ST_MAC_PP", "MAC_PartialProd", col=0, row=1, k_gate=3.15, c_load_fF=10.2, t_rc_0_ps=26.0, default_overflow=0.30),
        CriticalStage("ST_XBAR_IN", "Crossbar_Ingress", col=0, row=2, k_gate=2.25, c_load_fF=9.0, t_rc_0_ps=56.0, default_overflow=0.95),
        CriticalStage("ST_BYP_IN", "Bypass_Mux_In", col=0, row=3, k_gate=1.35, c_load_fF=5.5, t_rc_0_ps=9.0, default_overflow=0.05),
        CriticalStage("ST_ALU_CRY", "ALU_Carry", col=1, row=0, k_gate=3.65, c_load_fF=11.4, t_rc_0_ps=34.0, default_overflow=0.50),
        CriticalStage("ST_MAC_CSA", "MAC_Compress", col=1, row=1, k_gate=3.45, c_load_fF=10.8, t_rc_0_ps=30.0, default_overflow=0.40),
        CriticalStage("ST_XBAR_SW", "Crossbar_Switch", col=1, row=2, k_gate=2.40, c_load_fF=9.4, t_rc_0_ps=66.0, default_overflow=1.10),
        CriticalStage("ST_TAG_CMP", "Cache_Tag_Cmp", col=1, row=3, k_gate=1.40, c_load_fF=5.6, t_rc_0_ps=9.0, default_overflow=0.05),
        CriticalStage("ST_ALU_SUM", "ALU_Sum_Out", col=2, row=0, k_gate=3.05, c_load_fF=10.0, t_rc_0_ps=27.0, default_overflow=0.35),
        CriticalStage("ST_HOLD_TAP", "Shared_Hold_Tap", col=2, row=3, k_gate=1.42, c_load_fF=5.8, t_rc_0_ps=10.0, default_overflow=0.05),
    )


def _base_paths() -> Tuple[CriticalPathDef, ...]:
    return (
        CriticalPathDef("ALU_Carry", "ALU_Carry", "setup_critical", ("ST_ALU_PRE", "ST_ALU_CRY", "ST_ALU_SUM"), base_skew_ps=-4.0),
        CriticalPathDef("MAC_Accum", "MAC_Accum", "setup_critical", ("ST_MAC_PP", "ST_MAC_CSA", "ST_ALU_SUM"), base_skew_ps=-3.0),
        CriticalPathDef("Crossbar_Long", "Crossbar_Long", "setup_critical", ("ST_XBAR_IN", "ST_XBAR_SW", "ST_ALU_SUM"), base_skew_ps=-5.0),
        CriticalPathDef("Shared_Mux_Path", "Shared_Mux_Path", "dual_coupled", ("ST_ALU_PRE", "ST_MAC_CSA", "ST_HOLD_TAP"), base_skew_ps=12.0),
        CriticalPathDef("Bypass_Short", "Bypass_Short", "hold_critical", ("ST_BYP_IN", "ST_HOLD_TAP"), base_skew_ps=18.0),
        CriticalPathDef("Cache_Tag_Fast", "Cache_Tag_Fast", "hold_critical", ("ST_BYP_IN", "ST_TAG_CMP"), base_skew_ps=15.0),
        CriticalPathDef("MAC_Bypass_Mid", "MAC_Bypass_Mid", "balanced", ("ST_MAC_PP", "ST_HOLD_TAP"), base_skew_ps=10.0),
        CriticalPathDef("Xbar_Fast_Ctrl", "Xbar_Fast_Ctrl", "balanced", ("ST_XBAR_IN", "ST_TAG_CMP"), base_skew_ps=4.0),
    )


def _build_presets() -> Dict[str, CriticalPathMacro]:
    stages = _base_stages()
    paths = _base_paths()
    return {
        "balanced_setup_hold": CriticalPathMacro(
            preset_id="balanced_setup_hold",
            name="Balanced Setup & Hold",
            description="Setup violations on ALU/Crossbar paired with short-path hold races on Bypass & Tag paths.",
            t_clk_ps=574.0,
            sigma_vth_mV=28.0,
            sigma_leff_nm=3.2,
            gamma_leff=2.1,
            wire_rc_scale=1.0,
            hold_skew_offset_ps=4.0,
            i_leak_limit_nW=7.5,
            stages=stages,
            paths=paths,
        ),
        "litho_gate_length_drift": CriticalPathMacro(
            preset_id="litho_gate_length_drift",
            name="Gate-Length & Congestion Drift",
            description="Lithographic delta-Leff drift and dense routing congestion driving late arrival setup failures.",
            t_clk_ps=672.0,
            sigma_vth_mV=12.0,
            sigma_leff_nm=4.6,
            gamma_leff=3.2,
            wire_rc_scale=1.22,
            hold_skew_offset_ps=4.0,
            i_leak_limit_nW=7.5,
            stages=stages,
            paths=paths,
        ),
        "clock_tree_skew_stress": CriticalPathMacro(
            preset_id="clock_tree_skew_stress",
            name="Clock-Skew Hold Stress",
            description="Elevated capture clock skew and fast-Vth silicon stressing minimum-delay hold margins.",
            t_clk_ps=538.0,
            sigma_vth_mV=36.0,
            sigma_leff_nm=1.6,
            gamma_leff=1.1,
            wire_rc_scale=0.92,
            hold_skew_offset_ps=10.0,
            i_leak_limit_nW=7.5,
            stages=stages,
            paths=paths,
        ),
    }


CRITICAL_PRESETS: Dict[str, CriticalPathMacro] = _build_presets()


def list_critical_path_presets() -> List[Dict[str, Any]]:
    return [
        {
            "id": p.preset_id,
            "name": p.name,
            "description": p.description,
            "t_clk_ps": p.t_clk_ps,
            "i_leak_limit_nW": p.i_leak_limit_nW,
        }
        for p in CRITICAL_PRESETS.values()
    ]


def get_critical_path_preset(preset_id: str) -> CriticalPathMacro:
    if preset_id not in CRITICAL_PRESETS:
        raise KeyError(f"Unknown critical path preset '{preset_id}'. Available: {list(CRITICAL_PRESETS.keys())}")
    return CRITICAL_PRESETS[preset_id]


def evaluate_stage_physics(
    stage: CriticalStage,
    macro: CriticalPathMacro,
    delta_vth_mV: float = 0.0,
    delta_leff_nm: float = 0.0,
    wire_rc_delta: float = 0.15,
) -> Dict[str, Any]:
    """Compute stage gate/wire/buffer delay and leakage using Qlarity physics."""
    dev = macro.device
    spec = _ECO_SPEC[stage.eco_action]
    v_th_cell_V = dev.Vth0_V + spec["dvth_mV"] * 1e-3
    op = OperatingPoint(
        Vds=macro.v_dd_V,
        Vgs=0.0,
        Vbs=0.0,
        temperature_K=macro.temperature_K,
        W_um=stage.base_width_um * spec["width_scale"],
    )
    i_off_A, _ = compute_leakage(
        delta_L_nm=float(delta_leff_nm),
        delta_tox_nm=0.0,
        delta_vth_mV=spec["dvth_mV"] + float(delta_vth_mV),
        op=op,
        device=dev,
    )
    base_gate = gate_delay_ps(
        k_gate=stage.k_gate,
        c_load_fF=stage.c_load_fF,
        v_dd_V=macro.v_dd_V,
        v_th_cell_V=v_th_cell_V,
        delta_vth_V=float(delta_vth_mV) * 1e-3,
        delta_leff_nm=float(delta_leff_nm),
        alpha=stage.alpha_power,
        device=dev,
    )
    # Channel-length exponent amplification beyond linear L_eff/L0 factor
    l_ratio = (dev.L0_nm + float(delta_leff_nm)) / dev.L0_nm
    leff_extra = l_ratio ** (macro.gamma_leff - 1.0)
    t_gate = base_gate * leff_extra * spec["drive_mult"]

    base_wire = wire_delay_ps(stage.t_rc_0_ps * macro.wire_rc_scale, edge_overflow=stage.default_overflow, beta=stage.beta_congestion)
    t_wire = base_wire * spec["wire_rc_mult"] * (1.0 + float(wire_rc_delta))

    d_max = t_gate + t_wire + spec["buf_max_ps"]
    d_min = 0.80 * t_gate + 0.86 * t_wire + spec["buf_min_ps"]
    leak_nW = float(macro.v_dd_V) * i_off_A * 1e9

    return {
        "stage_id": stage.stage_id,
        "label": stage.label,
        "col": stage.col,
        "row": stage.row,
        "eco_action": stage.eco_action.value,
        "eco_badge": spec["badge"],
        "eco_label": spec["label"],
        "edited": stage.eco_action != EcoAction.SVT,
        "gate_delay_ps": round(float(t_gate), 2),
        "wire_delay_ps": round(float(t_wire), 2),
        "buffer_delay_ps": round(float(spec["buf_max_ps"]), 2),
        "stage_delay_max_ps": round(float(d_max), 2),
        "stage_delay_min_ps": round(float(d_min), 2),
        "leakage_nW": round(float(leak_nW), 4),
    }


def evaluate_critical_macro(
    macro: CriticalPathMacro,
    delta_vth_mV: float = 0.0,
    delta_leff_nm: float = 0.0,
    wire_rc_delta: float = 0.15,
    clock_skew_delta_ps: float = 0.0,
) -> Dict[str, Any]:
    """Evaluate all paths & stages at a concrete (dVth, dLeff, wire_rc, skew) corner."""
    stage_eval: Dict[str, Dict[str, Any]] = {
        st.stage_id: evaluate_stage_physics(
            st,
            macro=macro,
            delta_vth_mV=delta_vth_mV,
            delta_leff_nm=delta_leff_nm,
            wire_rc_delta=wire_rc_delta,
        )
        for st in macro.stages
    }

    nom_gate = gate_delay_ps(1.0, 1.0, macro.v_dd_V, macro.device.Vth0_V, 0.0, 0.0, 1.35, macro.device)
    cur_gate = gate_delay_ps(
        1.0, 1.0, macro.v_dd_V, macro.device.Vth0_V, delta_vth_mV * 1e-3, delta_leff_nm, 1.35, macro.device
    )
    clk_q_scale = cur_gate / nom_gate

    path_results: List[Dict[str, Any]] = []
    setup_slacks: List[float] = []
    hold_slacks: List[float] = []

    for p in macro.paths:
        d_max = sum(stage_eval[sid]["stage_delay_max_ps"] for sid in p.stage_ids)
        d_min = sum(stage_eval[sid]["stage_delay_min_ps"] for sid in p.stage_ids)
        t_clk_q_max = p.t_clk_q_max_ps * clk_q_scale
        t_clk_q_min = p.t_clk_q_min_ps * clk_q_scale
        eff_skew = p.base_skew_ps + macro.hold_skew_offset_ps + float(clock_skew_delta_ps)

        s_setup = compute_setup_slack_ps(macro.t_clk_ps, eff_skew, p.t_setup_ps, t_clk_q_max, d_max)
        s_hold = compute_hold_slack_ps(t_clk_q_min, d_min, p.t_hold_ps, eff_skew)
        setup_slacks.append(s_setup)
        hold_slacks.append(s_hold)

        has_setup_fail = s_setup < 0.0
        has_hold_fail = s_hold < 0.0
        if has_setup_fail and has_hold_fail:
            v_type = "DUAL_CONSTRAINED"
        elif has_setup_fail:
            v_type = "SETUP_VIOLATION"
        elif has_hold_fail:
            v_type = "HOLD_VIOLATION"
        elif p.nominal_role == "dual_coupled":
            v_type = "DUAL_CONSTRAINED"
        else:
            v_type = "PASS"

        applied_fixes = [
            stage_eval[sid]["eco_badge"]
            for sid in p.stage_ids
            if stage_eval[sid]["eco_badge"]
        ]

        gate_sum = sum(stage_eval[sid]["gate_delay_ps"] for sid in p.stage_ids)
        wire_sum = sum(stage_eval[sid]["wire_delay_ps"] for sid in p.stage_ids)

        path_results.append(
            {
                "path_id": p.path_id,
                "label": p.label,
                "nominal_role": p.nominal_role,
                "stage_ids": list(p.stage_ids),
                "arrival_max_ps": round(t_clk_q_max + d_max, 2),
                "arrival_min_ps": round(t_clk_q_min + d_min, 2),
                "gate_delay_ps": round(gate_sum, 2),
                "wire_delay_ps": round(wire_sum, 2),
                "slack_setup_ps": round(s_setup, 2),
                "slack_hold_ps": round(s_hold, 2),
                "worst_slack_ps": round(min(s_setup, s_hold), 2),
                "violation_type": v_type,
                "setup_violating": has_setup_fail,
                "hold_violating": has_hold_fail,
                "applied_fixes": applied_fixes,
            }
        )

    path_results.sort(key=lambda r: r["worst_slack_ps"])
    min_setup = float(min(setup_slacks))
    min_hold = float(min(hold_slacks))
    setup_wns = min(0.0, min_setup)
    hold_wns = min(0.0, min_hold)
    setup_tns = sum(min(0.0, s) for s in setup_slacks)
    hold_tns = sum(min(0.0, s) for s in hold_slacks)
    setup_violations = sum(1 for s in setup_slacks if s < 0.0)
    hold_violations = sum(1 for s in hold_slacks if s < 0.0)
    total_leak = sum(st["leakage_nW"] for st in stage_eval.values())

    return {
        "setup_wns_ps": round(setup_wns, 2),
        "hold_wns_ps": round(hold_wns, 2),
        "setup_tns_ps": round(setup_tns, 2),
        "hold_tns_ps": round(hold_tns, 2),
        "min_setup_slack_ps": round(min_setup, 2),
        "min_hold_slack_ps": round(min_hold, 2),
        "setup_violations": setup_violations,
        "hold_violations": hold_violations,
        "any_violation": (setup_violations + hold_violations) > 0,
        "total_leakage_nW": round(total_leak, 4),
        "within_leakage_budget": total_leak <= macro.i_leak_limit_nW,
        "stages": [stage_eval[st.stage_id] for st in macro.stages],
        "paths": path_results,
    }


def evaluate_signoff_macro(macro: CriticalPathMacro) -> Dict[str, Any]:
    """Signoff 2-sigma SS/FF PVT evaluation capturing both slow setup (+2sigma, +40% wire RC, -10ps skew)
    and fast hold (-2sigma, 0% wire RC, +20ps skew) corners concurrently."""
    slow = evaluate_critical_macro(
        macro,
        delta_vth_mV=2.0 * macro.sigma_vth_mV,
        delta_leff_nm=2.0 * macro.sigma_leff_nm,
        wire_rc_delta=0.40,
        clock_skew_delta_ps=-10.0,
    )
    fast = evaluate_critical_macro(
        macro,
        delta_vth_mV=-2.0 * macro.sigma_vth_mV,
        delta_leff_nm=-2.0 * macro.sigma_leff_nm,
        wire_rc_delta=0.0,
        clock_skew_delta_ps=20.0,
    )

    slow_by_id = {p["path_id"]: p for p in slow["paths"]}
    fast_by_id = {p["path_id"]: p for p in fast["paths"]}

    merged_paths: List[Dict[str, Any]] = []
    for p_def in macro.paths:
        sp = slow_by_id[p_def.path_id]
        fp = fast_by_id[p_def.path_id]
        s_setup = sp["slack_setup_ps"]
        s_hold = fp["slack_hold_ps"]
        has_setup_fail = s_setup < 0.0
        has_hold_fail = s_hold < 0.0
        if has_setup_fail and has_hold_fail:
            v_type = "DUAL_CONSTRAINED"
        elif has_setup_fail:
            v_type = "SETUP_VIOLATION"
        elif has_hold_fail:
            v_type = "HOLD_VIOLATION"
        elif p_def.nominal_role == "dual_coupled":
            v_type = "DUAL_CONSTRAINED"
        else:
            v_type = "PASS"

        merged_paths.append(
            {
                "path_id": p_def.path_id,
                "label": p_def.label,
                "nominal_role": p_def.nominal_role,
                "stage_ids": list(p_def.stage_ids),
                "gate_delay_ps": sp["gate_delay_ps"],
                "wire_delay_ps": sp["wire_delay_ps"],
                "arrival_max_ps": sp["arrival_max_ps"],
                "arrival_min_ps": fp["arrival_min_ps"],
                "slack_setup_ps": s_setup,
                "slack_hold_ps": s_hold,
                "worst_slack_ps": round(min(s_setup, s_hold), 2),
                "violation_type": v_type,
                "setup_violating": has_setup_fail,
                "hold_violating": has_hold_fail,
                "applied_fixes": sp["applied_fixes"],
            }
        )

    merged_paths.sort(key=lambda r: r["worst_slack_ps"])
    min_setup = min(p["slack_setup_ps"] for p in merged_paths)
    min_hold = min(p["slack_hold_ps"] for p in merged_paths)
    setup_violations = sum(1 for p in merged_paths if p["setup_violating"])
    hold_violations = sum(1 for p in merged_paths if p["hold_violating"])
    total_leak = slow["total_leakage_nW"]

    return {
        "setup_wns_ps": round(min(0.0, min_setup), 2),
        "hold_wns_ps": round(min(0.0, min_hold), 2),
        "min_setup_slack_ps": round(min_setup, 2),
        "min_hold_slack_ps": round(min_hold, 2),
        "setup_violations": setup_violations,
        "hold_violations": hold_violations,
        "any_violation": (setup_violations + hold_violations) > 0,
        "total_leakage_nW": round(total_leak, 4),
        "within_leakage_budget": total_leak <= macro.i_leak_limit_nW,
        "stages": slow["stages"],
        "paths": merged_paths,
    }


def solve_setup_hold_eco(
    macro: CriticalPathMacro,
    setup_top_factor: str,
    hold_top_factor: str,
    seed: int = 42,
) -> Dict[str, Any]:
    """Grover-guided coupled Setup + Hold + Cross-Violation QUBO repaired via 8-qubit QAOA."""
    # Map Grover's #1 Setup driver to the physically best setup ECO primitive
    if "Wire RC" in setup_top_factor:
        setup_eco_map = {
            "ST_XBAR_IN": EcoAction.WIRE_BUFFER,
            "ST_XBAR_SW": EcoAction.WIRE_BUFFER,
            "ST_ALU_PRE": EcoAction.GATE_UPSIZE,
            "ST_ALU_CRY": EcoAction.GATE_UPSIZE,
            "ST_ALU_SUM": EcoAction.LVT_SWAP,
            "ST_MAC_PP": EcoAction.GATE_UPSIZE,
            "ST_MAC_CSA": EcoAction.WIRE_BUFFER,
        }
    elif "Gate Length" in setup_top_factor:
        setup_eco_map = {
            "ST_ALU_PRE": EcoAction.GATE_UPSIZE,
            "ST_ALU_CRY": EcoAction.GATE_UPSIZE,
            "ST_ALU_SUM": EcoAction.LVT_SWAP,
            "ST_MAC_PP": EcoAction.GATE_UPSIZE,
            "ST_MAC_CSA": EcoAction.GATE_UPSIZE,
            "ST_XBAR_IN": EcoAction.WIRE_BUFFER,
            "ST_XBAR_SW": EcoAction.WIRE_BUFFER,
        }
    else:
        setup_eco_map = {
            "ST_ALU_PRE": EcoAction.LVT_SWAP,
            "ST_ALU_CRY": EcoAction.LVT_SWAP,
            "ST_ALU_SUM": EcoAction.LVT_SWAP,
            "ST_MAC_PP": EcoAction.LVT_SWAP,
            "ST_MAC_CSA": EcoAction.LVT_SWAP,
            "ST_XBAR_IN": EcoAction.WIRE_BUFFER,
            "ST_XBAR_SW": EcoAction.GATE_UPSIZE,
        }

    hold_eco_map = {
        "ST_BYP_IN": EcoAction.DELAY_BUFFER,
        "ST_HOLD_TAP": EcoAction.DELAY_BUFFER,
        "ST_TAG_CMP": EcoAction.DELAY_BUFFER if "Skew" in hold_top_factor else EcoAction.HVT_SWAP,
    }

    baseline_signoff = evaluate_signoff_macro(macro)
    baseline_setup_fail_ids = {p["path_id"] for p in baseline_signoff["paths"] if p["setup_violating"]}
    baseline_hold_fail_ids = {p["path_id"] for p in baseline_signoff["paths"] if p["hold_violating"]}

    # Select 4 key candidate stages (8 qubits = 2 bits/stage: fast bit vs slow bit)
    # 2 setup-heavy stages + 2 hold-heavy stages so cross-coupling is explicitly modeled
    candidate_stages = ["ST_ALU_CRY", "ST_XBAR_SW", "ST_BYP_IN", "ST_TAG_CMP"]
    n_stages = len(candidate_stages)
    n_qubits = 2 * n_stages  # 8 qubits

    def decode_actions(bits: Sequence[int]) -> Tuple[Dict[str, EcoAction], int]:
        actions: Dict[str, EcoAction] = {}
        conflicts = 0
        for idx, sid in enumerate(candidate_stages):
            x_fast = int(bits[2 * idx])
            x_slow = int(bits[2 * idx + 1])
            if x_fast == 1 and x_slow == 1:
                conflicts += 1
                actions[sid] = EcoAction.SVT
            elif x_fast == 1:
                actions[sid] = setup_eco_map.get(sid, EcoAction.LVT_SWAP)
            elif x_slow == 1:
                actions[sid] = hold_eco_map.get(sid, EcoAction.DELAY_BUFFER)
            else:
                actions[sid] = EcoAction.SVT
        return actions, conflicts

    # Evaluate all 256 configurations exact-QUBO energies
    energies = np.zeros(1 << n_qubits, dtype=float)
    for b_int in range(1 << n_qubits):
        bits = [(b_int >> q) & 1 for q in range(n_qubits)]
        actions, conflicts = decode_actions(bits)
        ev = evaluate_signoff_macro(macro.with_overrides(stage_actions=actions))
        setup_pen = sum(max(0.0, -p["slack_setup_ps"]) for p in ev["paths"])
        hold_pen = sum(max(0.0, -p["slack_hold_ps"]) for p in ev["paths"])
        leak_pen = max(0.0, ev["total_leakage_nW"] - macro.i_leak_limit_nW) * 18.0 + ev["total_leakage_nW"] * 0.4
        eco_area_pen = sum(2.5 for act in actions.values() if act != EcoAction.SVT)
        energies[b_int] = 4.5 * setup_pen + 5.0 * hold_pen + leak_pen + eco_area_pen + 180.0 * conflicts

    # Convert diagonal bitstring costs into QAOA Ising Hamiltonian H_c
    pauli_terms: List[Tuple[str, float]] = []
    # Exact Walsh-Hadamard transform of diagonal energies -> Z Pauli expansion
    # Keep dominant 1-local & 2-local terms for compact 8-qubit QAOA circuit
    z_coeffs: Dict[int, float] = {}
    zz_coeffs: Dict[Tuple[int, int], float] = {}
    const = float(np.mean(energies))
    all_states = np.arange(1 << n_qubits)
    signs = np.array([1.0 - 2.0 * ((all_states >> q) & 1) for q in range(n_qubits)])  # +1 for |0>, -1 for |1>
    for q in range(n_qubits):
        c1 = float(np.mean(energies * signs[q]))
        if abs(c1) > 1e-4:
            z_coeffs[q] = c1
    for q1 in range(n_qubits):
        for q2 in range(q1 + 1, n_qubits):
            c2 = float(np.mean(energies * signs[q1] * signs[q2]))
            if abs(c2) > 1e-4:
                zz_coeffs[(q1, q2)] = c2

    for q, c1 in z_coeffs.items():
        s = ["I"] * n_qubits
        s[n_qubits - 1 - q] = "Z"
        pauli_terms.append(("".join(s), c1))
    for (q1, q2), c2 in zz_coeffs.items():
        s = ["I"] * n_qubits
        s[n_qubits - 1 - q1] = "Z"
        s[n_qubits - 1 - q2] = "Z"
        pauli_terms.append(("".join(s), c2))
    if not pauli_terms:
        pauli_terms.append(("I" * n_qubits, const))

    cost_op = SparsePauliOp.from_list(pauli_terms)
    ansatz = QAOAAnsatz(cost_operator=cost_op, reps=1, name="ECO_QAOA")
    ansatz_meas = QuantumCircuit(n_qubits)
    ansatz_meas.compose(ansatz, inplace=True)
    ansatz_meas.measure_all()

    pm = generate_preset_pass_manager(optimization_level=1, basis_gates=["cx", "rz", "sx", "x"], seed_transpiler=seed)
    compiled_qaoa = pm.run(ansatz_meas)
    sampler = StatevectorSampler(seed=seed)

    def cvar_eval(theta: np.ndarray) -> float:
        bound = compiled_qaoa.assign_parameters(theta)
        counts = sampler.run([bound], shots=256).result()[0].data.meas.get_counts()
        shot_vals: List[float] = []
        for bs, cnt in counts.items():
            e = float(energies[int(bs, 2)])
            shot_vals.extend([e] * cnt)
        shot_vals.sort()
        keep = max(1, int(0.25 * len(shot_vals)))
        return float(np.mean(shot_vals[:keep]))

    init_theta = np.array([0.35, 0.55], dtype=float)
    res = minimize(cvar_eval, init_theta, method="COBYLA", options={"maxiter": 18, "rhobeg": 0.4})
    opt_counts = sampler.run([compiled_qaoa.assign_parameters(res.x)], shots=512).result()[0].data.meas.get_counts()

    best_int = min(opt_counts.keys(), key=lambda bs: energies[int(bs, 2)])
    best_bits = [(int(best_int, 2) >> q) & 1 for q in range(n_qubits)]
    chosen_actions, _ = decode_actions(best_bits)

    # Check if any setup or hold violation still exists (e.g. if MAC_Accum/Crossbar or extreme T_clk needs additional stage fix)
    post_macro = macro.with_overrides(stage_actions=chosen_actions)
    post_ev = evaluate_signoff_macro(post_macro)

    # Iterative surgical follow-up on any remaining violating stages without breaking cross-paths
    final_actions = dict(chosen_actions)
    if post_ev["any_violation"]:
        setup_stage_order = ["ST_ALU_PRE", "ST_MAC_PP", "ST_MAC_CSA", "ST_ALU_SUM", "ST_XBAR_IN", "ST_ALU_CRY", "ST_XBAR_SW"]
        hold_stage_order = ["ST_HOLD_TAP", "ST_BYP_IN", "ST_TAG_CMP"]
        for _ in range(6):
            cur_ev = evaluate_signoff_macro(macro.with_overrides(stage_actions=final_actions))
            if not cur_ev["any_violation"]:
                break
            if cur_ev["setup_violations"] > 0:
                for sid in setup_stage_order:
                    if sid not in final_actions or final_actions[sid] == EcoAction.SVT:
                        trial = dict(final_actions)
                        trial[sid] = setup_eco_map.get(sid, EcoAction.LVT_SWAP)
                        trial_ev = evaluate_signoff_macro(macro.with_overrides(stage_actions=trial))
                        if trial_ev["setup_wns_ps"] >= cur_ev["setup_wns_ps"] and trial_ev["hold_wns_ps"] >= min(0.0, cur_ev["hold_wns_ps"]):
                            final_actions = trial
                            break
            cur_ev = evaluate_signoff_macro(macro.with_overrides(stage_actions=final_actions))
            if cur_ev["hold_violations"] > 0:
                for sid in hold_stage_order:
                    if sid not in final_actions or final_actions[sid] == EcoAction.SVT:
                        trial = dict(final_actions)
                        trial[sid] = hold_eco_map.get(sid, EcoAction.DELAY_BUFFER)
                        trial_ev = evaluate_signoff_macro(macro.with_overrides(stage_actions=trial))
                        if trial_ev["hold_wns_ps"] >= cur_ev["hold_wns_ps"] and trial_ev["setup_wns_ps"] >= min(0.0, cur_ev["setup_wns_ps"]):
                            final_actions = trial
                            break

    final_macro = macro.with_overrides(stage_actions=final_actions)
    final_signoff = evaluate_signoff_macro(final_macro)

    post_setup_fail_ids = {p["path_id"] for p in final_signoff["paths"] if p["setup_violating"]}
    post_hold_fail_ids = {p["path_id"] for p in final_signoff["paths"] if p["hold_violating"]}
    new_setup_cross = len(post_setup_fail_ids - baseline_setup_fail_ids)
    new_hold_cross = len(post_hold_fail_ids - baseline_hold_fail_ids)

    return {
        "final_macro": final_macro,
        "after_signoff": final_signoff,
        "chosen_actions": {k: v.value for k, v in final_actions.items()},
        "new_cross_violations": new_setup_cross + new_hold_cross,
        "qaoa_qubits": n_qubits,
        "qaoa_exact_best_energy": round(float(np.min(energies)), 3),
        "qaoa_sampled_best_energy": round(float(energies[int(best_int, 2)]), 3),
    }

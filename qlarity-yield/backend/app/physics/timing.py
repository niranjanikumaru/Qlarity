"""Coupled static/statistical timing and leakage physics layered on Qlarity's
existing MOSFET leakage (``physics/leakage.py``) and process-variation
(``physics/variations.py``) models.

Implements:
- Sakurai-Newton alpha-power gate delay coupled to (V_th_cell + delta_Vth, delta_Leff)
- Congestion-coupled wire delay with optional external ``overflow_map``
- Cell VT/buffering classes (HVT, SVT, LVT, BUFFER) trading off speed vs leakage
- Register-to-register macro DAG with setup-prone, hold-prone, and shared paths
- Deterministic O(V + E) critical-path STA and WNS / TNS / Hold / Leakage metrics
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any, Dict, List, Literal, Optional, Sequence, Tuple

from .leakage import NominalDevice, OperatingPoint, compute_leakage
from .variations import DiscreteVar, build_discrete_var


class CellClass(str, Enum):
    SVT = "SVT"
    LVT = "LVT"
    HVT = "HVT"
    BUFFER = "BUFFER"


# Class-level threshold voltage shifts (mV), width scaling, and extra delay buffer (ps).
# Negative Vth shift speeds up the gate (fixes setup) while exponentially raising I_off.
_CELL_CLASS_SPEC: Dict[CellClass, Dict[str, float]] = {
    CellClass.SVT: {
        "delta_vth_mV": 0.0,
        "width_scale": 1.0,
        "drive_speedup": 1.0,
        "buffer_delay_max_ps": 0.0,
        "buffer_delay_min_ps": 0.0,
    },
    CellClass.LVT: {
        "delta_vth_mV": -80.0,
        "width_scale": 1.45,
        "drive_speedup": 0.88,
        "buffer_delay_max_ps": 0.0,
        "buffer_delay_min_ps": 0.0,
    },
    CellClass.HVT: {
        "delta_vth_mV": 70.0,
        "width_scale": 0.85,
        "drive_speedup": 1.06,
        "buffer_delay_max_ps": 0.0,
        "buffer_delay_min_ps": 0.0,
    },
    CellClass.BUFFER: {
        "delta_vth_mV": 0.0,
        "width_scale": 1.25,
        "drive_speedup": 1.0,
        "buffer_delay_max_ps": 32.0,
        "buffer_delay_min_ps": 26.0,
    },
}


@dataclass(frozen=True)
class TimingStage:
    """One logic + interconnect stage inside the register-to-register macro."""

    stage_id: str
    label: str
    k_gate: float
    c_load_fF: float
    t_rc_0_ps: float
    default_overflow: float = 0.0
    beta_congestion: float = 0.35
    base_width_um: float = 1.0
    cell_class: CellClass = CellClass.SVT
    alpha_power: float = 1.35

    def with_cell_class(self, cell_class: CellClass) -> "TimingStage":
        return TimingStage(
            stage_id=self.stage_id,
            label=self.label,
            k_gate=self.k_gate,
            c_load_fF=self.c_load_fF,
            t_rc_0_ps=self.t_rc_0_ps,
            default_overflow=self.default_overflow,
            beta_congestion=self.beta_congestion,
            base_width_um=self.base_width_um,
            cell_class=cell_class,
            alpha_power=self.alpha_power,
        )


@dataclass(frozen=True)
class TimingPathSpec:
    """Named register-to-register timing path composed of ordered TimingStage IDs."""

    path_id: str
    label: str
    path_kind: Literal["setup_critical", "hold_critical", "balanced"]
    stage_ids: Tuple[str, ...]
    t_skew_ps: float = 0.0
    t_clk_q_max_ps: float = 72.0
    t_clk_q_min_ps: float = 52.0
    t_setup_ps: float = 42.0
    t_hold_ps: float = 32.0


@dataclass(frozen=True)
class TimingMacro:
    """Complete register-to-register macro timing, variation, and leakage specification."""

    preset_id: str
    name: str
    description: str
    t_clk_ps: float
    v_dd_V: float = 1.0
    temperature_K: float = 300.0
    sigma_vth_mV: float = 18.0
    sigma_leff_nm: float = 3.0
    i_leak_limit_nW: float = 180.0
    stages: Tuple[TimingStage, ...] = ()
    paths: Tuple[TimingPathSpec, ...] = ()
    overflow_map: Tuple[Tuple[str, float], ...] = ()
    device: NominalDevice = field(default_factory=NominalDevice)

    def stage_map(self) -> Dict[str, TimingStage]:
        return {s.stage_id: s for s in self.stages}

    def with_overrides(
        self,
        t_clk_ps: Optional[float] = None,
        overflow_map: Optional[Dict[str, float]] = None,
        stage_classes: Optional[Dict[str, CellClass]] = None,
    ) -> "TimingMacro":
        new_stages = tuple(
            s.with_cell_class(stage_classes[s.stage_id])
            if (stage_classes and s.stage_id in stage_classes)
            else s
            for s in self.stages
        )
        ov_tuple = (
            tuple(sorted((str(k), float(v)) for k, v in overflow_map.items()))
            if overflow_map is not None
            else self.overflow_map
        )
        return TimingMacro(
            preset_id=self.preset_id,
            name=self.name,
            description=self.description,
            t_clk_ps=float(t_clk_ps) if t_clk_ps is not None else self.t_clk_ps,
            v_dd_V=self.v_dd_V,
            temperature_K=self.temperature_K,
            sigma_vth_mV=self.sigma_vth_mV,
            sigma_leff_nm=self.sigma_leff_nm,
            i_leak_limit_nW=self.i_leak_limit_nW,
            stages=new_stages,
            paths=self.paths,
            overflow_map=ov_tuple,
            device=self.device,
        )


def gate_delay_ps(
    k_gate: float,
    c_load_fF: float,
    v_dd_V: float,
    v_th_cell_V: float,
    delta_vth_V: float = 0.0,
    delta_leff_nm: float = 0.0,
    alpha: float = 1.35,
    device: Optional[NominalDevice] = None,
) -> float:
    """Sakurai-Newton alpha-power MOSFET gate delay in picoseconds:

        t_gate = k_gate * (C_L * V_DD) / ((V_DD - V_th_eff) ** alpha) * (L_eff / L0)
    where V_th_eff = V_th_cell + alpha_L * delta_Leff + delta_Vth.
    """
    dev = device or NominalDevice()
    l_eff_nm = dev.L0_nm + float(delta_leff_nm)
    if l_eff_nm <= 0.0:
        raise ValueError(f"Effective gate length must be positive; got {l_eff_nm} nm.")
    v_th_eff = float(v_th_cell_V) + dev.alpha_L_V_per_nm * float(delta_leff_nm) + float(delta_vth_V)
    overdrive = float(v_dd_V) - v_th_eff
    if overdrive <= 0.05:
        raise ValueError(f"Gate overdrive V_DD - V_th_eff={overdrive:.4f}V is too small.")
    l_factor = l_eff_nm / dev.L0_nm
    return float(k_gate) * (float(c_load_fF) * float(v_dd_V)) / (overdrive ** float(alpha)) * l_factor


def wire_delay_ps(
    t_rc_0_ps: float,
    edge_overflow: float = 0.0,
    beta: float = 0.35,
) -> float:
    """Congestion-coupled interconnect RC delay: t_wire = t_RC_0 * (1 + beta * edge_overflow)."""
    ov = max(0.0, float(edge_overflow))
    return float(t_rc_0_ps) * (1.0 + float(beta) * ov)


def compute_setup_slack_ps(
    t_clk_ps: float,
    t_skew_ps: float,
    t_setup_ps: float,
    t_clk_q_max_ps: float,
    d_p_max_ps: float,
) -> float:
    """Slack_setup = T_clk + t_skew - t_setup - (t_clk_q + D_p_max)."""
    return float(t_clk_ps) + float(t_skew_ps) - float(t_setup_ps) - (float(t_clk_q_max_ps) + float(d_p_max_ps))


def compute_hold_slack_ps(
    t_clk_q_min_ps: float,
    d_p_min_ps: float,
    t_hold_ps: float,
    t_skew_ps: float,
) -> float:
    """Slack_hold = (t_clk_q + D_p_min) - t_hold - t_skew."""
    return (float(t_clk_q_min_ps) + float(d_p_min_ps)) - float(t_hold_ps) - float(t_skew_ps)


def stage_timing_and_leakage(
    stage: TimingStage,
    v_dd_V: float,
    temperature_K: float,
    delta_vth_mV: float = 0.0,
    delta_leff_nm: float = 0.0,
    overflow_override: Optional[float] = None,
    device: Optional[NominalDevice] = None,
) -> Dict[str, Any]:
    """Compute stage max/min delay (ps) and off-state leakage using ``physics/leakage.py``."""
    dev = device or NominalDevice()
    spec = _CELL_CLASS_SPEC[stage.cell_class]
    v_th_cell_V = dev.Vth0_V + spec["delta_vth_mV"] * 1.0e-3
    # LVT/HVT class shift adjusts effective Vth for both timing and sub-threshold leakage.
    total_dvth_mV = spec["delta_vth_mV"] + float(delta_vth_mV)
    op = OperatingPoint(
        Vds=v_dd_V,
        Vgs=0.0,
        Vbs=0.0,
        temperature_K=temperature_K,
        W_um=stage.base_width_um * spec["width_scale"],
    )
    i_off_A, g_log = compute_leakage(
        delta_L_nm=float(delta_leff_nm),
        delta_tox_nm=0.0,
        delta_vth_mV=total_dvth_mV,
        op=op,
        device=dev,
    )
    t_gate = (
        gate_delay_ps(
            k_gate=stage.k_gate,
            c_load_fF=stage.c_load_fF,
            v_dd_V=v_dd_V,
            v_th_cell_V=v_th_cell_V,
            delta_vth_V=float(delta_vth_mV) * 1.0e-3,
            delta_leff_nm=float(delta_leff_nm),
            alpha=stage.alpha_power,
            device=dev,
        )
        * spec["drive_speedup"]
    )
    ov = stage.default_overflow if overflow_override is None else float(overflow_override)
    t_wire = wire_delay_ps(stage.t_rc_0_ps, edge_overflow=ov, beta=stage.beta_congestion)
    d_max = t_gate + t_wire + spec["buffer_delay_max_ps"]
    d_min = 0.80 * t_gate + 0.88 * t_wire + spec["buffer_delay_min_ps"]
    leak_nW = float(v_dd_V) * i_off_A * 1.0e9
    return {
        "stage_id": stage.stage_id,
        "label": stage.label,
        "cell_class": stage.cell_class.value,
        "gate_delay_max_ps": round(d_max - t_wire - spec["buffer_delay_max_ps"], 4),
        "wire_delay_ps": round(t_wire, 4),
        "buffer_delay_ps": spec["buffer_delay_max_ps"],
        "stage_delay_max_ps": d_max,
        "stage_delay_min_ps": d_min,
        "leakage_A": i_off_A,
        "leakage_nW": leak_nW,
        "log_leakage": g_log,
    }


def evaluate_macro(
    macro: TimingMacro,
    delta_vth_mV: float = 0.0,
    delta_leff_nm: float = 0.0,
    overflow_map: Optional[Dict[str, float]] = None,
) -> Dict[str, Any]:
    """Run deterministic O(V + E) critical-path STA and coupled block leakage evaluation."""
    ov_lookup = dict(macro.overflow_map)
    if overflow_map:
        ov_lookup.update({str(k): float(v) for k, v in overflow_map.items()})

    stage_eval: Dict[str, Dict[str, Any]] = {}
    for st in macro.stages:
        stage_eval[st.stage_id] = stage_timing_and_leakage(
            st,
            v_dd_V=macro.v_dd_V,
            temperature_K=macro.temperature_K,
            delta_vth_mV=delta_vth_mV,
            delta_leff_nm=delta_leff_nm,
            overflow_override=ov_lookup.get(st.stage_id),
            device=macro.device,
        )

    # Launch clock-to-Q scales weakly with process corner relative to nominal
    nom_factor = gate_delay_ps(1.0, 1.0, macro.v_dd_V, macro.device.Vth0_V, 0.0, 0.0, 1.35, macro.device)
    cur_factor = gate_delay_ps(
        1.0, 1.0, macro.v_dd_V, macro.device.Vth0_V, delta_vth_mV * 1e-3, delta_leff_nm, 1.35, macro.device
    )
    reg_pvt_ratio = cur_factor / nom_factor

    path_reports: List[Dict[str, Any]] = []
    for p in macro.paths:
        d_max = sum(stage_eval[sid]["stage_delay_max_ps"] for sid in p.stage_ids)
        d_min = sum(stage_eval[sid]["stage_delay_min_ps"] for sid in p.stage_ids)
        tcq_max = p.t_clk_q_max_ps * reg_pvt_ratio
        tcq_min = p.t_clk_q_min_ps * reg_pvt_ratio
        su_slack = compute_setup_slack_ps(macro.t_clk_ps, p.t_skew_ps, p.t_setup_ps, tcq_max, d_max)
        ho_slack = compute_hold_slack_ps(tcq_min, d_min, p.t_hold_ps, p.t_skew_ps)
        min_slack = min(su_slack, ho_slack)
        dom_check = "setup" if su_slack <= ho_slack else "hold"
        if p.path_kind == "hold_critical" and ho_slack < su_slack:
            dom_check = "hold"
        elif p.path_kind == "setup_critical" and su_slack < ho_slack:
            dom_check = "setup"
        path_reports.append(
            {
                "path_id": p.path_id,
                "label": p.label,
                "path_kind": p.path_kind,
                "dominant_check": dom_check,
                "stage_ids": list(p.stage_ids),
                "stage_classes": {sid: stage_eval[sid]["cell_class"] for sid in p.stage_ids},
                "t_skew_ps": p.t_skew_ps,
                "d_p_max_ps": round(d_max, 3),
                "d_p_min_ps": round(d_min, 3),
                "setup_slack_ps": round(su_slack, 3),
                "hold_slack_ps": round(ho_slack, 3),
                "worst_slack_ps": round(min_slack, 3),
                "setup_violation": su_slack < 0.0,
                "hold_violation": ho_slack < 0.0,
                "status": "VIOLATION" if (su_slack < 0.0 or ho_slack < 0.0) else "PASS",
            }
        )

    # Rank deterministically by worst timing slack (O(V + E) classical DAG ranking)
    path_reports.sort(key=lambda item: (item["worst_slack_ps"], item["path_id"]))

    min_setup_slack = min(r["setup_slack_ps"] for r in path_reports)
    min_hold_slack = min(r["hold_slack_ps"] for r in path_reports)
    setup_wns = min(0.0, min_setup_slack)
    hold_wns = min(0.0, min_hold_slack)
    setup_tns = sum(r["setup_slack_ps"] for r in path_reports if r["setup_slack_ps"] < 0.0)
    hold_tns = sum(r["hold_slack_ps"] for r in path_reports if r["hold_slack_ps"] < 0.0)
    total_leak_A = sum(s["leakage_A"] for s in stage_eval.values())
    total_leak_nW = sum(s["leakage_nW"] for s in stage_eval.values())

    return {
        "preset_id": macro.preset_id,
        "t_clk_ps": macro.t_clk_ps,
        "delta_vth_mV": float(delta_vth_mV),
        "delta_leff_nm": float(delta_leff_nm),
        "min_setup_slack_ps": round(min_setup_slack, 3),
        "min_hold_slack_ps": round(min_hold_slack, 3),
        "setup_wns_ps": round(setup_wns, 3),
        "setup_tns_ps": round(setup_tns, 3),
        "hold_wns_ps": round(hold_wns, 3),
        "hold_tns_ps": round(hold_tns, 3),
        "setup_violation_count": sum(1 for r in path_reports if r["setup_violation"]),
        "hold_violation_count": sum(1 for r in path_reports if r["hold_violation"]),
        "any_violation": bool(min_setup_slack < 0.0 or min_hold_slack < 0.0),
        "total_leakage_A": total_leak_A,
        "total_leakage_nW": round(total_leak_nW, 4),
        "leakage_violation": total_leak_nW > macro.i_leak_limit_nW,
        "stages": stage_eval,
        "paths": path_reports,
    }


def evaluate_signoff(
    macro: TimingMacro,
    overflow_map: Optional[Dict[str, float]] = None,
) -> Dict[str, Any]:
    """Evaluate slow-corner (SS) setup, fast-corner (FF) hold, and nominal leakage.

    In semiconductor signoff STA, setup is checked at slow variation corners
    (+sigma_vth, +0.5*sigma_leff) and hold at fast variation corners
    (-sigma_vth, -0.5*sigma_leff), while baseline leakage is measured at nominal (0, 0).
    """
    rep_nom = evaluate_macro(macro, delta_vth_mV=0.0, delta_leff_nm=0.0, overflow_map=overflow_map)
    rep_ss = evaluate_macro(
        macro,
        delta_vth_mV=macro.sigma_vth_mV,
        delta_leff_nm=0.5 * macro.sigma_leff_nm,
        overflow_map=overflow_map,
    )
    rep_ff = evaluate_macro(
        macro,
        delta_vth_mV=-macro.sigma_vth_mV,
        delta_leff_nm=-0.5 * macro.sigma_leff_nm,
        overflow_map=overflow_map,
    )

    ss_by_id = {p["path_id"]: p for p in rep_ss["paths"]}
    ff_by_id = {p["path_id"]: p for p in rep_ff["paths"]}

    combined_paths: List[Dict[str, Any]] = []
    for p_nom in rep_nom["paths"]:
        pid = p_nom["path_id"]
        p_ss = ss_by_id[pid]
        p_ff = ff_by_id[pid]
        su_slack = p_ss["setup_slack_ps"]
        ho_slack = p_ff["hold_slack_ps"]
        min_slack = min(su_slack, ho_slack)
        dom_check = "setup" if su_slack <= ho_slack else "hold"
        combined_paths.append(
            {
                "path_id": pid,
                "label": p_nom["label"],
                "path_kind": p_nom["path_kind"],
                "dominant_check": dom_check,
                "stage_ids": list(p_nom["stage_ids"]),
                "stage_classes": dict(p_nom["stage_classes"]),
                "t_skew_ps": p_nom["t_skew_ps"],
                "setup_slack_ps": round(su_slack, 3),
                "hold_slack_ps": round(ho_slack, 3),
                "nominal_setup_slack_ps": p_nom["setup_slack_ps"],
                "nominal_hold_slack_ps": p_nom["hold_slack_ps"],
                "worst_slack_ps": round(min_slack, 3),
                "setup_violation": su_slack < 0.0,
                "hold_violation": ho_slack < 0.0,
                "status": "VIOLATION" if (su_slack < 0.0 or ho_slack < 0.0) else "PASS",
            }
        )

    combined_paths.sort(key=lambda item: (item["worst_slack_ps"], item["path_id"]))
    min_su = min(p["setup_slack_ps"] for p in combined_paths)
    min_ho = min(p["hold_slack_ps"] for p in combined_paths)
    return {
        "preset_id": macro.preset_id,
        "t_clk_ps": macro.t_clk_ps,
        "min_setup_slack_ps": round(min_su, 3),
        "min_hold_slack_ps": round(min_ho, 3),
        "setup_wns_ps": round(min(0.0, min_su), 3),
        "setup_tns_ps": round(sum(p["setup_slack_ps"] for p in combined_paths if p["setup_slack_ps"] < 0.0), 3),
        "hold_wns_ps": round(min(0.0, min_ho), 3),
        "hold_tns_ps": round(sum(p["hold_slack_ps"] for p in combined_paths if p["hold_slack_ps"] < 0.0), 3),
        "setup_violation_count": sum(1 for p in combined_paths if p["setup_violation"]),
        "hold_violation_count": sum(1 for p in combined_paths if p["hold_violation"]),
        "any_violation": bool(min_su < 0.0 or min_ho < 0.0),
        "total_leakage_A": rep_nom["total_leakage_A"],
        "total_leakage_nW": rep_nom["total_leakage_nW"],
        "nominal_setup_wns_ps": rep_nom["setup_wns_ps"],
        "nominal_hold_wns_ps": rep_nom["hold_wns_ps"],
        "stages": rep_nom["stages"],
        "paths": combined_paths,
    }


def select_bottleneck_stages(
    macro: TimingMacro,
    max_stages: int = 4,
    overflow_map: Optional[Dict[str, float]] = None,
) -> List[str]:
    """Select the top bottleneck stages (capped at max_stages, 2 qubits/stage <= 10q).

    Scores stages by severity of signoff setup and hold violations so the QUBO
    targets the highest-leverage repair candidates without hurting shared paths.
    """
    signoff = evaluate_signoff(macro, overflow_map=overflow_map)
    setup_scores: Dict[str, float] = {s.stage_id: 0.0 for s in macro.stages}
    hold_scores: Dict[str, float] = {s.stage_id: 0.0 for s in macro.stages}

    for p in signoff["paths"]:
        if p["setup_slack_ps"] < 12.0:
            # Exponential emphasis on actual negative slacks
            sev = max(0.5, 14.0 - p["setup_slack_ps"]) + (20.0 if p["setup_violation"] else 0.0)
            for sid in p["stage_ids"]:
                setup_scores[sid] += sev / len(p["stage_ids"])
        if p["hold_slack_ps"] < 10.0:
            sev = max(0.5, 12.0 - p["hold_slack_ps"]) + (20.0 if p["hold_violation"] else 0.0)
            for sid in p["stage_ids"]:
                hold_scores[sid] += sev / len(p["stage_ids"])

    candidates: List[Tuple[float, str, str]] = []
    for s in macro.stages:
        sid = s.stage_id
        if setup_scores[sid] > 0:
            candidates.append((setup_scores[sid] - 0.35 * hold_scores[sid], "setup", sid))
        if hold_scores[sid] > 0:
            candidates.append((hold_scores[sid] - 0.35 * setup_scores[sid], "hold", sid))
    candidates.sort(reverse=True)

    chosen: List[str] = []
    # Guarantee top setup candidate if setup violation exists and top hold if hold exists
    if any(p["setup_violation"] for p in signoff["paths"]):
        top_su = max(macro.stages, key=lambda s: setup_scores[s.stage_id] - 0.35 * hold_scores[s.stage_id]).stage_id
        if top_su not in chosen:
            chosen.append(top_su)
    if any(p["hold_violation"] for p in signoff["paths"]) and len(chosen) < max_stages:
        top_ho = max(macro.stages, key=lambda s: hold_scores[s.stage_id] - 0.35 * setup_scores[s.stage_id]).stage_id
        if top_ho not in chosen:
            chosen.append(top_ho)

    for _, _, sid in candidates:
        if sid not in chosen:
            chosen.append(sid)
        if len(chosen) >= max_stages:
            break

    if len(chosen) < max_stages:
        for s in macro.stages:
            if s.stage_id not in chosen:
                chosen.append(s.stage_id)
            if len(chosen) >= max_stages:
                break
    return chosen


def build_variation_marginals(
    sigma_vth_mV: float = 18.0,
    sigma_leff_nm: float = 3.0,
) -> Tuple[DiscreteVar, DiscreteVar]:
    """Discretise (delta_Vth, delta_Leff) into 8 x 4 = 32 states (3 + 2 = 5 qubits)."""
    var_vth = build_discrete_var(
        name="delta_vth",
        unit="mV",
        sigma=sigma_vth_mV,
        n_bins=8,
        truncation_sigma=3.0,
        distribution_source="Truncated Gaussian (8 bins, 3 qubits) via variations.py",
    )
    var_leff = build_discrete_var(
        name="delta_L",
        unit="nm",
        sigma=sigma_leff_nm,
        n_bins=4,
        truncation_sigma=3.0,
        distribution_source="Truncated Gaussian (4 bins, 2 qubits) via variations.py",
    )
    return var_vth, var_leff


# ---------------------------------------------------------------------------
# Realistic 10-path, 12-stage macro benchmark & presets
# ---------------------------------------------------------------------------

def _base_stages() -> Tuple[TimingStage, ...]:
    """12 stages with realistic Sakurai-Newton k_gate, C_L, RC, and routing overflow."""
    return (
        TimingStage("S0", "ALU Carry Precharge", k_gate=3.9, c_load_fF=10.5, t_rc_0_ps=24.0, default_overflow=0.65, base_width_um=1.2),
        TimingStage("S1", "ALU Prefix Tree", k_gate=4.2, c_load_fF=11.0, t_rc_0_ps=28.0, default_overflow=0.80, base_width_um=1.3),
        TimingStage("S2", "ALU Sum XOR", k_gate=3.8, c_load_fF=9.5, t_rc_0_ps=22.0, default_overflow=0.45, base_width_um=1.1),
        TimingStage("S3", "Shared Bus Crossbar", k_gate=3.2, c_load_fF=8.5, t_rc_0_ps=18.0, default_overflow=0.50, base_width_um=1.0),
        TimingStage("S4", "MAC Booth Mux", k_gate=4.0, c_load_fF=10.0, t_rc_0_ps=25.0, default_overflow=0.55, base_width_um=1.2),
        TimingStage("S5", "MAC CSA Adder", k_gate=4.1, c_load_fF=10.5, t_rc_0_ps=26.0, default_overflow=0.40, base_width_um=1.2),
        TimingStage("S6", "Bus Output Mux", k_gate=3.6, c_load_fF=9.2, t_rc_0_ps=21.0, default_overflow=0.60, base_width_um=1.0),
        TimingStage("S7", "Writeback Latch Drive", k_gate=3.3, c_load_fF=8.5, t_rc_0_ps=17.0, default_overflow=0.25, base_width_um=1.0),
        TimingStage("S8", "Fast Bypass Switch", k_gate=1.80, c_load_fF=5.4, t_rc_0_ps=8.0, default_overflow=0.05, base_width_um=0.8),
        TimingStage("S9", "Short Shift Tap", k_gate=1.95, c_load_fF=5.6, t_rc_0_ps=9.0, default_overflow=0.05, base_width_um=0.8),
        TimingStage("S10", "Shared Hold Branch", k_gate=1.75, c_load_fF=5.4, t_rc_0_ps=7.5, default_overflow=0.10, base_width_um=0.85),
        TimingStage("S11", "Control Decode Logic", k_gate=2.8, c_load_fF=7.5, t_rc_0_ps=14.0, default_overflow=0.20, base_width_um=0.95),
    )


def _base_paths(bypass_skew_ps: float = 54.0, shared_skew_ps: float = 42.0) -> Tuple[TimingPathSpec, ...]:
    """10 register-to-register paths spanning setup-critical, hold-critical, and balanced paths."""
    return (
        TimingPathSpec("P_SETUP_ALU_CARRY", "ALU Carry Long Path", "setup_critical", ("S0", "S1", "S2", "S3"), t_skew_ps=-10.0),
        TimingPathSpec("P_SETUP_MAC_PIPE", "MAC Accumulate Pipe", "setup_critical", ("S0", "S4", "S5"), t_skew_ps=-8.0),
        TimingPathSpec("P_SETUP_BUS_MUX", "Shared Crossbar Bus", "setup_critical", ("S3", "S6", "S7"), t_skew_ps=-6.0),
        TimingPathSpec("P_HOLD_BYPASS_0", "Fast Bypass Short Path", "hold_critical", ("S8",), t_skew_ps=bypass_skew_ps),
        TimingPathSpec("P_HOLD_SHIFT_1", "Shift-Reg Capture Skew", "hold_critical", ("S9",), t_skew_ps=bypass_skew_ps - 8.0),
        TimingPathSpec("P_HOLD_SHARED_TAP", "Shared Crossbar Hold Tap", "hold_critical", ("S3", "S8"), t_skew_ps=shared_skew_ps + 56.0),
        TimingPathSpec("P_MID_CTRL_0", "Control Pipeline 0", "balanced", ("S2", "S11"), t_skew_ps=0.0),
        TimingPathSpec("P_MID_DECODE_1", "Operand Decode 1", "balanced", ("S11", "S7"), t_skew_ps=0.0),
        TimingPathSpec("P_MID_FIFO_2", "FIFO Tail Forward", "balanced", ("S6", "S11"), t_skew_ps=0.0),
        TimingPathSpec("P_MID_WB_3", "ALU-to-WB Bypass", "balanced", ("S4", "S7"), t_skew_ps=0.0),
    )


def get_timing_preset(preset_id: str = "coupled_setup_hold_leakage") -> TimingMacro:
    presets: Dict[str, TimingMacro] = {
        "coupled_setup_hold_leakage": TimingMacro(
            preset_id="coupled_setup_hold_leakage",
            name="Coupled Setup + Hold + Leakage",
            description=(
                "Simultaneous setup-violating ALU/MAC/crossbar chains, hold-violating fast "
                "bypass paths, and shared crossbar contention under PVT & routing congestion."
            ),
            t_clk_ps=524.0,
            sigma_vth_mV=18.0,
            sigma_leff_nm=3.0,
            i_leak_limit_nW=4.2,
            stages=_base_stages(),
            paths=_base_paths(bypass_skew_ps=34.8, shared_skew_ps=38.0),
        ),
        "tight_clock_setup": TimingMacro(
            preset_id="tight_clock_setup",
            name="Tight Clock Setup Stress",
            description="Aggressive clock period targeting multi-stage setup violations on ALU and MAC paths.",
            t_clk_ps=514.0,
            sigma_vth_mV=18.0,
            sigma_leff_nm=3.0,
            i_leak_limit_nW=4.8,
            stages=_base_stages(),
            paths=_base_paths(bypass_skew_ps=20.0, shared_skew_ps=22.0),
        ),
        "skewed_clock_hold": TimingMacro(
            preset_id="skewed_clock_hold",
            name="Skewed Clock Hold Stress",
            description="Large positive capture clock skew inducing hold races across short paths and shared branches.",
            t_clk_ps=545.0,
            sigma_vth_mV=20.0,
            sigma_leff_nm=3.2,
            i_leak_limit_nW=3.8,
            stages=_base_stages(),
            paths=_base_paths(bypass_skew_ps=37.0, shared_skew_ps=39.0),
        ),
    }
    if preset_id not in presets:
        raise KeyError(f"Unknown timing preset {preset_id!r}. Available: {sorted(presets)}")
    return presets[preset_id]


def list_timing_presets() -> List[Dict[str, Any]]:
    out = []
    for pid in ("coupled_setup_hold_leakage", "tight_clock_setup", "skewed_clock_hold"):
        m = get_timing_preset(pid)
        rep = evaluate_macro(m)
        out.append(
            {
                "id": m.preset_id,
                "name": m.name,
                "description": m.description,
                "t_clk_ps": m.t_clk_ps,
                "i_leak_limit_nW": m.i_leak_limit_nW,
                "baseline_setup_wns_ps": rep["setup_wns_ps"],
                "baseline_hold_wns_ps": rep["hold_wns_ps"],
                "baseline_leakage_nW": rep["total_leakage_nW"],
            }
        )
    return out

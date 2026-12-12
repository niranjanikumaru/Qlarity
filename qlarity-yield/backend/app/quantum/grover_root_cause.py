"""8-qubit Grover root-cause engine for Setup & Hold timing failure attribution.

Qubit layout (8 qubits total -> 256 discretized physical fault corners):
    q[0:2] : delta_Vth   in [-3*sigma, -1*sigma, +1*sigma, +3*sigma]
    q[2:4] : delta_Leff  in [-3*sigma, -1*sigma, +1*sigma, +3*sigma]
    q[4:6] : wire_rc     in [0%, +15%, +35%, +60%]
    q[6:8] : clock_skew  in [-15 ps, 0 ps, +15 ps, +30 ps]

Uses modern Qiskit 2.x APIs only (``QuantumCircuit``, ``DiagonalGate``,
``MCXGate``, ``StatevectorSampler``, ``generate_preset_pass_manager``).
"""

from __future__ import annotations

from typing import Any, Dict, List, Sequence, Tuple

from qiskit import QuantumCircuit
from qiskit.circuit.library import DiagonalGate, MCXGate
from qiskit.primitives import StatevectorSampler
from qiskit.transpiler.preset_passmanagers import generate_preset_pass_manager

from ..physics.critical_paths import (
    CriticalPathMacro,
    evaluate_critical_macro,
    evaluate_signoff_macro,
    solve_setup_hold_eco,
)

SIGMA_LEVELS = (-3.0, -1.0, 1.0, 3.0)
SIGMA_LABELS = ("-3σ", "-1σ", "+1σ", "+3σ")
WIRE_RC_LEVELS = (0.0, 0.15, 0.35, 0.60)
WIRE_RC_LABELS = ("0% Wire RC", "+15% Wire RC", "+35% Wire RC", "+60% Wire RC")
SKEW_LEVELS_PS = (-15.0, 0.0, 15.0, 30.0)
SKEW_LABELS = ("-15ps Skew", "0ps Skew", "+15ps Skew", "+30ps Skew")

FACTOR_NAMES = (
    "Gate Length (ΔL_eff)",
    "Threshold Voltage (ΔV_th)",
    "Routing Congestion (Wire RC)",
    "Clock Skew (t_skew)",
)


def _build_grover_circuit(marked_mask: Sequence[bool], grover_k: int) -> QuantumCircuit:
    """Construct an 8-qubit Grover circuit with DiagonalGate phase oracle + diffuser."""
    n_qubits = 8
    diag = [(-1.0 if m else 1.0) for m in marked_mask]
    oracle_gate = DiagonalGate(diag)

    diffuser = QuantumCircuit(n_qubits, name="Diffuser_8q")
    diffuser.h(range(n_qubits))
    diffuser.x(range(n_qubits))
    diffuser.h(n_qubits - 1)
    diffuser.append(MCXGate(n_qubits - 1), list(range(n_qubits)))
    diffuser.h(n_qubits - 1)
    diffuser.x(range(n_qubits))
    diffuser.h(range(n_qubits))

    qc = QuantumCircuit(n_qubits, name=f"Grover_k{grover_k}")
    qc.h(range(n_qubits))
    for _ in range(int(grover_k)):
        qc.append(oracle_gate, range(n_qubits))
        qc.compose(diffuser, inplace=True)
    qc.measure_all()
    return qc


def _run_sampler_counts(qc: QuantumCircuit, shots: int, seed: int) -> Dict[str, int]:
    sampler = StatevectorSampler(seed=seed)
    job = sampler.run([qc], shots=shots)
    return dict(job.result()[0].data.meas.get_counts())


def _transpile_metrics(qc: QuantumCircuit, grover_k: int, seed: int) -> Dict[str, int]:
    pm = generate_preset_pass_manager(
        optimization_level=1,
        basis_gates=["cx", "rz", "sx", "x"],
        seed_transpiler=seed,
    )
    compiled = pm.run(qc)
    two_q = sum(1 for inst in compiled.data if inst.operation.num_qubits >= 2)
    return {
        "num_qubits": int(compiled.num_qubits),
        "grover_iterations": int(grover_k),
        "two_qubit_gate_count": int(two_q),
        "transpiled_depth": int(compiled.depth()),
    }


def _attribute_root_causes(
    counts: Dict[str, int],
    marked_indices: set[int],
    corners: List[Dict[str, Any]],
    mode: str,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Compute Grover-probability-weighted 4-factor root-cause attribution + top corners."""
    loss_key = "setup_losses" if mode == "setup" else "hold_losses"
    slack_key = "min_setup_slack_ps" if mode == "setup" else "min_hold_slack_ps"

    marked_hits: List[Tuple[int, int]] = []
    for bs, cnt in counts.items():
        idx = int(bs, 2)
        if idx in marked_indices and cnt > 0:
            marked_hits.append((idx, int(cnt)))

    # Fallback if zero hits landed in sample: uniform over marked set
    if not marked_hits:
        marked_hits = [(idx, 1) for idx in sorted(marked_indices)]

    total_hits = sum(cnt for _, cnt in marked_hits)
    weighted_shares = [0.0, 0.0, 0.0, 0.0]
    weighted_impacts = [0.0, 0.0, 0.0, 0.0]

    for idx, cnt in marked_hits:
        w_prob = cnt / float(total_hits)
        losses = corners[idx][loss_key]  # (leff, vth, wrc, skew)
        loss_sum = sum(losses)
        if loss_sum <= 1e-9:
            shares = (0.25, 0.25, 0.25, 0.25)
        else:
            shares = tuple(val / loss_sum for val in losses)
        for f_i in range(4):
            weighted_shares[f_i] += w_prob * shares[f_i]
            weighted_impacts[f_i] += w_prob * losses[f_i]

    raw_pcts = [round(s * 100.0, 1) for s in weighted_shares]
    if raw_pcts:
        diff = round(100.0 - sum(raw_pcts), 1)
        if abs(diff) > 0.0:
            max_idx = max(range(4), key=lambda i: raw_pcts[i])
            raw_pcts[max_idx] = round(raw_pcts[max_idx] + diff, 1)

    distribution = [
        {
            "factor": FACTOR_NAMES[i],
            "pct": float(raw_pcts[i]),
            "avg_ps_impact": round(float(weighted_impacts[i]), 2),
        }
        for i in range(4)
    ]
    distribution.sort(key=lambda d: d["pct"], reverse=True)

    # Top 3 Grover-sampled corners
    marked_hits.sort(key=lambda item: (-item[1], corners[item[0]][slack_key]))
    total_shots = max(1, sum(counts.values()))
    top_corners: List[Dict[str, Any]] = []
    for idx, cnt in marked_hits[:3]:
        c = corners[idx]
        top_corners.append(
            {
                "bitstring": format(idx, "08b"),
                "summary": c["summary"],
                "slack_ps": round(float(c[slack_key]), 2),
                "grover_samples": cnt,
                "grover_share_pct": round((cnt / total_shots) * 100.0, 2),
                "worst_path": c["worst_setup_path"] if mode == "setup" else c["worst_hold_path"],
            }
        )

    return distribution, top_corners


def run_grover_root_cause_audit(
    macro: CriticalPathMacro,
    grover_k: int = 2,
    shots: int = 2048,
    seed: int = 42,
) -> Dict[str, Any]:
    """Run 8-qubit Grover root-cause diagnostics separately for Setup and Hold failures."""
    if grover_k not in (1, 2):
        raise ValueError("grover_k must be 1 or 2.")

    vth_vals = [s * macro.sigma_vth_mV for s in SIGMA_LEVELS]
    leff_vals = [s * macro.sigma_leff_nm for s in SIGMA_LEVELS]

    # Precompute 16 marginal reference evaluations relative to grid center (0, 0, +15%, 0)
    ref_ev = evaluate_critical_macro(macro, 0.0, 0.0, 0.15, 0.0)
    ref_setup = ref_ev["min_setup_slack_ps"]
    ref_hold = ref_ev["min_hold_slack_ps"]

    vth_setup_loss = [max(0.0, ref_setup - evaluate_critical_macro(macro, dv, 0.0, 0.15, 0.0)["min_setup_slack_ps"]) for dv in vth_vals]
    leff_setup_loss = [max(0.0, ref_setup - evaluate_critical_macro(macro, 0.0, dl, 0.15, 0.0)["min_setup_slack_ps"]) for dl in leff_vals]
    wrc_setup_loss = [max(0.0, ref_setup - evaluate_critical_macro(macro, 0.0, 0.0, wrc, 0.0)["min_setup_slack_ps"]) for wrc in WIRE_RC_LEVELS]
    skew_setup_loss = [max(0.0, ref_setup - evaluate_critical_macro(macro, 0.0, 0.0, 0.15, sk)["min_setup_slack_ps"]) for sk in SKEW_LEVELS_PS]

    vth_hold_loss = [max(0.0, ref_hold - evaluate_critical_macro(macro, dv, 0.0, 0.15, 0.0)["min_hold_slack_ps"]) for dv in vth_vals]
    leff_hold_loss = [max(0.0, ref_hold - evaluate_critical_macro(macro, 0.0, dl, 0.15, 0.0)["min_hold_slack_ps"]) for dl in leff_vals]
    wrc_hold_loss = [max(0.0, ref_hold - evaluate_critical_macro(macro, 0.0, 0.0, wrc, 0.0)["min_hold_slack_ps"]) for wrc in WIRE_RC_LEVELS]
    skew_hold_loss = [max(0.0, ref_hold - evaluate_critical_macro(macro, 0.0, 0.0, 0.15, sk)["min_hold_slack_ps"]) for sk in SKEW_LEVELS_PS]

    corners: List[Dict[str, Any]] = [None] * 256  # type: ignore[list-item]
    setup_mask = [False] * 256
    hold_mask = [False] * 256

    for i_sk, sk in enumerate(SKEW_LEVELS_PS):
        for i_wrc, wrc in enumerate(WIRE_RC_LEVELS):
            for i_dl, dl in enumerate(leff_vals):
                for i_dv, dv in enumerate(vth_vals):
                    idx = i_dv | (i_dl << 2) | (i_wrc << 4) | (i_sk << 6)
                    ev = evaluate_critical_macro(macro, dv, dl, wrc, sk)
                    s_fail = ev["min_setup_slack_ps"] < 0.0
                    h_fail = ev["min_hold_slack_ps"] < 0.0
                    setup_mask[idx] = s_fail
                    hold_mask[idx] = h_fail

                    worst_setup_path = min(ev["paths"], key=lambda p: p["slack_setup_ps"])["path_id"]
                    worst_hold_path = min(ev["paths"], key=lambda p: p["slack_hold_ps"])["path_id"]

                    corners[idx] = {
                        "state_int": idx,
                        "min_setup_slack_ps": ev["min_setup_slack_ps"],
                        "min_hold_slack_ps": ev["min_hold_slack_ps"],
                        "setup_losses": (
                            leff_setup_loss[i_dl],
                            vth_setup_loss[i_dv],
                            wrc_setup_loss[i_wrc],
                            skew_setup_loss[i_sk],
                        ),
                        "hold_losses": (
                            leff_hold_loss[i_dl],
                            vth_hold_loss[i_dv],
                            wrc_hold_loss[i_wrc],
                            skew_hold_loss[i_sk],
                        ),
                        "worst_setup_path": worst_setup_path,
                        "worst_hold_path": worst_hold_path,
                        "summary": f"{SIGMA_LABELS[i_dl]} ΔL_eff | {SIGMA_LABELS[i_dv]} ΔV_th | {WIRE_RC_LABELS[i_wrc]} | {SKEW_LABELS[i_sk]}",
                    }

    # If user moves T_clk very far so strict violations drop to 0, still target tightest 12 corners cleanly
    setup_marked = {i for i, f in enumerate(setup_mask) if f}
    if not setup_marked:
        ranked_s = sorted(range(256), key=lambda i: corners[i]["min_setup_slack_ps"])[:12]
        setup_marked = set(ranked_s)
        setup_mask = [i in setup_marked for i in range(256)]

    hold_marked = {i for i, f in enumerate(hold_mask) if f}
    if not hold_marked:
        ranked_h = sorted(range(256), key=lambda i: corners[i]["min_hold_slack_ps"])[:12]
        hold_marked = set(ranked_h)
        hold_mask = [i in hold_marked for i in range(256)]

    # k=0 baseline counts (uniform 8-qubit superposition)
    qc_k0 = _build_grover_circuit(setup_mask, grover_k=0)
    counts_k0 = _run_sampler_counts(qc_k0, shots=shots, seed=seed)

    qc_setup = _build_grover_circuit(setup_mask, grover_k=grover_k)
    counts_setup = _run_sampler_counts(qc_setup, shots=shots, seed=seed + 1)

    qc_hold = _build_grover_circuit(hold_mask, grover_k=grover_k)
    counts_hold = _run_sampler_counts(qc_hold, shots=shots, seed=seed + 2)

    setup_p0 = sum(c for bs, c in counts_k0.items() if int(bs, 2) in setup_marked) / shots
    setup_p_amp = sum(c for bs, c in counts_setup.items() if int(bs, 2) in setup_marked) / shots
    hold_p0 = sum(c for bs, c in counts_k0.items() if int(bs, 2) in hold_marked) / shots
    hold_p_amp = sum(c for bs, c in counts_hold.items() if int(bs, 2) in hold_marked) / shots

    setup_root_cause, top_setup_corners = _attribute_root_causes(counts_setup, setup_marked, corners, "setup")
    hold_root_cause, top_hold_corners = _attribute_root_causes(counts_hold, hold_marked, corners, "hold")

    metrics = _transpile_metrics(qc_setup, grover_k=grover_k, seed=seed)

    return {
        "setup_root_cause": setup_root_cause,
        "hold_root_cause": hold_root_cause,
        "grover_boost": {
            "setup_p0": round(setup_p0, 4),
            "setup_p_amplified": round(setup_p_amp, 4),
            "setup_boost_x": round(setup_p_amp / max(setup_p0, 1e-4), 2),
            "hold_p0": round(hold_p0, 4),
            "hold_p_amplified": round(hold_p_amp, 4),
            "hold_boost_x": round(hold_p_amp / max(hold_p0, 1e-4), 2),
            "setup_marked_states": len(setup_marked),
            "hold_marked_states": len(hold_marked),
        },
        "top_amplified_corners": {
            "setup": top_setup_corners,
            "hold": top_hold_corners,
        },
        "circuit_metrics": metrics,
    }


def analyze_critical_paths(
    macro: CriticalPathMacro,
    grover_k: int = 2,
    seed: int = 42,
) -> Dict[str, Any]:
    """End-to-end Challenge 4 pipeline: before-STA -> Grover audit -> ECO repair -> after-STA."""
    before = evaluate_signoff_macro(macro)
    grover = run_grover_root_cause_audit(macro, grover_k=grover_k, shots=2048, seed=seed)

    top_setup_driver = grover["setup_root_cause"][0]["factor"]
    top_hold_driver = grover["hold_root_cause"][0]["factor"]

    eco = solve_setup_hold_eco(
        macro,
        setup_top_factor=top_setup_driver,
        hold_top_factor=top_hold_driver,
        seed=seed,
    )
    after = eco["after_signoff"]

    before_by_id = {p["path_id"]: p for p in before["paths"]}
    after_by_id = {p["path_id"]: p for p in after["paths"]}

    combined_paths: List[Dict[str, Any]] = []
    for bp in before["paths"]:
        pid = bp["path_id"]
        ap = after_by_id[pid]
        if bp["setup_violating"] and bp["hold_violating"]:
            dominant_cause = f"{top_setup_driver} + {top_hold_driver}"
        elif bp["setup_violating"]:
            dominant_cause = top_setup_driver
        elif bp["hold_violating"]:
            dominant_cause = top_hold_driver
        elif bp["violation_type"] == "DUAL_CONSTRAINED":
            dominant_cause = "Shared Setup/Hold Branch"
        else:
            dominant_cause = "Within Margin"

        check_kind = (
            "Setup + Hold"
            if bp["nominal_role"] == "dual_coupled"
            else ("Hold" if bp["hold_violating"] or bp["nominal_role"] == "hold_critical" else "Setup")
        )
        before_relevant_slack = (
            bp["slack_hold_ps"]
            if (bp["hold_violating"] and not bp["setup_violating"])
            else (
                bp["slack_setup_ps"]
                if (bp["setup_violating"] and not bp["hold_violating"])
                else bp["worst_slack_ps"]
            )
        )
        after_relevant_slack = (
            ap["slack_hold_ps"]
            if (bp["hold_violating"] and not bp["setup_violating"])
            else (
                ap["slack_setup_ps"]
                if (bp["setup_violating"] and not bp["hold_violating"])
                else ap["worst_slack_ps"]
            )
        )

        after_vtype = (
            "PASS"
            if (not ap["setup_violating"]) and (not ap["hold_violating"])
            else ap["violation_type"]
        )

        combined_paths.append(
            {
                "path_id": pid,
                "label": bp["label"],
                "check_kind": check_kind,
                "stage_ids": bp["stage_ids"],
                "before_violation_type": bp["violation_type"],
                "after_violation_type": after_vtype,
                "dominant_cause": dominant_cause,
                "before_setup_slack_ps": bp["slack_setup_ps"],
                "after_setup_slack_ps": ap["slack_setup_ps"],
                "before_hold_slack_ps": bp["slack_hold_ps"],
                "after_hold_slack_ps": ap["slack_hold_ps"],
                "before_slack_ps": before_relevant_slack,
                "after_slack_ps": after_relevant_slack,
                "applied_fixes": ap["applied_fixes"],
                "before_gate_delay_ps": bp["gate_delay_ps"],
                "before_wire_delay_ps": bp["wire_delay_ps"],
                "after_gate_delay_ps": ap["gate_delay_ps"],
                "after_wire_delay_ps": ap["wire_delay_ps"],
                "closed": (not ap["setup_violating"]) and (not ap["hold_violating"]),
            }
        )

    before_stages = {s["stage_id"]: s for s in before["stages"]}
    stage_topology: List[Dict[str, Any]] = []
    for st_after in after["stages"]:
        sid = st_after["stage_id"]
        st_before = before_stages[sid]
        stage_topology.append(
            {
                "stage_id": sid,
                "label": st_after["label"],
                "col": st_after["col"],
                "row": st_after["row"],
                "edited": st_after["edited"],
                "eco_action": st_after["eco_action"],
                "eco_badge": st_after["eco_badge"],
                "eco_label": st_after["eco_label"],
                "before_gate_delay_ps": st_before["gate_delay_ps"],
                "before_wire_delay_ps": st_before["wire_delay_ps"],
                "before_delay_ps": st_before["stage_delay_max_ps"],
                "after_gate_delay_ps": st_after["gate_delay_ps"],
                "after_wire_delay_ps": st_after["wire_delay_ps"],
                "after_buffer_delay_ps": st_after["buffer_delay_ps"],
                "after_delay_ps": st_after["stage_delay_max_ps"],
                "delta_delay_ps": round(st_after["stage_delay_max_ps"] - st_before["stage_delay_max_ps"], 2),
                "before_leakage_nW": st_before["leakage_nW"],
                "after_leakage_nW": st_after["leakage_nW"],
            }
        )

    return {
        "preset_id": macro.preset_id,
        "preset_name": macro.name,
        "t_clk_ps": macro.t_clk_ps,
        "i_leak_limit_nW": macro.i_leak_limit_nW,
        "before_summary": {
            "setup_violations": before["setup_violations"],
            "hold_violations": before["hold_violations"],
            "setup_wns_ps": before["setup_wns_ps"],
            "hold_wns_ps": before["hold_wns_ps"],
            "min_setup_slack_ps": before["min_setup_slack_ps"],
            "min_hold_slack_ps": before["min_hold_slack_ps"],
            "total_leakage_nW": before["total_leakage_nW"],
        },
        "after_summary": {
            "setup_violations": after["setup_violations"],
            "hold_violations": after["hold_violations"],
            "setup_wns_ps": after["setup_wns_ps"],
            "hold_wns_ps": after["hold_wns_ps"],
            "min_setup_slack_ps": after["min_setup_slack_ps"],
            "min_hold_slack_ps": after["min_hold_slack_ps"],
            "total_leakage_nW": after["total_leakage_nW"],
            "within_leakage_budget": after["within_leakage_budget"],
            "new_cross_violations": eco["new_cross_violations"],
        },
        "setup_root_cause": grover["setup_root_cause"],
        "hold_root_cause": grover["hold_root_cause"],
        "grover_boost": grover["grover_boost"],
        "top_amplified_corners": grover["top_amplified_corners"],
        "circuit_metrics": grover["circuit_metrics"],
        "eco_summary": {
            "qaoa_qubits": eco["qaoa_qubits"],
            "chosen_actions": eco["chosen_actions"],
            "new_cross_violations": eco["new_cross_violations"],
        },
        "stages": stage_topology,
        "paths": combined_paths,
    }

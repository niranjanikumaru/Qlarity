"""Modern Qiskit 2.x quantum timing-verification and QAOA timing-closure engines.

Combines three hardware-viable Qiskit primitives on <= 10 qubits:
1. Challenge 3A: Quantum Statistical Timing Failure Estimation (IQAE & MLAE)
2. Challenge 4A: Quantum Statistical Critical-Path Corner Search (Grover)
3. Challenge 3B & 4B: Coupled Setup / Hold / Leakage Repair via QAOA + CVaR-COBYLA

Uses modern Qiskit 2.x APIs only (``QuantumCircuit``, ``StatePreparation``,
``MCXGate``, ``SparsePauliOp``, ``StatevectorSampler``,
``generate_preset_pass_manager``, ``scipy.optimize``).
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
from qiskit import QuantumCircuit
from qiskit.circuit.library import MCXGate, StatePreparation
from qiskit.primitives import StatevectorSampler
from qiskit.quantum_info import SparsePauliOp, Statevector
from qiskit.transpiler.preset_passmanagers import generate_preset_pass_manager
from scipy import stats
from scipy.optimize import minimize, minimize_scalar

from ..classical.monte_carlo import clopper_pearson
from ..physics.timing import (
    CellClass,
    TimingMacro,
    build_variation_marginals,
    evaluate_macro,
    evaluate_signoff,
    gate_delay_ps,
    select_bottleneck_stages,
    stage_timing_and_leakage,
    wire_delay_ps,
)


def _transpile_metrics(qc: QuantumCircuit, seed: int = 42) -> Dict[str, int]:
    """Compile circuit with modern preset pass manager and report hardware resource counts."""
    pm = generate_preset_pass_manager(
        optimization_level=1,
        basis_gates=["cx", "rz", "sx", "x"],
        seed_transpiler=seed,
    )
    compiled = pm.run(qc)
    two_q = sum(1 for inst in compiled.data if inst.operation.num_qubits >= 2)
    return {
        "num_qubits": int(compiled.num_qubits),
        "transpiled_depth": int(compiled.depth()),
        "two_qubit_gate_count": int(two_q),
        "raw_depth": int(qc.depth()),
    }


# ---------------------------------------------------------------------------
# 1. Challenge 3A — Amplitude Estimation (MLAE + IQAE) & Monte Carlo
# ---------------------------------------------------------------------------

def _build_timing_oracle_and_state_prep(
    macro: TimingMacro,
    include_leakage_in_oracle: bool = False,
) -> Dict[str, Any]:
    """Build 6-qubit state preparation + reversible timing-failure oracle A|0>.

    Qubit layout (6 qubits total):
        q[0..2] : 8-bin delta_Vth variation state
        q[3..4] : 4-bin delta_Leff variation state
        q[5]    : objective flag qubit (|1> iff corner violates timing / leakage)
    """
    var_vth, var_leff = build_variation_marginals(macro.sigma_vth_mV, macro.sigma_leff_nm)
    n_vth, n_leff = var_vth.n_bins, var_leff.n_bins  # 8, 4
    n_input = 5
    flag_qubit = 5
    n_total = 6

    corners: List[Dict[str, Any]] = []
    probs = np.zeros(n_vth * n_leff, dtype=float)
    fail_bits = np.zeros(n_vth * n_leff, dtype=bool)

    for iv, (dv, pv) in enumerate(zip(var_vth.values, var_vth.probabilities)):
        for il, (dl, pl) in enumerate(zip(var_leff.values, var_leff.probabilities)):
            idx = iv | (il << 3)
            ev = evaluate_macro(macro, delta_vth_mV=dv, delta_leff_nm=dl)
            is_fail = bool(ev["any_violation"] or (include_leakage_in_oracle and ev["leakage_violation"]))
            probs[idx] = float(pv * pl)
            fail_bits[idx] = is_fail
            corners.append(
                {
                    "state_int": idx,
                    "i_vth": iv,
                    "i_leff": il,
                    "delta_vth_mV": round(float(dv), 3),
                    "delta_leff_nm": round(float(dl), 3),
                    "prob": float(pv * pl),
                    "fail": is_fail,
                    "setup_wns_ps": ev["setup_wns_ps"],
                    "hold_wns_ps": ev["hold_wns_ps"],
                    "min_setup_slack_ps": ev["min_setup_slack_ps"],
                    "min_hold_slack_ps": ev["min_hold_slack_ps"],
                    "worst_path": ev["paths"][0]["path_id"] if ev["paths"] else "",
                    "worst_path_kind": ev["paths"][0]["dominant_check"] if ev["paths"] else "",
                }
            )

    probs /= probs.sum()
    exact_p_fail = float(np.sum(probs[fail_bits]))

    # State preparation (unitary)
    sp_vth = StatePreparation(np.sqrt(np.asarray(var_vth.probabilities, dtype=float)), label="SP_Vth")
    sp_leff = StatePreparation(np.sqrt(np.asarray(var_leff.probabilities, dtype=float)), label="SP_Leff")

    oracle_qc = QuantumCircuit(n_total, name="O_timing_fail")
    for c in corners:
        if c["fail"]:
            ctrl_str = f"{c['i_leff']:02b}{c['i_vth']:03b}"
            mcx = MCXGate(n_input, ctrl_state=ctrl_str)
            oracle_qc.append(mcx, list(range(n_input)) + [flag_qubit])

    A_qc = QuantumCircuit(n_total, name="A_timing")
    A_qc.append(sp_vth, [0, 1, 2])
    A_qc.append(sp_leff, [3, 4])
    A_qc.compose(oracle_qc, inplace=True)

    # Grover operator Q = -A S_0 A† S_chi (global -1 ignored by probabilities)
    Q_qc = QuantumCircuit(n_total, name="Q_timing")
    Q_qc.z(flag_qubit)  # S_chi
    Q_qc.compose(A_qc.inverse(), inplace=True)
    # S_0: reflection about |000000>
    Q_qc.x(range(n_total))
    Q_qc.h(flag_qubit)
    Q_qc.append(MCXGate(n_input), list(range(n_input)) + [flag_qubit])
    Q_qc.h(flag_qubit)
    Q_qc.x(range(n_total))
    Q_qc.compose(A_qc, inplace=True)

    return {
        "A_circuit": A_qc,
        "oracle_circuit": oracle_qc,
        "grover_circuit": Q_qc,
        "flag_qubit": flag_qubit,
        "n_input_qubits": n_input,
        "n_total_qubits": n_total,
        "exact_p_fail": exact_p_fail,
        "probs": probs,
        "fail_bits": fail_bits,
        "corners": corners,
    }


def _sample_flag_prob(
    A_qc: QuantumCircuit,
    Q_qc: QuantumCircuit,
    k: int,
    shots: int,
    flag_qubit: int,
    sampler: StatevectorSampler,
) -> Tuple[int, int]:
    """Run Q^k A |0>, measure objective flag qubit, return (good_count, shots)."""
    qc = A_qc.copy()
    for _ in range(k):
        qc.compose(Q_qc, inplace=True)
    circ = QuantumCircuit(qc.num_qubits, 1)
    circ.compose(qc, inplace=True)
    circ.measure(flag_qubit, 0)
    result = sampler.run([circ], shots=shots).result()
    counts = result[0].data.c.get_counts()
    good = int(counts.get("1", 0))
    return good, int(shots)


def _run_mlae_modern(
    context: Dict[str, Any],
    schedule: Sequence[int] = (0, 1, 2, 4),
    shots_per_round: int = 128,
    alpha: float = 0.05,
    seed: int = 42,
) -> Dict[str, Any]:
    """Maximum Likelihood Amplitude Estimation via modern StatevectorSampler + scipy MLE."""
    t0 = time.perf_counter()
    A_qc, Q_qc = context["A_circuit"], context["grover_circuit"]
    flag_qubit = context["flag_qubit"]
    sampler = StatevectorSampler(default_shots=shots_per_round, seed=np.random.default_rng(seed))

    observations: List[Tuple[int, int, int]] = []
    for k in schedule:
        good, n_sh = _sample_flag_prob(A_qc, Q_qc, int(k), shots_per_round, flag_qubit, sampler)
        observations.append((int(k), good, n_sh))

    def _neg_loglik(theta: float) -> float:
        nll = 0.0
        for k, good, n_sh in observations:
            arg = (2 * k + 1) * theta
            p_k = min(max(math.sin(arg) ** 2, 1e-12), 1.0 - 1e-12)
            nll -= good * math.log(p_k) + (n_sh - good) * math.log(1.0 - p_k)
        return nll

    grid = np.linspace(1e-6, 0.5 * math.pi - 1e-6, 512)
    best_grid = float(grid[int(np.argmin([_neg_loglik(float(th)) for th in grid]))])
    half_step = 0.5 * math.pi / 256.0
    lo_b = max(1e-8, best_grid - 2.0 * half_step)
    hi_b = min(0.5 * math.pi - 1e-8, best_grid + 2.0 * half_step)
    opt = minimize_scalar(_neg_loglik, bounds=(lo_b, hi_b), method="bounded")
    theta_hat = float(opt.x)
    p_hat = float(np.clip(math.sin(theta_hat) ** 2, 0.0, 1.0))

    # Fisher information in theta-space: I(theta) = sum 4 * N_k * (2k+1)^2
    fisher_theta = sum(4.0 * n_sh * ((2 * k + 1) ** 2) for k, _, n_sh in observations)
    z = float(stats.norm.ppf(1.0 - alpha / 2.0))
    d_theta = z / math.sqrt(max(fisher_theta, 1e-9))

    if p_hat <= 1e-4 or p_hat >= 1.0 - 1e-4:
        # Likelihood-ratio fallback near zero/one boundaries
        nll_min = _neg_loglik(theta_hat)
        chi2_cut = 0.5 * float(stats.chi2.ppf(1.0 - alpha, df=1))
        ok = [float(th) for th in grid if _neg_loglik(float(th)) - nll_min <= chi2_cut]
        th_lo = min(ok) if ok else max(0.0, theta_hat - d_theta)
        th_hi = max(ok) if ok else min(0.5 * math.pi, theta_hat + d_theta)
    else:
        th_lo = max(0.0, theta_hat - d_theta)
        th_hi = min(0.5 * math.pi, theta_hat + d_theta)

    ci_lo = min(p_hat, float(math.sin(th_lo) ** 2))
    ci_hi = max(p_hat, float(math.sin(th_hi) ** 2))
    oracle_queries = sum(n_sh * (2 * k + 1) for k, _, n_sh in observations)

    return {
        "method": "MLAE",
        "p_fail": round(p_hat, 6),
        "ci": [round(ci_lo, 6), round(ci_hi, 6)],
        "oracle_queries": int(oracle_queries),
        "schedule": [int(k) for k in schedule],
        "error_vs_exact": round(abs(p_hat - context["exact_p_fail"]), 6),
        "elapsed_s": round(time.perf_counter() - t0, 4),
    }


def _run_iqae_modern(
    context: Dict[str, Any],
    epsilon_target: float = 0.04,
    shots_per_round: int = 128,
    alpha: float = 0.05,
    seed: int = 43,
) -> Dict[str, Any]:
    """Iterative Quantum Amplitude Estimation (Grinko et al. 2021) via StatevectorSampler."""
    t0 = time.perf_counter()
    A_qc, Q_qc = context["A_circuit"], context["grover_circuit"]
    flag_qubit = context["flag_qubit"]
    sampler = StatevectorSampler(default_shots=shots_per_round, seed=np.random.default_rng(seed))

    # Initial k=0 round
    good0, n0 = _sample_flag_prob(A_qc, Q_qc, 0, shots_per_round, flag_qubit, sampler)
    p0_lo, p0_hi = clopper_pearson(good0, n0, alpha=alpha * 0.25)
    th_lo = math.asin(math.sqrt(p0_lo))
    th_hi = math.asin(math.sqrt(p0_hi))
    oracle_queries = n0
    powers_used = [0]

    # Adaptive doubling rounds keeping (4k+2)*[th_lo, th_hi] within monotonic half-period [m*pi/2, (m+1)*pi/2]
    max_rounds = 6
    for r in range(1, max_rounds + 1):
        p_lo_cur = math.sin(th_lo) ** 2
        p_hi_cur = math.sin(th_hi) ** 2
        if 0.5 * (p_hi_cur - p_lo_cur) <= epsilon_target:
            break

        # Choose largest valid power factor in this interval
        width = max(th_hi - th_lo, 1e-6)
        k_max_cand = max(1, min(12, int((0.45 * math.pi / width - 1.0) / 2.0)))
        chosen_k: Optional[int] = None
        for k_try in range(k_max_cand, 0, -1):
            factor = 2 * k_try + 1
            m_lo = int(math.floor(factor * th_lo / (0.5 * math.pi)))
            m_hi = int(math.floor(factor * th_hi / (0.5 * math.pi)))
            if m_lo == m_hi:
                chosen_k = k_try
                break

        if chosen_k is None:
            # Crosses a multiple of pi/2 cleanly at small k; refine k=0 with extra shots instead
            chosen_k = 0

        factor = 2 * chosen_k + 1
        good_k, n_k = _sample_flag_prob(A_qc, Q_qc, chosen_k, shots_per_round, flag_qubit, sampler)
        oracle_queries += n_k * factor
        powers_used.append(chosen_k)

        pk_lo, pk_hi = clopper_pearson(good_k, n_k, alpha=alpha / max_rounds)
        m_branch = int(math.floor(factor * 0.5 * (th_lo + th_hi) / (0.5 * math.pi)))
        a_lo = math.asin(math.sqrt(pk_lo))
        a_hi = math.asin(math.sqrt(pk_hi))
        if m_branch % 2 == 0:
            raw_lo = (m_branch * 0.5 * math.pi + a_lo) / factor
            raw_hi = (m_branch * 0.5 * math.pi + a_hi) / factor
        else:
            raw_lo = ((m_branch + 1) * 0.5 * math.pi - a_hi) / factor
            raw_hi = ((m_branch + 1) * 0.5 * math.pi - a_lo) / factor

        if raw_hi >= th_lo and raw_lo <= th_hi:
            th_lo = max(th_lo, raw_lo)
            th_hi = min(th_hi, raw_hi)

    th_mid = 0.5 * (th_lo + th_hi)
    p_est = float(np.clip(math.sin(th_mid) ** 2, 0.0, 1.0))
    ci_lo = float(np.clip(math.sin(th_lo) ** 2, 0.0, p_est))
    ci_hi = float(np.clip(math.sin(th_hi) ** 2, p_est, 1.0))

    return {
        "method": "IQAE",
        "p_fail": round(p_est, 6),
        "ci": [round(ci_lo, 6), round(ci_hi, 6)],
        "oracle_queries": int(oracle_queries),
        "powers": powers_used,
        "error_vs_exact": round(abs(p_est - context["exact_p_fail"]), 6),
        "elapsed_s": round(time.perf_counter() - t0, 4),
    }


def _run_mc_matched(
    context: Dict[str, Any],
    n_samples: int = 2304,
    alpha: float = 0.05,
    seed: int = 42,
) -> Dict[str, Any]:
    t0 = time.perf_counter()
    rng = np.random.default_rng(seed)
    draws = rng.choice(len(context["probs"]), size=n_samples, replace=True, p=context["probs"])
    n_fail = int(np.sum(context["fail_bits"][draws]))
    p_est = float(n_fail / n_samples)
    ci_lo, ci_hi = clopper_pearson(n_fail, n_samples, alpha=alpha)
    return {
        "method": "Monte Carlo",
        "p_fail": round(p_est, 6),
        "ci": [round(ci_lo, 6), round(ci_hi, 6)],
        "oracle_queries": int(n_samples),
        "error_vs_exact": round(abs(p_est - context["exact_p_fail"]), 6),
        "elapsed_s": round(time.perf_counter() - t0, 4),
    }


def run_timing_failure_estimation(
    macro: TimingMacro,
    include_leakage_in_oracle: bool = False,
    seed: int = 42,
) -> Dict[str, Any]:
    """Compare Exact, Monte Carlo, IQAE, and MLAE failure probability estimation on 6 qubits."""
    context = _build_timing_oracle_and_state_prep(macro, include_leakage_in_oracle=include_leakage_in_oracle)
    mlae = _run_mlae_modern(context, seed=seed)
    iqae = _run_iqae_modern(context, seed=seed + 1)
    mc = _run_mc_matched(context, n_samples=mlae["oracle_queries"], seed=seed)
    resources = _transpile_metrics(context["A_circuit"], seed=seed)
    return {
        "context": context,
        "exact_p_fail": round(context["exact_p_fail"], 6),
        "mlae": mlae,
        "iqae": iqae,
        "monte_carlo": mc,
        "circuit_resources": resources,
    }


# ---------------------------------------------------------------------------
# 2. Challenge 4A — Grover Amplification Search for Statistical Failure Corners
# ---------------------------------------------------------------------------

def run_grover_corner_search(
    context: Dict[str, Any],
    shots: int = 512,
    seed: int = 42,
) -> Dict[str, Any]:
    """Apply 1-2 Grover iterations to amplify rare (delta_Vth, delta_Leff) failure corners."""
    p_exact = context["exact_p_fail"]
    A_qc, Q_qc = context["A_circuit"], context["grover_circuit"]
    n_input = context["n_input_qubits"]
    sampler = StatevectorSampler(default_shots=shots, seed=np.random.default_rng(seed))

    # Pick k in {1, 2} that maximizes sin^2((2k+1)*theta) for rare/statistical failures
    if p_exact <= 0.0:
        best_k = 1
    elif p_exact >= 1.0:
        best_k = 1
    else:
        theta = math.asin(math.sqrt(p_exact))
        k_scores = {k: math.sin((2 * k + 1) * theta) ** 2 for k in (1, 2)}
        best_k = max(k_scores, key=k_scores.get)  # type: ignore[arg-type]

    def _measure_corners(k: int) -> Dict[str, Any]:
        qc = A_qc.copy()
        for _ in range(k):
            qc.compose(Q_qc, inplace=True)
        circ = QuantumCircuit(qc.num_qubits, n_input)
        circ.compose(qc, inplace=True)
        circ.measure(list(range(n_input)), list(range(n_input)))
        res = sampler.run([circ], shots=shots).result()
        counts = res[0].data.c.get_counts()

        corner_by_int = {c["state_int"]: c for c in context["corners"]}
        fail_hits = 0
        fail_counts: Dict[int, int] = {}
        grid = [[0.0 for _ in range(8)] for _ in range(4)]
        state_probs: List[Dict[str, Any]] = []
        for bitstr, cnt in counts.items():
            st = int(bitstr, 2)
            c = corner_by_int[st]
            p_meas = cnt / shots
            grid[c["i_leff"]][c["i_vth"]] = round(p_meas, 5)
            state_probs.append(
                {
                    "state_int": st,
                    "delta_vth_mV": c["delta_vth_mV"],
                    "delta_leff_nm": c["delta_leff_nm"],
                    "prob": round(p_meas, 5),
                    "fail": c["fail"],
                    "worst_path": c["worst_path"],
                    "worst_path_kind": c["worst_path_kind"],
                }
            )
            if c["fail"]:
                fail_hits += cnt
                fail_counts[st] = fail_counts.get(st, 0) + cnt
        state_probs.sort(key=lambda x: x["prob"], reverse=True)
        return {
            "hit_rate": fail_hits / shots,
            "fail_counts": fail_counts,
            "grid": grid,
            "top_states": state_probs[:6],
            "resources": _transpile_metrics(circ, seed=seed),
        }

    sweeps = {0: _measure_corners(0), 1: _measure_corners(1), 2: _measure_corners(2)}
    base = sweeps[0]
    amp = sweeps[best_k]

    vth_bins = sorted({c["i_vth"]: c["delta_vth_mV"] for c in context["corners"]}.items())
    leff_bins = sorted({c["i_leff"]: c["delta_leff_nm"] for c in context["corners"]}.items())
    fail_mask = [[False for _ in range(8)] for _ in range(4)]
    corner_meta: List[List[Dict[str, Any]]] = [[{} for _ in range(8)] for _ in range(4)]
    for c in context["corners"]:
        fail_mask[c["i_leff"]][c["i_vth"]] = bool(c["fail"])
        corner_meta[c["i_leff"]][c["i_vth"]] = {
            "delta_vth_mV": c["delta_vth_mV"],
            "delta_leff_nm": c["delta_leff_nm"],
            "setup_wns_ps": c["setup_wns_ps"],
            "hold_wns_ps": c["hold_wns_ps"],
            "worst_path": c["worst_path"],
            "worst_path_kind": c["worst_path_kind"],
            "fail": bool(c["fail"]),
        }

    baseline_rate_floor = max(base["hit_rate"], 1e-6)
    iterations_payload = {
        str(k): {
            "k": k,
            "hit_rate": round(sweeps[k]["hit_rate"], 4),
            "boost_vs_k0": round(sweeps[k]["hit_rate"] / baseline_rate_floor, 2) if p_exact > 0 else 1.0,
            "grid": sweeps[k]["grid"],
            "top_states": sweeps[k]["top_states"],
        }
        for k in (0, 1, 2)
    }
    peak_k = max((1, 2), key=lambda k: sweeps[k]["hit_rate"])

    corner_by_int = {c["state_int"]: c for c in context["corners"]}
    top_corners = []
    for st, cnt in sorted(amp["fail_counts"].items(), key=lambda kv: kv[1], reverse=True)[:5]:
        c = corner_by_int[st]
        top_corners.append(
            {
                "delta_vth_mV": c["delta_vth_mV"],
                "delta_leff_nm": c["delta_leff_nm"],
                "prior_prob": round(c["prob"], 5),
                "grover_samples": cnt,
                "grover_share": round(cnt / shots, 4),
                "setup_wns_ps": c["setup_wns_ps"],
                "hold_wns_ps": c["hold_wns_ps"],
                "worst_path": c["worst_path"],
                "worst_path_kind": c["worst_path_kind"],
            }
        )

    baseline_rate = max(base["hit_rate"], 1e-6)
    gain = amp["hit_rate"] / baseline_rate if p_exact > 0 else 1.0
    return {
        "nominal_traversal_note": (
            "Nominal deterministic critical-path DAG traversal is O(V + E) classical; "
            "Grover amplitude amplification (k in {1, 2}) searches statistical failure corners "
            "(delta_Vth, delta_Leff) in O(sqrt(N))."
        ),
        "grover_iterations": best_k,
        "shots": shots,
        "baseline_failure_hit_rate": round(base["hit_rate"], 4),
        "amplified_failure_hit_rate": round(amp["hit_rate"], 4),
        "amplification_gain": round(gain, 2),
        "top_amplified_corners": top_corners,
        "iteration_sweeps": {
            "vth_bins_mV": [v for _, v in vth_bins],
            "leff_bins_nm": [v for _, v in leff_bins],
            "fail_mask": fail_mask,
            "corner_meta": corner_meta,
            "iterations": iterations_payload,
            "peak_k": peak_k,
        },
        "circuit_resources": amp["resources"],
    }


# ---------------------------------------------------------------------------
# 3. Challenge 3B & 4B — Coupled Setup / Hold / Leakage QUBO via QAOA
# ---------------------------------------------------------------------------

def _build_repair_qubo(
    macro: TimingMacro,
    bottlenecks: List[str],
    overflow_map: Optional[Dict[str, float]] = None,
) -> Dict[str, Any]:
    """Construct coupled quadratic QUBO H(x) over top K bottleneck stages (2K qubits).

    Variables for stage j in [0..K-1]:
        x_{2j}   = x_fast_j (swap stage j to LVT/upsized -> fixes setup, increases I_leak)
        x_{2j+1} = x_slow_j (insert delay buffer -> fixes hold, reduces I_leak or slight boost)
    """
    n_stages = len(bottlenecks)
    n_vars = 2 * n_stages
    ov_lookup = dict(macro.overflow_map)
    if overflow_map:
        ov_lookup.update(overflow_map)

    stage_map = macro.stage_map()
    deltas: List[Dict[str, float]] = []
    for sid in bottlenecks:
        st = stage_map[sid]
        ov = ov_lookup.get(sid)
        base = stage_timing_and_leakage(st.with_cell_class(CellClass.SVT), macro.v_dd_V, macro.temperature_K, 0.0, 0.0, ov, macro.device)
        fast = stage_timing_and_leakage(st.with_cell_class(CellClass.LVT), macro.v_dd_V, macro.temperature_K, 0.0, 0.0, ov, macro.device)
        slow = stage_timing_and_leakage(st.with_cell_class(CellClass.BUFFER), macro.v_dd_V, macro.temperature_K, 0.0, 0.0, ov, macro.device)
        deltas.append(
            {
                "stage_id": sid,
                "dt_fast_max": fast["stage_delay_max_ps"] - base["stage_delay_max_ps"],
                "dt_fast_min": fast["stage_delay_min_ps"] - base["stage_delay_min_ps"],
                "dt_slow_max": slow["stage_delay_max_ps"] - base["stage_delay_max_ps"],
                "dt_slow_min": slow["stage_delay_min_ps"] - base["stage_delay_min_ps"],
                "dl_fast_nW": fast["leakage_nW"] - base["leakage_nW"],
                "dl_slow_nW": slow["leakage_nW"] - base["leakage_nW"],
            }
        )

    Q = np.zeros((n_vars, n_vars), dtype=float)
    const_offset = 0.0

    def _add_square_term(coeffs: Dict[int, float], shift: float, weight: float) -> None:
        nonlocal const_offset
        # weight * (sum_i c_i x_i + shift)^2 using x_i^2 = x_i
        const_offset += weight * (shift ** 2)
        items = list(coeffs.items())
        for idx_i, ci in items:
            Q[idx_i, idx_i] += weight * (ci * ci + 2.0 * ci * shift)
        for a in range(len(items)):
            for b in range(a + 1, len(items)):
                ia, ca = items[a]
                ib, cb = items[b]
                lo, hi = min(ia, ib), max(ia, ib)
                Q[lo, hi] += weight * 2.0 * ca * cb

    # Statistical signoff + tail guardband targets so repairs eliminate 3-sigma tail violations too
    signoff = evaluate_signoff(macro, overflow_map=overflow_map)
    setup_guard_ps = 22.0
    hold_guard_ps = 18.0
    lambda_setup = 0.08
    lambda_hold = 0.16
    lambda_leak = 2.6
    lambda_ex = 140.0

    stage_to_idx = {sid: j for j, sid in enumerate(bottlenecks)}
    for p in signoff["paths"]:
        active = [stage_to_idx[sid] for sid in p["stage_ids"] if sid in stage_to_idx]
        if not active:
            continue
        # Setup quadratic penalty centered at required delay reduction
        if p["setup_slack_ps"] < setup_guard_ps:
            req_speedup = setup_guard_ps - p["setup_slack_ps"]
            coeffs_su: Dict[int, float] = {}
            for j in active:
                coeffs_su[2 * j] = deltas[j]["dt_fast_max"]
                coeffs_su[2 * j + 1] = deltas[j]["dt_slow_max"]
            # Penalize (-dD_max - req_speedup)^2 == (sum dt*x + req_speedup)^2
            _add_square_term(coeffs_su, req_speedup, lambda_setup)

        # Hold quadratic penalty centered at required min-delay boost
        if p["hold_slack_ps"] < hold_guard_ps:
            req_slowdown = hold_guard_ps - p["hold_slack_ps"]
            coeffs_ho: Dict[int, float] = {}
            for j in active:
                coeffs_ho[2 * j] = deltas[j]["dt_fast_min"]
                coeffs_ho[2 * j + 1] = deltas[j]["dt_slow_min"]
            _add_square_term(coeffs_ho, -req_slowdown, lambda_hold)

    # Leakage power penalty from physics/leakage.py
    for j in range(n_stages):
        Q[2 * j, 2 * j] += lambda_leak * deltas[j]["dl_fast_nW"]
        Q[2 * j + 1, 2 * j + 1] += lambda_leak * deltas[j]["dl_slow_nW"]
        # Mutual exclusion x_fast_j * x_slow_j
        Q[2 * j, 2 * j + 1] += lambda_ex

    return {
        "Q": Q,
        "const_offset": float(const_offset),
        "n_vars": n_vars,
        "bottlenecks": bottlenecks,
        "deltas": deltas,
    }


def _eval_qubo(Q: np.ndarray, const_offset: float, bitvec: Sequence[int]) -> float:
    x = np.asarray(bitvec, dtype=float)
    return float(const_offset + x @ Q @ x)


def _decode_stage_classes(bottlenecks: List[str], bits: Sequence[int]) -> Dict[str, CellClass]:
    """Decode QUBO bitstring (little-endian index order) into CellClass per bottleneck stage."""
    out: Dict[str, CellClass] = {}
    for j, sid in enumerate(bottlenecks):
        xf = int(bits[2 * j])
        xs = int(bits[2 * j + 1])
        if xf == 1 and xs == 0:
            out[sid] = CellClass.LVT
        elif xs == 1 and xf == 0:
            out[sid] = CellClass.BUFFER
        else:
            out[sid] = CellClass.SVT
    return out


def _qubo_to_ising_hamiltonian(Q: np.ndarray) -> SparsePauliOp:
    """Map QUBO matrix (excluding constant) to SparsePauliOp via x_i = (1 - Z_i) / 2."""
    n = Q.shape[0]
    Q_sym = 0.5 * (Q + Q.T)
    z_linear = np.zeros(n, dtype=float)
    zz_pairs: Dict[Tuple[int, int], float] = {}

    for i in range(n):
        qii = Q_sym[i, i]
        z_linear[i] -= 0.5 * qii
        for j in range(i + 1, n):
            qij = 2.0 * Q_sym[i, j]
            if abs(qij) < 1e-12:
                continue
            z_linear[i] -= 0.25 * qij
            z_linear[j] -= 0.25 * qij
            zz_pairs[(i, j)] = zz_pairs.get((i, j), 0.0) + 0.25 * qij

    pauli_terms: List[Tuple[str, float]] = []
    for i, coeff in enumerate(z_linear):
        if abs(coeff) > 1e-9:
            label = ["I"] * n
            label[n - 1 - i] = "Z"
            pauli_terms.append(("".join(label), float(coeff)))
    for (i, j), coeff in zz_pairs.items():
        if abs(coeff) > 1e-9:
            label = ["I"] * n
            label[n - 1 - i] = "Z"
            label[n - 1 - j] = "Z"
            pauli_terms.append(("".join(label), float(coeff)))

    if not pauli_terms:
        pauli_terms.append(("I" * n, 0.0))
    return SparsePauliOp.from_list(pauli_terms).simplify()


def _build_qaoa_ansatz(
    hamiltonian: SparsePauliOp,
    gammas: Sequence[float],
    betas: Sequence[float],
) -> QuantumCircuit:
    """Construct shallow hardware-viable QAOA circuit (n <= 10 qubits)."""
    n = hamiltonian.num_qubits
    qc = QuantumCircuit(n, name="QAOA_timing")
    qc.h(range(n))

    paulis = hamiltonian.paulis.to_labels()
    coeffs = np.real(hamiltonian.coeffs)

    for gamma, beta in zip(gammas, betas):
        # Cost unitary exp(-i * gamma * H_C)
        for label, coeff in zip(paulis, coeffs):
            if abs(coeff) < 1e-9 or label == "I" * n:
                continue
            z_qubits = [n - 1 - pos for pos, ch in enumerate(label) if ch == "Z"]
            if len(z_qubits) == 1:
                qc.rz(2.0 * float(gamma) * float(coeff), z_qubits[0])
            elif len(z_qubits) == 2:
                q0, q1 = z_qubits
                qc.rzz(2.0 * float(gamma) * float(coeff), q0, q1)
        # Mixer unitary exp(-i * beta * sum X_i)
        for q in range(n):
            qc.rx(2.0 * float(beta), q)
    return qc


def _solve_classical_baselines(
    Q: np.ndarray,
    const_offset: float,
    bottlenecks: List[str],
) -> Dict[str, Any]:
    """Exact Brute-Force global optimum and Classical Greedy heuristic on the QUBO."""
    n = Q.shape[0]
    best_bits = [0] * n
    best_energy = _eval_qubo(Q, const_offset, best_bits)

    for code in range(1, 1 << n):
        bits = [(code >> i) & 1 for i in range(n)]
        # Enforce mutual exclusion validity on exact solver too
        if any(bits[2 * j] == 1 and bits[2 * j + 1] == 1 for j in range(len(bottlenecks))):
            continue
        en = _eval_qubo(Q, const_offset, bits)
        if en < best_energy:
            best_energy = en
            best_bits = bits

    # Greedy single-stage coordinate descent (picking {SVT, LVT, BUFFER} greedily per stage)
    greedy_bits = [0] * n
    cur_en = _eval_qubo(Q, const_offset, greedy_bits)
    improved = True
    while improved:
        improved = False
        for j in range(len(bottlenecks)):
            best_local = (greedy_bits[2 * j], greedy_bits[2 * j + 1])
            for cand in ((0, 0), (1, 0), (0, 1)):
                trial = list(greedy_bits)
                trial[2 * j], trial[2 * j + 1] = cand
                en = _eval_qubo(Q, const_offset, trial)
                if en < cur_en - 1e-9:
                    cur_en = en
                    best_local = cand
                    improved = True
            greedy_bits[2 * j], greedy_bits[2 * j + 1] = best_local

    return {
        "exact_bits": best_bits,
        "exact_energy": round(best_energy, 4),
        "exact_classes": {k: v.value for k, v in _decode_stage_classes(bottlenecks, best_bits).items()},
        "greedy_bits": greedy_bits,
        "greedy_energy": round(cur_en, 4),
        "greedy_classes": {k: v.value for k, v in _decode_stage_classes(bottlenecks, greedy_bits).items()},
    }


def optimize_timing_qaoa(
    macro: TimingMacro,
    overflow_map: Optional[Dict[str, float]] = None,
    n_stages: int = 4,
    reps: int = 2,
    shots: int = 512,
    cvar_alpha: float = 0.25,
    seed: int = 42,
) -> Dict[str, Any]:
    """Solve coupled Setup / Hold / Leakage repair QUBO using CVaR-COBYLA QAOA (8-10 qubits)."""
    t0 = time.perf_counter()
    k_stages = max(3, min(5, int(n_stages)))
    bottlenecks = select_bottleneck_stages(macro, max_stages=k_stages, overflow_map=overflow_map)
    qubo = _build_repair_qubo(macro, bottlenecks, overflow_map=overflow_map)
    Q, const_offset = qubo["Q"], qubo["const_offset"]
    n_qubits = qubo["n_vars"]

    baselines = _solve_classical_baselines(Q, const_offset, bottlenecks)
    hamiltonian = _qubo_to_ising_hamiltonian(Q)

    # Normalize Hamiltonian magnitude for smooth QAOA gamma scaling
    h_scale = max(float(np.max(np.abs(np.real(hamiltonian.coeffs)))), 1.0)
    h_scaled = hamiltonian * (1.0 / h_scale)

    sampler = StatevectorSampler(default_shots=shots, seed=np.random.default_rng(seed))
    energy_cache: Dict[int, float] = {}

    def _energy_for_code(code: int) -> float:
        if code not in energy_cache:
            bits = [(code >> i) & 1 for i in range(n_qubits)]
            energy_cache[code] = _eval_qubo(Q, const_offset, bits)
        return energy_cache[code]

    def _cvar_objective(params: np.ndarray) -> float:
        gammas = params[:reps]
        betas = params[reps:]
        qc = _build_qaoa_ansatz(h_scaled, gammas, betas)
        circ = QuantumCircuit(n_qubits, n_qubits)
        circ.compose(qc, inplace=True)
        circ.measure(range(n_qubits), range(n_qubits))
        counts = sampler.run([circ], shots=shots).result()[0].data.c.get_counts()

        samples_en: List[float] = []
        for bitstr, cnt in counts.items():
            code = int(bitstr, 2)
            en = _energy_for_code(code)
            samples_en.extend([en] * cnt)
        samples_en.sort()
        k_keep = max(1, int(math.ceil(cvar_alpha * len(samples_en))))
        return float(np.mean(samples_en[:k_keep]))

    # Multi-start warm schedule + COBYLA optimization
    rng = np.random.default_rng(seed)
    init_starts = [
        np.concatenate([np.linspace(0.35, 0.75, reps), np.linspace(0.55, 0.25, reps)]),
        np.concatenate([rng.uniform(0.2, 0.9, reps), rng.uniform(0.2, 0.7, reps)]),
    ]
    best_opt = None
    for x0 in init_starts:
        res = minimize(_cvar_objective, x0, method="COBYLA", options={"maxiter": 45, "rhobeg": 0.25})
        if best_opt is None or res.fun < best_opt.fun:
            best_opt = res

    assert best_opt is not None
    opt_gammas = best_opt.x[:reps]
    opt_betas = best_opt.x[reps:]

    # Final sampling pass (1024 shots) to decode the lowest-energy valid repair configuration
    final_ansatz = _build_qaoa_ansatz(h_scaled, opt_gammas, opt_betas)
    final_circ = QuantumCircuit(n_qubits, n_qubits)
    final_circ.compose(final_ansatz, inplace=True)
    final_circ.measure(range(n_qubits), range(n_qubits))
    final_counts = sampler.run([final_circ], shots=1024).result()[0].data.c.get_counts()

    qaoa_best_bits = [0] * n_qubits
    qaoa_best_bitstring = "0" * n_qubits
    qaoa_best_en = float("inf")
    top_sampled: List[Dict[str, Any]] = []
    all_shots: List[Tuple[float, str, bool]] = []
    for bitstr, cnt in sorted(final_counts.items(), key=lambda kv: kv[1], reverse=True):
        code = int(bitstr, 2)
        bits = [(code >> i) & 1 for i in range(n_qubits)]
        valid = not any(bits[2 * j] == 1 and bits[2 * j + 1] == 1 for j in range(k_stages))
        en = _eval_qubo(Q, const_offset, bits)
        all_shots.extend([(en, bitstr, valid)] * cnt)
        if valid and en < qaoa_best_en:
            qaoa_best_en = en
            qaoa_best_bits = bits
            qaoa_best_bitstring = bitstr
        if len(top_sampled) < 5:
            top_sampled.append({"bitstring": bitstr, "count": cnt, "energy": round(en, 3), "valid": valid})

    all_shots.sort(key=lambda item: item[0])
    n_shots_total = max(len(all_shots), 1)
    elite_cutoff = max(1, int(math.ceil(cvar_alpha * n_shots_total)))
    cvar_mean_en = float(np.mean([s[0] for s in all_shots[:elite_cutoff]]))
    full_mean_en = float(np.mean([s[0] for s in all_shots]))

    n_buckets = 32
    sorted_bins: List[Dict[str, Any]] = []
    for b_idx in range(n_buckets):
        lo_i = int(b_idx * n_shots_total / n_buckets)
        hi_i = max(lo_i + 1, int((b_idx + 1) * n_shots_total / n_buckets))
        chunk = all_shots[lo_i:hi_i]
        sorted_bins.append(
            {
                "bucket": b_idx,
                "pct_mid": round(100.0 * (b_idx + 0.5) / n_buckets, 1),
                "mean_energy": round(float(np.mean([x[0] for x in chunk])), 3),
                "min_energy": round(float(min(x[0] for x in chunk)), 3),
                "max_energy": round(float(max(x[0] for x in chunk)), 3),
                "in_cvar_tail": (b_idx + 0.5) / n_buckets <= cvar_alpha + 1e-9,
                "valid_fraction": round(sum(1 for x in chunk if x[2]) / len(chunk), 3),
            }
        )

    if not math.isfinite(qaoa_best_en):
        qaoa_best_en = _eval_qubo(Q, const_offset, qaoa_best_bits)

    # Approximation ratio relative to zero-edit baseline E(0) and exact QUBO optimum E*
    base_energy = _eval_qubo(Q, const_offset, [0] * n_qubits)
    denom = max(base_energy - baselines["exact_energy"], 1e-6)
    qaoa_approx_ratio = float(np.clip((base_energy - qaoa_best_en) / denom, 0.0, 1.0))
    greedy_approx_ratio = float(np.clip((base_energy - baselines["greedy_energy"]) / denom, 0.0, 1.0))

    chosen_classes = _decode_stage_classes(bottlenecks, qaoa_best_bits)
    action_labels = {
        CellClass.LVT: "LVT Swap",
        CellClass.BUFFER: "Delay Buffer",
        CellClass.HVT: "HVT Swap",
        CellClass.SVT: "SVT (Unchanged)",
    }
    applied_actions = [
        {
            "stage_id": sid,
            "new_class": chosen_classes[sid].value,
            "action": action_labels[chosen_classes[sid]],
        }
        for sid in bottlenecks
    ]

    qaoa_resources = _transpile_metrics(final_ansatz, seed=seed)
    return {
        "n_qubits": n_qubits,
        "reps": reps,
        "bottleneck_stages": bottlenecks,
        "selected_classes": {k: v.value for k, v in chosen_classes.items()},
        "applied_actions": applied_actions,
        "qaoa_energy": round(qaoa_best_en, 4),
        "baseline_energy": round(base_energy, 4),
        "exact_energy": baselines["exact_energy"],
        "greedy_energy": baselines["greedy_energy"],
        "qaoa_approx_ratio": round(qaoa_approx_ratio, 4),
        "greedy_approx_ratio": round(greedy_approx_ratio, 4),
        "baselines": baselines,
        "top_sampled": top_sampled,
        "cvar_distribution": {
            "cvar_alpha": cvar_alpha,
            "total_shots": n_shots_total,
            "winning_bitstring": qaoa_best_bitstring,
            "winning_energy": round(qaoa_best_en, 4),
            "exact_energy": baselines["exact_energy"],
            "cvar_mean_energy": round(cvar_mean_en, 4),
            "full_mean_energy": round(full_mean_en, 4),
            "sorted_bins": sorted_bins,
        },
        "circuit_resources": qaoa_resources,
        "elapsed_s": round(time.perf_counter() - t0, 4),
    }


# ---------------------------------------------------------------------------
# End-to-End Hybrid Timing Closure Pipeline
# ---------------------------------------------------------------------------

def analyze_and_optimize_timing(
    macro: TimingMacro,
    overflow_map: Optional[Dict[str, float]] = None,
    include_leakage_in_oracle: bool = False,
    n_qaoa_stages: int = 4,
    qaoa_reps: int = 2,
    seed: int = 42,
) -> Dict[str, Any]:
    """Execute full hybrid Quantum Timing Closure pipeline and return structured report."""
    macro_eff = macro.with_overrides(overflow_map=overflow_map) if overflow_map else macro

    # 1. Pre-optimization classical signoff STA & statistical quantum failure estimation
    pre_sta = evaluate_signoff(macro_eff)
    pre_est = run_timing_failure_estimation(
        macro_eff,
        include_leakage_in_oracle=include_leakage_in_oracle,
        seed=seed,
    )

    # 2. Challenge 4A: Grover search for statistical failure corners
    grover = run_grover_corner_search(pre_est["context"], seed=seed)

    # 3. Challenge 3B & 4B: Coupled setup / hold / leakage QAOA repair
    qaoa = optimize_timing_qaoa(
        macro_eff,
        overflow_map=overflow_map,
        n_stages=n_qaoa_stages,
        reps=qaoa_reps,
        seed=seed,
    )

    # 4. Apply QAOA chosen edits and re-verify via STA + MLAE / IQAE / MC
    stage_patch = {sid: CellClass(cls_name) for sid, cls_name in qaoa["selected_classes"].items()}
    post_macro = macro_eff.with_overrides(stage_classes=stage_patch)
    post_sta = evaluate_signoff(post_macro)
    post_est = run_timing_failure_estimation(
        post_macro,
        include_leakage_in_oracle=include_leakage_in_oracle,
        seed=seed + 100,
    )

    # Stage-level telemetry for interactive DAG topology & tooltips
    ov_lookup = dict(macro_eff.overflow_map)
    edit_badges = {
        CellClass.LVT: "SVT → LVT",
        CellClass.BUFFER: "+BUF",
        CellClass.HVT: "SVT → HVT",
    }
    stage_details: List[Dict[str, Any]] = []
    for st_pre, st_post in zip(macro_eff.stages, post_macro.stages):
        ev_pre = pre_sta["stages"][st_pre.stage_id]
        ev_post = post_sta["stages"][st_post.stage_id]
        ov = ov_lookup.get(st_pre.stage_id, st_pre.default_overflow)
        edited = st_post.cell_class != st_pre.cell_class
        badge = edit_badges.get(st_post.cell_class, "") if edited else ""
        stage_details.append(
            {
                "stage_id": st_pre.stage_id,
                "label": st_pre.label,
                "overflow": round(float(ov), 3),
                "before_class": st_pre.cell_class.value,
                "after_class": st_post.cell_class.value,
                "edited": edited,
                "edit_badge": badge,
                "before_gate_delay_ps": round(float(ev_pre["gate_delay_max_ps"]), 2),
                "before_wire_delay_ps": round(float(ev_pre["wire_delay_ps"]), 2),
                "before_buffer_delay_ps": round(float(ev_pre["buffer_delay_ps"]), 2),
                "before_stage_delay_ps": round(float(ev_pre["stage_delay_max_ps"]), 2),
                "before_leakage_nW": round(float(ev_pre["leakage_nW"]), 4),
                "after_gate_delay_ps": round(float(ev_post["gate_delay_max_ps"]), 2),
                "after_wire_delay_ps": round(float(ev_post["wire_delay_ps"]), 2),
                "after_buffer_delay_ps": round(float(ev_post["buffer_delay_ps"]), 2),
                "after_stage_delay_ps": round(float(ev_post["stage_delay_max_ps"]), 2),
                "after_leakage_nW": round(float(ev_post["leakage_nW"]), 4),
                "delta_delay_ps": round(
                    float(ev_post["stage_delay_max_ps"] - ev_pre["stage_delay_max_ps"]), 2
                ),
            }
        )

    # Exact signoff corner arrival decomposition for Part B arrival race bars
    nom_fac = gate_delay_ps(1.0, 1.0, macro_eff.v_dd_V, macro_eff.device.Vth0_V, 0.0, 0.0, 1.35, macro_eff.device)
    ss_fac = gate_delay_ps(
        1.0,
        1.0,
        macro_eff.v_dd_V,
        macro_eff.device.Vth0_V,
        macro_eff.sigma_vth_mV * 1e-3,
        0.5 * macro_eff.sigma_leff_nm,
        1.35,
        macro_eff.device,
    )
    ff_fac = gate_delay_ps(
        1.0,
        1.0,
        macro_eff.v_dd_V,
        macro_eff.device.Vth0_V,
        -macro_eff.sigma_vth_mV * 1e-3,
        -0.5 * macro_eff.sigma_leff_nm,
        1.35,
        macro_eff.device,
    )
    ss_ratio = ss_fac / nom_fac
    ff_ratio = ff_fac / nom_fac

    path_spec_map = {p.path_id: p for p in macro_eff.paths}
    pre_stage_map = macro_eff.stage_map()
    post_stage_map = post_macro.stage_map()

    def _path_arrival(spec, s_map, is_setup: bool) -> Dict[str, float]:
        dv = macro_eff.sigma_vth_mV if is_setup else -macro_eff.sigma_vth_mV
        dl = 0.5 * macro_eff.sigma_leff_nm if is_setup else -0.5 * macro_eff.sigma_leff_nm
        gate_sum = 0.0
        wire_sum = 0.0
        buf_sum = 0.0
        for sid in spec.stage_ids:
            ev = stage_timing_and_leakage(
                s_map[sid],
                v_dd_V=macro_eff.v_dd_V,
                temperature_K=macro_eff.temperature_K,
                delta_vth_mV=dv,
                delta_leff_nm=dl,
                overflow_override=ov_lookup.get(sid),
                device=macro_eff.device,
            )
            if is_setup:
                gate_sum += ev["gate_delay_max_ps"]
                wire_sum += ev["wire_delay_ps"]
                buf_sum += ev["buffer_delay_ps"]
            else:
                # Match stage_timing_and_leakage d_min scaling (0.80 gate, 0.88 wire)
                gate_sum += 0.80 * ev["gate_delay_max_ps"]
                wire_sum += 0.88 * ev["wire_delay_ps"]
                buf_sum += max(0.0, ev["stage_delay_min_ps"] - 0.80 * ev["gate_delay_max_ps"] - 0.88 * ev["wire_delay_ps"])
        tcq = spec.t_clk_q_max_ps * ss_ratio if is_setup else spec.t_clk_q_min_ps * ff_ratio
        total = tcq + gate_sum + wire_sum + buf_sum
        return {
            "t_clk_q_ps": round(tcq, 2),
            "gate_delay_ps": round(gate_sum, 2),
            "wire_delay_ps": round(wire_sum, 2),
            "buffer_delay_ps": round(buf_sum, 2),
            "total_arrival_ps": round(total, 2),
        }

    # Build unified path comparison table
    post_paths_map = {p["path_id"]: p for p in post_sta["paths"]}
    action_by_stage = {a["stage_id"]: a["action"] for a in qaoa["applied_actions"]}
    path_table = []
    for p_pre in pre_sta["paths"]:
        p_post = post_paths_map[p_pre["path_id"]]
        spec = path_spec_map[p_pre["path_id"]]
        path_fixes = [
            f"{sid}: {action_by_stage[sid]}"
            for sid in p_pre["stage_ids"]
            if sid in action_by_stage and action_by_stage[sid] != "SVT (Unchanged)"
        ]
        check = "Setup" if p_pre["dominant_check"] == "setup" else "Hold"
        is_setup = check == "Setup"
        before_sl = p_pre["setup_slack_ps"] if is_setup else p_pre["hold_slack_ps"]
        after_sl = p_post["setup_slack_ps"] if is_setup else p_post["hold_slack_ps"]
        setup_deadline = round(macro_eff.t_clk_ps + spec.t_skew_ps - spec.t_setup_ps, 2)
        hold_window = round(spec.t_hold_ps + spec.t_skew_ps, 2)
        path_table.append(
            {
                "path_id": p_pre["path_id"],
                "label": p_pre["label"],
                "type": check,
                "stages": p_pre["stage_ids"],
                "t_skew_ps": spec.t_skew_ps,
                "setup_deadline_ps": setup_deadline,
                "hold_window_ps": hold_window,
                "before_arrival": _path_arrival(spec, pre_stage_map, is_setup),
                "after_arrival": _path_arrival(spec, post_stage_map, is_setup),
                "before_slack_ps": before_sl,
                "after_slack_ps": after_sl,
                "delta_slack_ps": round(after_sl - before_sl, 3),
                "applied_fix": ", ".join(path_fixes) if path_fixes else "SVT (No change)",
                "before_status": p_pre["status"],
                "after_status": p_post["status"],
            }
        )

    leak_pre = pre_sta["total_leakage_nW"]
    leak_post = post_sta["total_leakage_nW"]
    leak_delta_nW = round(leak_post - leak_pre, 4)
    leak_delta_pct = round(100.0 * leak_delta_nW / max(leak_pre, 1e-9), 2)

    return {
        "preset_id": macro_eff.preset_id,
        "preset_name": macro_eff.name,
        "t_clk_ps": macro_eff.t_clk_ps,
        "i_leak_limit_nW": macro_eff.i_leak_limit_nW,
        "nominal_traversal_note": grover["nominal_traversal_note"],
        "before": {
            "setup_wns_ps": pre_sta["setup_wns_ps"],
            "setup_tns_ps": pre_sta["setup_tns_ps"],
            "min_setup_slack_ps": pre_sta["min_setup_slack_ps"],
            "hold_wns_ps": pre_sta["hold_wns_ps"],
            "hold_tns_ps": pre_sta["hold_tns_ps"],
            "min_hold_slack_ps": pre_sta["min_hold_slack_ps"],
            "setup_violations": pre_sta["setup_violation_count"],
            "hold_violations": pre_sta["hold_violation_count"],
            "total_leakage_nW": leak_pre,
            "exact_p_fail": pre_est["exact_p_fail"],
            "mlae": pre_est["mlae"],
            "iqae": pre_est["iqae"],
            "monte_carlo": pre_est["monte_carlo"],
            "oracle_resources": pre_est["circuit_resources"],
        },
        "after": {
            "setup_wns_ps": post_sta["setup_wns_ps"],
            "setup_tns_ps": post_sta["setup_tns_ps"],
            "min_setup_slack_ps": post_sta["min_setup_slack_ps"],
            "hold_wns_ps": post_sta["hold_wns_ps"],
            "hold_tns_ps": post_sta["hold_tns_ps"],
            "min_hold_slack_ps": post_sta["min_hold_slack_ps"],
            "setup_violations": post_sta["setup_violation_count"],
            "hold_violations": post_sta["hold_violation_count"],
            "total_leakage_nW": leak_post,
            "leakage_delta_nW": leak_delta_nW,
            "leakage_delta_pct": leak_delta_pct,
            "within_leakage_budget": leak_post <= macro_eff.i_leak_limit_nW,
            "exact_p_fail": post_est["exact_p_fail"],
            "mlae": post_est["mlae"],
            "iqae": post_est["iqae"],
            "monte_carlo": post_est["monte_carlo"],
            "oracle_resources": post_est["circuit_resources"],
        },
        "grover_search": grover,
        "qaoa_optimization": qaoa,
        "stage_details": stage_details,
        "paths": path_table,
    }

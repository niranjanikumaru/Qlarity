"""qaoa_layout.py — Hardware-feasible QAOA solvers for Challenge 1 (Density) and Challenge 2 (Routing Congestion).

Uses modern Qiskit 2.x APIs exclusively:
  - QuantumCircuit, SparsePauliOp
  - StatevectorSampler (or optional IBM Runtime SamplerV2 hook)
  - generate_preset_pass_manager with basis ['rz', 'sx', 'x', 'cx'] & heavy-hex coupling map
  - scipy.optimize.minimize(method='COBYLA') optimizing CVaR (top 25% tail) energy

Uses unbalanced penalization (no slack qubits) to keep problem size strictly within 6-10 qubits.
"""

from __future__ import annotations

import copy
import math
import os
import time
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np
from qiskit import QuantumCircuit
from qiskit.circuit import ParameterVector
from qiskit.primitives import StatevectorSampler
from qiskit.quantum_info import SparsePauliOp
from qiskit.transpiler import CouplingMap
from qiskit.transpiler.preset_passmanagers import generate_preset_pass_manager
from scipy.optimize import minimize

from ..physics.layout_congestion import (
    EdgeKey,
    LayoutBlock,
    MovableCell,
    SignalNet,
    evaluate_layout,
)


# ---------------------------------------------------------------------------
# QUBO <-> Ising conversion & exact evaluation
# ---------------------------------------------------------------------------

def build_qubo_from_linear_constraints(
    linear_costs: Sequence[float],
    constraints: Sequence[Tuple[float, Sequence[float], float, float]],
) -> Tuple[np.ndarray, np.ndarray, float]:
    """Assemble QUBO (L, Q, const) from linear objective + unbalanced quadratic penalties.

    Each constraint entry is (g0, delta_vec, lam1, lam2) representing:
        g(x) = g0 + sum_i delta_vec[i] * x_i
        penalty(x) = lam1 * g(x) + lam2 * g(x)^2
    """
    n = len(linear_costs)
    L = np.array(linear_costs, dtype=float)
    Q = np.zeros((n, n), dtype=float)
    const = 0.0

    for g0, delta, lam1, lam2 in constraints:
        d = np.asarray(delta, dtype=float)
        const += lam1 * g0 + lam2 * (g0 ** 2)
        for i in range(n):
            if d[i] == 0.0:
                continue
            # x_i^2 == x_i folded into linear term
            L[i] += lam1 * d[i] + 2.0 * lam2 * g0 * d[i] + lam2 * (d[i] ** 2)
            for j in range(i + 1, n):
                if d[j] != 0.0:
                    Q[i, j] += 2.0 * lam2 * d[i] * d[j]

    return L, Q, float(const)


def evaluate_qubo(x: Sequence[int], L: np.ndarray, Q: np.ndarray, const: float) -> float:
    """Evaluate exact QUBO energy E(x) = const + sum_i L_i x_i + sum_{i<j} Q_ij x_i x_j."""
    xv = np.asarray(x, dtype=float)
    return float(const + L @ xv + xv @ Q @ xv)


def qubo_to_ising(
    L: np.ndarray,
    Q: np.ndarray,
    const: float = 0.0,
) -> Tuple[SparsePauliOp, float, np.ndarray, Dict[Tuple[int, int], float]]:
    """Map QUBO (x_i in {0, 1}) to Ising SparsePauliOp via x_i = (1 - Z_i) / 2.

    Returns (ising_op, ising_offset, h_vec, J_dict) such that for every bitstring x:
        <x | ising_op | x> + ising_offset == evaluate_qubo(x, L, Q, const)
    where qubit i corresponds to x[i] (Qiskit little-endian ordering).
    """
    n = len(L)
    offset = float(const)
    h = np.zeros(n, dtype=float)
    J: Dict[Tuple[int, int], float] = {}

    for i in range(n):
        offset += 0.5 * L[i]
        h[i] -= 0.5 * L[i]

    for i in range(n):
        for j in range(i + 1, n):
            qij = float(Q[i, j] + Q[j, i])
            if abs(qij) < 1e-12:
                continue
            offset += 0.25 * qij
            h[i] -= 0.25 * qij
            h[j] -= 0.25 * qij
            J[(i, j)] = J.get((i, j), 0.0) + 0.25 * qij

    paulis: List[Tuple[str, float]] = []
    for i in range(n):
        if abs(h[i]) > 1e-12:
            chars = ["I"] * n
            chars[n - 1 - i] = "Z"
            paulis.append(("".join(chars), float(h[i])))
    for (i, j), jij in J.items():
        if abs(jij) > 1e-12:
            chars = ["I"] * n
            chars[n - 1 - i] = "Z"
            chars[n - 1 - j] = "Z"
            paulis.append(("".join(chars), float(jij)))

    if not paulis:
        paulis.append(("I" * n, 0.0))

    ising_op = SparsePauliOp.from_list(paulis).simplify()
    return ising_op, float(offset), h, J


def bitstring_to_bits(bitstring: str, n: int) -> List[int]:
    """Convert Qiskit little-endian measurement bitstring 'b_{n-1}...b_0' to [x_0, ..., x_{n-1}]."""
    clean = bitstring.strip().zfill(n)
    return [int(clean[n - 1 - i]) for i in range(n)]


def bits_to_bitstring(bits: Sequence[int]) -> str:
    """Convert [x_0, ..., x_{n-1}] to Qiskit little-endian string 'b_{n-1}...b_0'."""
    return "".join(str(int(b)) for b in reversed(bits))


# ---------------------------------------------------------------------------
# QAOA circuit builder, transpiler metrics, and CVaR-COBYLA runner
# ---------------------------------------------------------------------------

def build_parameterized_qaoa_ansatz(
    n_qubits: int,
    h: np.ndarray,
    J: Dict[Tuple[int, int], float],
    reps: int,
    measure: bool = True,
) -> QuantumCircuit:
    """Build a parameterized QAOA ansatz for hardware-accurate transpilation resource accounting."""
    gammas = ParameterVector("gamma", reps)
    betas = ParameterVector("beta", reps)
    return build_qaoa_circuit(n_qubits, h, J, gammas, betas, measure=measure)


def build_qaoa_circuit(
    n_qubits: int,
    h: np.ndarray,
    J: Dict[Tuple[int, int], float],
    gammas: Sequence[Any],
    betas: Sequence[Any],
    measure: bool = True,
) -> QuantumCircuit:
    """Build an explicit shallow QAOA ansatz: H -> (RZ/RZZ cost + RX mixer) * reps."""
    qc = QuantumCircuit(n_qubits)
    qc.h(range(n_qubits))
    for gamma, beta in zip(gammas, betas):
        for i in range(n_qubits):
            if abs(h[i]) > 1e-12:
                qc.rz(2.0 * gamma * float(h[i]), i)
        for (i, j), jij in J.items():
            if abs(jij) > 1e-12:
                qc.rzz(2.0 * gamma * float(jij), i, j)
        for i in range(n_qubits):
            qc.rx(2.0 * beta, i)
    if measure:
        qc.measure_all()
    return qc


def _heavy_hex_like_coupling_map(n_qubits: int) -> CouplingMap:
    """Return a generic heavy-hex-style hardware coupling map covering n_qubits."""
    # Distance-3 heavy-hex has 19 qubits and captures realistic IBM-style 2-3 degree connectivity.
    hh = CouplingMap.from_heavy_hex(3)
    if n_qubits <= hh.size():
        # Induce connected subgraph over first n_qubits in BFS order
        adj = {q: list(hh.neighbors(q)) for q in range(hh.size())}
        order: List[int] = [0]
        seen = {0}
        idx = 0
        while idx < len(order) and len(order) < n_qubits:
            cur = order[idx]
            idx += 1
            for nb in sorted(adj[cur]):
                if nb not in seen:
                    seen.add(nb)
                    order.append(nb)
                    if len(order) == n_qubits:
                        break
        remap = {orig: new for new, orig in enumerate(order)}
        edges = [
            (remap[u], remap[v])
            for u, v in hh.get_edges()
            if u in remap and v in remap
        ]
        if edges:
            return CouplingMap(edges)
    return CouplingMap.from_line(n_qubits)


def measure_circuit_resources(qc: QuantumCircuit, reps: int, shots: int, backend_mode: str) -> Dict[str, Any]:
    """Transpile QAOA circuit to ['rz', 'sx', 'x', 'cx'] on a heavy-hex coupling map and extract metrics."""
    n_qubits = qc.num_qubits
    cmap = _heavy_hex_like_coupling_map(n_qubits)
    pm = generate_preset_pass_manager(
        optimization_level=1,
        basis_gates=["rz", "sx", "x", "cx"],
        coupling_map=cmap,
        seed_transpiler=42,
    )
    tqc = pm.run(qc)
    ops = tqc.count_ops()
    cx_count = int(ops.get("cx", 0))
    return {
        "num_qubits": int(n_qubits),
        "qaoa_reps": int(reps),
        "two_qubit_gate_count": cx_count,
        "transpiled_depth": int(tqc.depth()),
        "total_transpiled_gates": int(sum(int(v) for v in ops.values())),
        "basis_gates": ["rz", "sx", "x", "cx"],
        "coupling_topology": "heavy_hex_subgraph",
        "shots": int(shots),
        "backend_mode": backend_mode,
    }


def _resolve_sampler(backend_mode: str, shots: int, seed: int) -> Tuple[Any, str]:
    """Return (sampler, resolved_backend_label). Supports simulator + clean IBM Runtime hook."""
    if backend_mode == "ibm_runtime":
        token = os.environ.get("IBM_QUANTUM_TOKEN") or os.environ.get("QISKIT_IBM_TOKEN")
        if token:
            try:
                from qiskit_ibm_runtime import QiskitRuntimeService, SamplerV2  # type: ignore

                service = QiskitRuntimeService(token=token)
                backend = service.least_busy(operational=True, simulator=False, min_num_qubits=10)
                return SamplerV2(mode=backend), f"ibm_runtime:{backend.name}"
            except Exception:
                # Fall back cleanly to local StatevectorSampler if runtime unavailable
                pass
    return StatevectorSampler(default_shots=shots, seed=seed), "qiskit_statevector_sampler"


def _cvar_from_counts(
    counts: Dict[str, int],
    n_qubits: int,
    L: np.ndarray,
    Q: np.ndarray,
    const: float,
    alpha: float,
) -> Tuple[float, List[int], float]:
    """Compute CVaR (top alpha tail) expectation value and best sampled bitstring from counts."""
    samples: List[Tuple[float, int, str]] = []
    total_shots = 0
    for bitstr, cnt in counts.items():
        bits = bitstring_to_bits(bitstr, n_qubits)
        energy = evaluate_qubo(bits, L, Q, const)
        samples.append((energy, int(cnt), bitstr))
        total_shots += int(cnt)

    samples.sort(key=lambda item: item[0])
    best_energy, _, best_bitstr = samples[0]
    best_bits = bitstring_to_bits(best_bitstr, n_qubits)

    cutoff = max(1, int(math.ceil(alpha * max(total_shots, 1))))
    accum = 0.0
    taken = 0
    for energy, cnt, _ in samples:
        take = min(cnt, cutoff - taken)
        accum += energy * take
        taken += take
        if taken >= cutoff:
            break
    cvar_energy = accum / max(taken, 1)
    return float(cvar_energy), best_bits, float(best_energy)


def _solve_qubo_exact_and_greedy(
    L: np.ndarray,
    Q: np.ndarray,
    const: float,
) -> Dict[str, Any]:
    """Run Exact Brute-Force (2^n <= 1024) and Greedy baseline on the identical QUBO."""
    n = len(L)
    best_e = float("inf")
    worst_e = float("-inf")
    best_bits: List[int] = [0] * n

    for mask in range(1 << n):
        bits = [(mask >> i) & 1 for i in range(n)]
        e = evaluate_qubo(bits, L, Q, const)
        if e < best_e:
            best_e = e
            best_bits = bits
        if e > worst_e:
            worst_e = e

    # Classical Greedy: start from all-zeros, iteratively flip bit giving largest QUBO drop
    greedy_bits = [0] * n
    greedy_e = evaluate_qubo(greedy_bits, L, Q, const)
    improved = True
    while improved:
        improved = False
        best_step_e = greedy_e
        best_idx = -1
        for i in range(n):
            cand = list(greedy_bits)
            cand[i] = 1 - cand[i]
            ce = evaluate_qubo(cand, L, Q, const)
            if ce < best_step_e - 1e-12:
                best_step_e = ce
                best_idx = i
        if best_idx >= 0:
            greedy_bits[best_idx] = 1 - greedy_bits[best_idx]
            greedy_e = best_step_e
            improved = True

    return {
        "optimal_bits": best_bits,
        "optimal_energy": float(best_e),
        "worst_energy": float(worst_e),
        "greedy_bits": greedy_bits,
        "greedy_energy": float(greedy_e),
    }


def _run_qaoa_cvar_cobyla(
    n_qubits: int,
    L: np.ndarray,
    Q: np.ndarray,
    const: float,
    reps: int = 1,
    shots: int = 1024,
    seed: int = 42,
    maxiter: int = 32,
    cvar_alpha: float = 0.25,
    backend_mode: str = "simulator",
) -> Dict[str, Any]:
    """Run CVaR-COBYLA QAOA on a 6-10 qubit QUBO and benchmark against exact/greedy baselines."""
    t0 = time.perf_counter()
    ising_op, ising_offset, h, J = qubo_to_ising(L, Q, const)
    sampler, resolved_backend = _resolve_sampler(backend_mode, shots, seed)

    rng = np.random.default_rng(seed)
    init_gammas = np.linspace(0.35, 0.75, reps) + rng.uniform(-0.05, 0.05, size=reps)
    init_betas = np.linspace(0.55, 0.25, reps) + rng.uniform(-0.05, 0.05, size=reps)
    x0 = np.concatenate([init_gammas, init_betas])

    history: List[Dict[str, float]] = []
    best_seen: Dict[str, Any] = {"energy": float("inf"), "bits": [0] * n_qubits, "theta": x0.copy()}

    def objective(theta: np.ndarray) -> float:
        gammas = theta[:reps]
        betas = theta[reps:]
        qc = build_qaoa_circuit(n_qubits, h, J, [float(g) for g in gammas], [float(b) for b in betas], measure=True)
        res = sampler.run([qc], shots=shots).result()
        counts = res[0].data.meas.get_counts()
        cvar_e, sample_best_bits, sample_best_e = _cvar_from_counts(
            counts, n_qubits, L, Q, const, cvar_alpha
        )
        if sample_best_e < best_seen["energy"]:
            best_seen["energy"] = sample_best_e
            best_seen["bits"] = sample_best_bits
            best_seen["theta"] = np.array(theta, dtype=float)
        history.append(
            {
                "iteration": len(history) + 1,
                "cvar_energy": round(float(cvar_e), 4),
                "best_energy": round(float(best_seen["energy"]), 4),
            }
        )
        return cvar_e

    minimize(
        objective,
        x0=x0,
        method="COBYLA",
        options={"maxiter": maxiter, "rhobeg": 0.25},
    )

    best_theta = best_seen["theta"]
    final_qc = build_qaoa_circuit(
        n_qubits,
        h,
        J,
        [float(g) for g in best_theta[:reps]],
        [float(b) for b in best_theta[reps:]],
        measure=True,
    )
    final_res = sampler.run([final_qc], shots=shots).result()
    final_counts = final_res[0].data.meas.get_counts()
    _, final_best_bits, final_best_e = _cvar_from_counts(
        final_counts, n_qubits, L, Q, const, cvar_alpha
    )
    if final_best_e < best_seen["energy"]:
        best_seen["energy"] = final_best_e
        best_seen["bits"] = final_best_bits

    baselines = _solve_qubo_exact_and_greedy(L, Q, const)
    denom = baselines["worst_energy"] - baselines["optimal_energy"]
    if denom > 1e-9:
        qaoa_ratio = (baselines["worst_energy"] - best_seen["energy"]) / denom
        greedy_ratio = (baselines["worst_energy"] - baselines["greedy_energy"]) / denom
    else:
        qaoa_ratio = 1.0
        greedy_ratio = 1.0

    # Transpile the parameterized ansatz so hardware gate count & depth accurately reflect QAOA structure
    ansatz_qc = build_parameterized_qaoa_ansatz(n_qubits, h, J, reps=reps, measure=True)
    resources = measure_circuit_resources(ansatz_qc, reps=reps, shots=shots, backend_mode=resolved_backend)
    elapsed_s = round(time.perf_counter() - t0, 4)

    # Top sampled states for transparency
    top_counts = sorted(final_counts.items(), key=lambda kv: -kv[1])[:5]

    return {
        "best_bits": best_seen["bits"],
        "qaoa_energy": round(float(best_seen["energy"]), 6),
        "greedy_bits": baselines["greedy_bits"],
        "greedy_energy": round(float(baselines["greedy_energy"]), 6),
        "optimal_bits": baselines["optimal_bits"],
        "optimal_energy": round(float(baselines["optimal_energy"]), 6),
        "worst_energy": round(float(baselines["worst_energy"]), 6),
        "approximation_ratio": round(float(max(0.0, min(1.0, qaoa_ratio))), 4),
        "greedy_approximation_ratio": round(float(max(0.0, min(1.0, greedy_ratio))), 4),
        "cvar_alpha": cvar_alpha,
        "optimizer": "COBYLA",
        "elapsed_s": elapsed_s,
        "ising_terms": len(ising_op),
        "ising_offset": round(float(ising_offset), 6),
        "convergence_history": history,
        "top_samples": [
            {"bitstring": b, "shots": int(c), "probability": round(c / shots, 4)}
            for b, c in top_counts
        ],
        "circuit_resources": resources,
        "ising_op": ising_op,
    }


# ---------------------------------------------------------------------------
# Challenge 1: Quantum Density Cell-Spreading QUBO
# ---------------------------------------------------------------------------

def _select_density_candidates(block: LayoutBlock, min_k: int = 6, max_k: int = 10) -> List[MovableCell]:
    """Select K highest-impact movable cells (6 <= K <= 10) round-robin from the most overloaded tiles."""
    # Group cells by tile, sorted by largest area first within each tile
    by_tile: Dict[Tuple[int, int], List[MovableCell]] = {}
    for c in block.cells:
        by_tile.setdefault((c.tile_row, c.tile_col), []).append(c)
    for rc in by_tile:
        by_tile[rc].sort(key=lambda c: (-c.area_um2, c.cell_id))

    # Prioritize overloaded tiles (U_b > target_util) first, round-robin within them
    overloaded_order = sorted(
        [rc for rc in by_tile if block.tiles[rc].utilization > block.target_util],
        key=lambda rc: (-block.tiles[rc].utilization, rc),
    )
    remaining_order = sorted(
        [rc for rc in by_tile if block.tiles[rc].utilization <= block.target_util],
        key=lambda rc: (-block.tiles[rc].utilization, rc),
    )

    k_target = min(max_k, max(min_k, min(8, len(block.cells))))
    selected: List[MovableCell] = []
    for order in (overloaded_order, remaining_order):
        depth = 0
        while len(selected) < k_target and order:
            added_any = False
            for rc in order:
                bucket = by_tile[rc]
                if depth < len(bucket):
                    selected.append(bucket[depth])
                    added_any = True
                    if len(selected) >= k_target:
                        break
            if not added_any:
                break
            depth += 1

    return selected


def build_density_qubo(
    block: LayoutBlock,
    candidates: Sequence[MovableCell],
    lam1: float = 5.0,
    lam2: float = 42.0,
) -> Tuple[np.ndarray, np.ndarray, float, List[Tuple[int, int]]]:
    """Formulate Challenge 1 Density QUBO with unbalanced penalization (0 slack qubits)."""
    k = len(candidates)
    linear_costs = [round(c.move_wl_penalty_um / 250.0, 6) for c in candidates]

    # Identify active tiles (initially overloaded or receiving candidate moves)
    active_tile_keys = sorted(
        {
            (c.tile_row, c.tile_col)
            for c in candidates
        }
        | {
            (c.candidate_tile_row, c.candidate_tile_col)
            for c in candidates
        }
        | {
            rc
            for rc, t in block.tiles.items()
            if t.utilization > block.target_util
        }
    )

    constraints: List[Tuple[float, Sequence[float], float, float]] = []
    for rc in active_tile_keys:
        t = block.tiles[rc]
        delta = np.zeros(k, dtype=float)
        for i, c in enumerate(candidates):
            if (c.tile_row, c.tile_col) == rc:
                delta[i] -= c.area_um2 / t.a_max_um2
            if (c.candidate_tile_row, c.candidate_tile_col) == rc:
                delta[i] += c.area_um2 / t.a_max_um2
        g0 = t.utilization - block.target_util
        # Only penalize tiles that start overloaded or could approach target_util
        max_possible_u = t.utilization + float(np.sum(np.maximum(delta, 0.0)))
        if g0 > 0.0 or max_possible_u > block.target_util - 0.04:
            constraints.append((g0, delta, lam1, lam2))

    L, Q, const = build_qubo_from_linear_constraints(linear_costs, constraints)
    return L, Q, const, active_tile_keys


def solve_density_qaoa(
    block: LayoutBlock,
    reps: int = 1,
    shots: int = 1024,
    seed: int = 42,
    maxiter: int = 32,
    cvar_alpha: float = 0.25,
    backend_mode: str = "simulator",
) -> Tuple[LayoutBlock, Dict[str, Any]]:
    """Run Challenge 1 Quantum Density Cell-Spreading QAOA and apply resulting cell moves."""
    work_block = copy.deepcopy(block)
    before_snap = evaluate_layout(work_block)
    candidates = _select_density_candidates(work_block, min_k=6, max_k=10)
    L, Q, const, active_tiles = build_density_qubo(work_block, candidates)

    qaoa_res = _run_qaoa_cvar_cobyla(
        n_qubits=len(candidates),
        L=L,
        Q=Q,
        const=const,
        reps=reps,
        shots=shots,
        seed=seed,
        maxiter=maxiter,
        cvar_alpha=cvar_alpha,
        backend_mode=backend_mode,
    )

    best_bits: List[int] = qaoa_res["best_bits"]
    cell_moves: Dict[str, Tuple[int, int]] = {}
    moved_cells_detail: List[Dict[str, Any]] = []
    wl_delta = 0.0
    for bit, c_obj in zip(best_bits, candidates):
        if bit == 1:
            cell_moves[c_obj.cell_id] = (c_obj.candidate_tile_row, c_obj.candidate_tile_col)
            wl_delta += c_obj.move_wl_penalty_um
            moved_cells_detail.append(
                {
                    "cell_id": c_obj.cell_id,
                    "area_um2": c_obj.area_um2,
                    "from_tile": [c_obj.tile_row, c_obj.tile_col],
                    "to_tile": [c_obj.candidate_tile_row, c_obj.candidate_tile_col],
                    "move_wl_penalty_um": c_obj.move_wl_penalty_um,
                }
            )

    after_snap = evaluate_layout(work_block, cell_moves=cell_moves)

    # Evaluate Greedy & Exact baseline physical metrics for honest comparison
    def _eval_bits_metrics(bits: Sequence[int]) -> Dict[str, float]:
        tmp = copy.deepcopy(block)
        mv = {
            c.cell_id: (c.candidate_tile_row, c.candidate_tile_col)
            for b, c in zip(bits, candidates)
            if b == 1
        }
        snap = evaluate_layout(tmp, cell_moves=mv)
        return {
            "peak_utilization": snap["metrics"]["peak_utilization"],
            "total_density_overflow": snap["metrics"]["total_density_overflow"],
            "moved_count": len(mv),
        }

    greedy_phys = _eval_bits_metrics(qaoa_res["greedy_bits"])
    exact_phys = _eval_bits_metrics(qaoa_res["optimal_bits"])

    peak_before = float(before_snap["metrics"]["peak_utilization"])
    peak_after = float(after_snap["metrics"]["peak_utilization"])
    peak_red_pct = ((peak_before - peak_after) / peak_before * 100.0) if peak_before > 0 else 0.0

    ov_before = float(before_snap["metrics"]["total_density_overflow"])
    ov_after = float(after_snap["metrics"]["total_density_overflow"])
    ov_cleared_pct = ((ov_before - ov_after) / ov_before * 100.0) if ov_before > 0 else 0.0

    # Remove non-JSON SparsePauliOp before returning API payload
    qaoa_public = {k: v for k, v in qaoa_res.items() if k != "ising_op"}

    solver_report = {
        "challenge": "Challenge 1: Quantum Density Cell-Spreading QAOA",
        "num_candidate_cells": len(candidates),
        "active_constrained_tiles": [list(rc) for rc in active_tiles],
        "moved_cell_count": len(moved_cells_detail),
        "moved_cells": moved_cells_detail,
        "displacement_wl_penalty_um": round(wl_delta, 2),
        "peak_utilization_before": peak_before,
        "peak_utilization_after": peak_after,
        "peak_density_reduction_pct": round(peak_red_pct, 2),
        "density_overflow_before": ov_before,
        "density_overflow_after": ov_after,
        "density_overflow_cleared_pct": round(ov_cleared_pct, 2),
        "baselines": {
            "greedy": greedy_phys,
            "exact_brute_force": exact_phys,
        },
        **qaoa_public,
    }
    return work_block, solver_report


# ---------------------------------------------------------------------------
# Challenge 2: Quantum Routing Congestion Protocol
# ---------------------------------------------------------------------------

def _select_routing_nets(block: LayoutBlock, min_n: int = 6, max_n: int = 10) -> Tuple[List[SignalNet], List[EdgeKey]]:
    """Step 1 & 2: Detect congested edges (D_e > C_e) and isolate top N nets (6 <= N <= 10)."""
    congested_edges = sorted(
        [ek for ek, e in block.edges.items() if e.overflow_tracks > 0.0]
    )

    def net_priority(n_obj: SignalNet) -> Tuple[float, float, str]:
        ov_hits = sum(
            block.edges[ek].overflow_tracks
            for ek in n_obj.route0_edges
            if ek in block.edges and block.edges[ek].overflow_tracks > 0.0
        )
        max_ratio = max(
            (block.edges[ek].congestion_ratio for ek in n_obj.route0_edges if ek in block.edges),
            default=0.0,
        )
        return (-ov_hits, -max_ratio * n_obj.track_weight, n_obj.net_id)

    ranked = sorted(block.nets, key=net_priority)
    n_sel = min(max_n, max(min_n, min(8, len(ranked))))
    return ranked[:n_sel], congested_edges


def build_routing_qubo(
    block: LayoutBlock,
    selected_nets: Sequence[SignalNet],
    lam1: float = 4.0,
    lam2: float = 24.0,
) -> Tuple[np.ndarray, np.ndarray, float, List[EdgeKey]]:
    """Step 3: Formulate unbalanced penalization QUBO over Route 0 (L) vs Route 1 (Z) choices."""
    n = len(selected_nets)
    selected_ids = {net.net_id for net in selected_nets}

    # Wirelength / detour objective per net (normalized)
    detour_costs = [round(net.detour_cost_um / 220.0, 6) for net in selected_nets]

    # Fixed demand on every edge from background + unselected nets
    fixed_demand: Dict[EdgeKey, float] = {
        ek: e.fixed_demand_tracks for ek, e in block.edges.items()
    }
    for net in block.nets:
        if net.net_id not in selected_ids:
            active = net.route1_edges if net.selected_route == 1 else net.route0_edges
            for ek in active:
                if ek in fixed_demand:
                    fixed_demand[ek] += net.track_weight

    # Active edges: touched by at least one candidate net's Route 0 or Route 1
    candidate_edges = sorted(
        {
            ek
            for net in selected_nets
            for ek in (*net.route0_edges, *net.route1_edges)
            if ek in block.edges
        }
    )

    constraints: List[Tuple[float, Sequence[float], float, float]] = []
    constrained_edges: List[EdgeKey] = []
    for ek in candidate_edges:
        cap = max(block.edges[ek].capacity_tracks, 1e-6)
        base_d = fixed_demand[ek]
        delta = np.zeros(n, dtype=float)
        for idx, net in enumerate(selected_nets):
            a0 = 1.0 if ek in net.route0_edges else 0.0
            a1 = 1.0 if ek in net.route1_edges else 0.0
            base_d += net.track_weight * a0
            delta[idx] += (net.track_weight * (a1 - a0)) / cap
        g0 = (base_d - cap) / cap
        max_possible_g = g0 + float(np.sum(np.maximum(delta, 0.0)))
        # Include edges that are congested initially or could approach/exceed capacity on detour
        if g0 > 0.0 or max_possible_g > -0.05:
            constraints.append((g0, delta, lam1, lam2))
            constrained_edges.append(ek)

    L, Q, const = build_qubo_from_linear_constraints(detour_costs, constraints)
    return L, Q, const, constrained_edges


def solve_routing_congestion_qaoa(
    block: LayoutBlock,
    reps: int = 1,
    shots: int = 1024,
    seed: int = 42,
    maxiter: int = 32,
    cvar_alpha: float = 0.25,
    backend_mode: str = "simulator",
) -> Tuple[LayoutBlock, Dict[str, Any]]:
    """Execute the 4-step Quantum Routing Congestion Protocol on the provided layout block."""
    work_block = copy.deepcopy(block)
    before_snap = evaluate_layout(work_block)

    # Step 1 & 2: Detect congested edges and isolate top N nets
    selected_nets, congested_edges = _select_routing_nets(work_block, min_n=6, max_n=10)

    # Step 3: Build unbalanced penalization QUBO and map to Ising
    L, Q, const, constrained_edges = build_routing_qubo(work_block, selected_nets)

    # Step 4: Solve via QAOA (CVaR-COBYLA) and verify post-reroute overflow
    qaoa_res = _run_qaoa_cvar_cobyla(
        n_qubits=len(selected_nets),
        L=L,
        Q=Q,
        const=const,
        reps=reps,
        shots=shots,
        seed=seed + 17,
        maxiter=maxiter,
        cvar_alpha=cvar_alpha,
        backend_mode=backend_mode,
    )

    best_bits: List[int] = qaoa_res["best_bits"]
    net_routes: Dict[str, int] = {}
    rerouted_nets: List[Dict[str, Any]] = []
    for bit, net in zip(best_bits, selected_nets):
        net_routes[net.net_id] = int(bit)
        if bit == 1:
            rerouted_nets.append(
                {
                    "net_id": net.net_id,
                    "source": list(net.source),
                    "sink": list(net.sink),
                    "track_weight": net.track_weight,
                    "route0_wl_um": net.route0_wl_um,
                    "route1_wl_um": net.route1_wl_um,
                    "detour_wl_um": round(net.route1_wl_um - net.route0_wl_um, 2),
                }
            )

    after_snap = evaluate_layout(work_block, net_routes=net_routes)

    def _eval_route_bits(bits: Sequence[int]) -> Dict[str, float]:
        tmp = copy.deepcopy(block)
        routes = {net.net_id: int(b) for b, net in zip(bits, selected_nets)}
        snap = evaluate_layout(tmp, net_routes=routes)
        return {
            "total_routing_overflow_tracks": snap["metrics"]["total_routing_overflow_tracks"],
            "peak_edge_congestion_ratio": snap["metrics"]["peak_edge_congestion_ratio"],
            "total_wirelength_um": snap["metrics"]["total_wirelength_um"],
            "rerouted_count": sum(1 for b in bits if b == 1),
        }

    greedy_phys = _eval_route_bits(qaoa_res["greedy_bits"])
    exact_phys = _eval_route_bits(qaoa_res["optimal_bits"])

    ov_before = float(before_snap["metrics"]["total_routing_overflow_tracks"])
    ov_after = float(after_snap["metrics"]["total_routing_overflow_tracks"])
    ov_cleared_pct = ((ov_before - ov_after) / ov_before * 100.0) if ov_before > 0 else 0.0

    wl_before = float(before_snap["metrics"]["total_wirelength_um"])
    wl_after = float(after_snap["metrics"]["total_wirelength_um"])
    wl_delta_pct = ((wl_after - wl_before) / wl_before * 100.0) if wl_before > 0 else 0.0

    protocol_trace = [
        {
            "step": 1,
            "title": "Detect Congested Edges",
            "detail": (
                f"Scanned {len(work_block.edges)} tile boundaries; detected "
                f"{len(congested_edges)} congested edges (D_e > C_e) totaling {ov_before:.1f} overflow tracks."
            ),
        },
        {
            "step": 2,
            "title": "Isolate Top Nets & Generate L/Z Routes",
            "detail": (
                f"Isolated top {len(selected_nets)} crossing nets "
                f"({', '.join(n.net_id for n in selected_nets)}) and generated Route 0 (L-route) vs Route 1 (Z-detour)."
            ),
        },
        {
            "step": 3,
            "title": "Unbalanced Penalization QUBO -> QAOA",
            "detail": (
                f"Encoded {len(selected_nets)} qubits across {len(constrained_edges)} active edge constraints "
                f"({qaoa_res['ising_terms']} Pauli terms) with zero slack ancillas; optimized CVaR top-25% via COBYLA."
            ),
        },
        {
            "step": 4,
            "title": "Verify Post-Reroute Overflow & Delay Export",
            "detail": (
                f"Rerouted {len(rerouted_nets)}/{len(selected_nets)} nets to outer Z-detours; "
                f"overflow reduced {ov_before:.1f} -> {ov_after:.1f} tracks ({ov_cleared_pct:.1f}% cleared), "
                f"mean delay multiplier {before_snap['metrics']['mean_congestion_delay_multiplier']:.3f}x -> "
                f"{after_snap['metrics']['mean_congestion_delay_multiplier']:.3f}x."
            ),
        },
    ]

    qaoa_public = {k: v for k, v in qaoa_res.items() if k != "ising_op"}

    solver_report = {
        "challenge": "Challenge 2: Quantum Routing Congestion Protocol",
        "num_candidate_nets": len(selected_nets),
        "candidate_net_ids": [n.net_id for n in selected_nets],
        "congested_edges_detected": [
            {"edge_id": work_block.edges[ek].edge_id, "u": list(ek[0]), "v": list(ek[1])}
            for ek in congested_edges
        ],
        "rerouted_net_count": len(rerouted_nets),
        "rerouted_nets": rerouted_nets,
        "overflow_before_tracks": ov_before,
        "overflow_after_tracks": ov_after,
        "overflow_cleared_pct": round(ov_cleared_pct, 2),
        "wirelength_before_um": wl_before,
        "wirelength_after_um": wl_after,
        "wirelength_delta_pct": round(wl_delta_pct, 2),
        "protocol_trace": protocol_trace,
        "baselines": {
            "greedy": greedy_phys,
            "exact_brute_force": exact_phys,
        },
        **qaoa_public,
    }
    return work_block, solver_report

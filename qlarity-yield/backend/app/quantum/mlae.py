"""
mlae.py — Maximum Likelihood Amplitude Estimation (MLAE) wrapper, resource accounting,
and comparison utilities.

Implements MLAE (Suzuki et al., Quantum Information Processing 2020) via Qiskit's
MaximumLikelihoodAmplitudeEstimation alongside IQAE for quantum yield estimation.

This module:
    1. Wraps the verified A circuit into an EstimationProblem.
    2. Selects an exponential Grover evaluation schedule [0, 1, 2, ..., 2^(m-1)]
       using the Fisher-information precision target (or accepts an explicit schedule).
    3. Runs MaximumLikelihoodAmplitudeEstimation using StatevectorSampler.
    4. Computes confidence intervals via Fisher information or likelihood ratio,
       with automatic fallback to likelihood ratio at boundary estimates (p=0 or p=1).
    5. Records full resource accounting and OpenQASM 3.0 circuit artifacts.
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple, Union

import numpy as np
from qiskit import qasm3, transpile
from qiskit.primitives import StatevectorSampler
from qiskit_algorithms import (
    EstimationProblem,
    MaximumLikelihoodAmplitudeEstimation,
    MaximumLikelihoodAmplitudeEstimationResult,
)
from scipy.stats import norm

from ..physics.discretize import QuantisedScoreModel
from ..physics.variations import JointDistribution
from .oracle import OracleResult, build_oracle, validate_grover_power_identity


# ---------------------------------------------------------------------------
# Schedule selection helper
# ---------------------------------------------------------------------------

def choose_mlae_schedule(
    epsilon_target: float,
    alpha: float = 0.05,
    default_shots: int = 1024,
    min_m: int = 3,
    max_m: int = 7,
) -> List[int]:
    """Choose an exponential Grover power schedule [0, 1, 2, ..., 2^(m-1)] for MLAE.

    Uses Qiskit's theoretical Fisher information worst-case half-width
    at p = 0.5:
        hw_max = 0.5 * z_{1-alpha/2} / sqrt(shots * sum_k (2k + 1)^2)
    and selects the smallest m in [min_m, max_m] satisfying hw_max <= epsilon_target.

    Following Suzuki et al. (Quantum Information Processing, 2020), using
    ``min_m = 3`` ([0, 1, 2, 4]) exploits Heisenberg-scaling Fisher information
    growth ``sum_k (2k+1)^2`` rather than spending extra shots at low Grover depth.
    """
    z = float(norm.ppf(1.0 - alpha / 2.0))
    for m in range(min_m, max_m + 1):
        schedule = [0] + [2**j for j in range(m)]
        denom = default_shots * sum((2 * k + 1) ** 2 for k in schedule)
        hw_max = 0.5 * z / math.sqrt(max(denom, 1))
        if hw_max <= epsilon_target:
            return schedule
    return [0] + [2**j for j in range(max_m)]


# ---------------------------------------------------------------------------
# Result dataclass
# ---------------------------------------------------------------------------

@dataclass
class MLAERunResult:
    """Complete result from one MLAE run."""

    p_fail_estimate: float
    yield_estimate: float
    p_fail_ci_lower: float
    p_fail_ci_upper: float
    yield_ci_lower: float
    yield_ci_upper: float
    amplitude_estimate: float
    amplitude_ci: Tuple[float, float]
    theta_estimate: float
    fisher_information: Optional[float]
    evaluation_schedule: List[int]
    epsilon_target: float
    alpha: float
    confint_method: str
    powers: List[int]
    shots_per_circuit: List[int]
    good_counts: List[float]
    num_oracle_queries: int
    NA_our_count: int
    n_total_qubits: int
    circuit_depth_raw: int
    n_acc_qubits: int
    elapsed_s: float
    seed: int
    backend: str
    exact_p_fail: Optional[float] = None
    error_vs_exact: Optional[float] = None
    interval_contains_exact: Optional[bool] = None
    grover_power_notes: List[str] = field(default_factory=list)
    executed_rounds: List[dict] = field(default_factory=list)
    resources: dict = field(default_factory=dict)
    circuits: dict = field(default_factory=dict)

    def summary(self) -> str:
        ci_pct = int(round((1.0 - self.alpha) * 100))
        return (
            f"[MLAE] "
            f"p_fail={self.p_fail_estimate:.4e}  "
            f"{ci_pct}%CI=[{self.p_fail_ci_lower:.4e}, {self.p_fail_ci_upper:.4e}]  "
            f"yield={self.yield_estimate:.6f}  "
            f"NA={self.NA_our_count}  "
            f"qubits={self.n_total_qubits}  "
            f"t={self.elapsed_s:.2f}s"
        )


# ---------------------------------------------------------------------------
# Core runner
# ---------------------------------------------------------------------------

def run_mlae(
    oracle_result: OracleResult,
    evaluation_schedule: Optional[Union[List[int], int]] = None,
    epsilon_target: float = 0.02,
    alpha: float = 0.05,
    default_shots: int = 1024,
    seed: int = 42,
    confint_method: str = "fisher",
    exact_p_fail: Optional[float] = None,
    run_grover_validation: bool = False,
    grover_max_k: int = 3,
) -> MLAERunResult:
    """Run Maximum Likelihood Amplitude Estimation on the verified oracle."""
    A = oracle_result.A_circuit
    obj_qubit = oracle_result.objective_qubit

    grover_notes: List[str] = []
    if run_grover_validation and exact_p_fail is not None:
        grover_notes = validate_grover_power_identity(
            oracle_result, exact_p_fail, max_k=grover_max_k
        )

    if evaluation_schedule is None:
        # Per Suzuki et al. (2020), capping per-circuit shots at <=128 and investing
        # the budget into deeper Grover powers (min_m=3 -> [0, 1, 2, 4]) increases
        # Fisher information ~66% for the same oracle-query budget (O(1/eps) scaling).
        effective_shots = min(default_shots, 128)
        schedule = choose_mlae_schedule(
            epsilon_target=epsilon_target, alpha=alpha, default_shots=effective_shots
        )
    elif isinstance(evaluation_schedule, int):
        if evaluation_schedule < 0:
            raise ValueError("evaluation_schedule cannot be negative")
        effective_shots = default_shots
        schedule = [0] + [2**j for j in range(evaluation_schedule)]
    else:
        effective_shots = default_shots
        schedule = [int(k) for k in evaluation_schedule]
        if not schedule or any(k < 0 for k in schedule):
            raise ValueError("evaluation_schedule must be non-empty with non-negative powers")

    captured = []

    class RecordingSampler(StatevectorSampler):
        def run(self, pubs, *, shots=None):
            pubs = list(pubs)
            job = super().run(pubs, shots=shots)
            measured = job.result()
            for pub, item in zip(pubs, measured):
                circuit = pub if hasattr(pub, "num_qubits") else pub[0]
                counts = next(iter(item.data.values())).get_counts()
                captured.append((circuit, counts))

            class Completed:
                def result(self):
                    return measured

            return Completed()

    sampler = RecordingSampler(default_shots=effective_shots, seed=np.random.default_rng(seed))

    problem = EstimationProblem(
        state_preparation=A,
        objective_qubits=[obj_qubit],
    )

    mlae = MaximumLikelihoodAmplitudeEstimation(
        evaluation_schedule=schedule,
        sampler=sampler,
    )

    t0 = time.perf_counter()
    result: MaximumLikelihoodAmplitudeEstimationResult = mlae.estimate(problem)
    elapsed = time.perf_counter() - t0

    p_fail_est = float(np.clip(float(result.estimation), 0.0, 1.0))
    theta_est = float(result.theta) if result.theta is not None and math.isfinite(float(result.theta)) else 0.0

    fi_raw = float(result.fisher_information) if result.fisher_information is not None else float("nan")
    fisher_info: Optional[float] = fi_raw if math.isfinite(fi_raw) else None

    confint_used = confint_method
    ci: Optional[Tuple[float, float]] = None
    try:
        ci_raw = mlae.compute_confidence_interval(result, alpha=alpha, kind=confint_method)
        ci = (float(ci_raw[0]), float(ci_raw[1]))
    except Exception:
        ci = None

    needs_lr_fallback = (
        ci is None
        or not (math.isfinite(ci[0]) and math.isfinite(ci[1]))
        or ci[1] <= ci[0]
        or (
            confint_method in ("fisher", "fi", "observed_fisher", "oi")
            and (p_fail_est <= 1e-12 or p_fail_est >= 1.0 - 1e-12 or fisher_info is None)
        )
    )
    if needs_lr_fallback:
        try:
            ci_lr = mlae.compute_confidence_interval(result, alpha=alpha, kind="likelihood_ratio")
            if math.isfinite(ci_lr[0]) and math.isfinite(ci_lr[1]):
                ci = (float(ci_lr[0]), float(ci_lr[1]))
                confint_used = "likelihood_ratio"
        except Exception:
            pass

    if ci is None or not (math.isfinite(ci[0]) and math.isfinite(ci[1])):
        ci = (0.0, 1.0)

    p_ci_lo = float(np.clip(ci[0], 0.0, 1.0))
    p_ci_hi = float(np.clip(ci[1], 0.0, 1.0))
    p_ci_lo = min(p_ci_lo, p_fail_est)
    p_ci_hi = max(p_ci_hi, p_fail_est)

    amplitude_est = math.sqrt(max(p_fail_est, 0.0))
    amp_ci_lo = math.sqrt(max(p_ci_lo, 0.0))
    amp_ci_hi = math.sqrt(max(p_ci_hi, 0.0))

    yield_est = 1.0 - p_fail_est
    yield_lo = 1.0 - p_ci_hi
    yield_hi = 1.0 - p_ci_lo

    powers = [int(k) for k in result.evaluation_schedule]
    if len(powers) != len(captured):
        raise RuntimeError("MLAE executed-round ledger disagrees with evaluation schedule")
    shots_list = [sum(counts.values()) for _, counts in captured]
    good_counts = [float(g) for g in result.good_counts]
    num_oracle_queries = int(result.num_oracle_queries)
    NA = sum(s * (2 * k + 1) for k, s in zip(powers, shots_list))

    n_total = A.num_qubits
    try:
        depth_raw = A.depth()
    except Exception:
        depth_raw = -1

    err = abs(p_fail_est - exact_p_fail) if exact_p_fail is not None else None
    contains = (
        p_ci_lo <= exact_p_fail <= p_ci_hi
        if exact_p_fail is not None else None
    )

    compiled_at = time.perf_counter()
    basis = ["cx", "rz", "sx", "x"]

    def metrics(circuit):
        compiled = transpile(circuit, basis_gates=basis, optimization_level=1, seed_transpiler=seed)
        return compiled, dict(
            qubits=compiled.num_qubits,
            depth=compiled.depth(),
            two_qubit_gates=sum(i.operation.num_qubits == 2 for i in compiled.data),
        )

    _, a_metrics = metrics(A)
    _, prep_metrics = metrics(A.data[0].operation.definition)

    ledger = []
    exported = {}
    for n, ((circuit, counts), k, shots, g_cnt) in enumerate(zip(captured, powers, shots_list, good_counts)):
        compiled, costs = metrics(circuit)
        cid = f"mlae_round_{n + 1}_k{k}"
        exported[cid] = qasm3.dumps(compiled)
        ledger.append(
            dict(
                circuit_id=cid,
                k=int(k),
                shots=shots,
                counts=counts,
                good_count=g_cnt,
                A_calls=shots * (int(k) + 1),
                A_inverse_calls=shots * int(k),
                predicate_calls=shots * (2 * int(k) + 1),
                seed=seed,
                **costs,
            )
        )
    compiled_a, _ = metrics(A)
    exported["mlae_A"] = qasm3.dumps(compiled_a)

    resources = dict(
        A=a_metrics,
        state_preparation=prep_metrics,
        basis_gates=basis,
        optimization_level=1,
        hardware_connectivity="All-to-all abstract basis; no physical-device routing",
        compilation_s=time.perf_counter() - compiled_at,
        total_shots=sum(shots_list),
        total_two_qubit_gate_executions=sum(x["shots"] * x["two_qubit_gates"] for x in ledger),
        max_executed_depth=max((x["depth"] for x in ledger), default=0),
        state_preparation_note="Included inside every A/A-inverse; not a free oracle",
        query_convention="A and A-inverse each contain one failure predicate; sum shots*(2k+1)",
        library_query_convention="sum shots*k Grover iterations, excluding initial A",
    )

    return MLAERunResult(
        p_fail_estimate=p_fail_est,
        yield_estimate=yield_est,
        p_fail_ci_lower=p_ci_lo,
        p_fail_ci_upper=p_ci_hi,
        yield_ci_lower=yield_lo,
        yield_ci_upper=yield_hi,
        amplitude_estimate=amplitude_est,
        amplitude_ci=(amp_ci_lo, amp_ci_hi),
        theta_estimate=theta_est,
        fisher_information=fisher_info,
        evaluation_schedule=powers,
        epsilon_target=epsilon_target,
        alpha=alpha,
        confint_method=confint_used,
        powers=powers,
        shots_per_circuit=shots_list,
        good_counts=good_counts,
        num_oracle_queries=num_oracle_queries,
        NA_our_count=NA,
        n_total_qubits=n_total,
        circuit_depth_raw=depth_raw,
        n_acc_qubits=oracle_result.n_acc_qubits,
        elapsed_s=elapsed,
        seed=seed,
        backend="StatevectorSampler (ideal, finite-shot)",
        exact_p_fail=exact_p_fail,
        error_vs_exact=err,
        interval_contains_exact=contains,
        grover_power_notes=grover_notes,
        executed_rounds=ledger,
        resources=resources,
        circuits=exported,
    )


# ---------------------------------------------------------------------------
# Multi-seed coverage runner
# ---------------------------------------------------------------------------

def run_mlae_multi_seed(
    oracle_result: OracleResult,
    evaluation_schedule: Optional[Union[List[int], int]] = None,
    epsilon_target: float = 0.02,
    alpha: float = 0.05,
    default_shots: int = 1024,
    seeds: Optional[List[int]] = None,
    confint_method: str = "fisher",
    exact_p_fail: Optional[float] = None,
) -> List[MLAERunResult]:
    """Run MLAE over multiple seeds for coverage assessment."""
    if seeds is None:
        seeds = list(range(10))
    return [
        run_mlae(
            oracle_result,
            evaluation_schedule=evaluation_schedule,
            epsilon_target=epsilon_target,
            alpha=alpha,
            default_shots=default_shots,
            seed=s,
            confint_method=confint_method,
            exact_p_fail=exact_p_fail,
        )
        for s in seeds
    ]


def mlae_coverage_fraction(
    results: List[MLAERunResult],
    exact_p_fail: float,
) -> float:
    """Fraction of MLAE runs whose CI contains the ground-truth value."""
    covered = sum(
        1 for r in results
        if r.p_fail_ci_lower <= exact_p_fail <= r.p_fail_ci_upper
    )
    return covered / len(results) if results else float("nan")


def run_full_mlae_pipeline(
    joint: JointDistribution,
    qmodel: QuantisedScoreModel,
    evaluation_schedule: Optional[Union[List[int], int]] = None,
    epsilon_target: float = 0.02,
    alpha: float = 0.05,
    default_shots: int = 1024,
    seed: int = 42,
    confint_method: str = "fisher",
    exact_p_fail: Optional[float] = None,
    validate_oracle: bool = True,
    run_grover_validation: bool = True,
) -> Tuple[OracleResult, MLAERunResult]:
    """Build oracle and run MLAE end-to-end."""
    oracle_result = build_oracle(joint, qmodel, validate=validate_oracle)
    mlae_result = run_mlae(
        oracle_result,
        evaluation_schedule=evaluation_schedule,
        epsilon_target=epsilon_target,
        alpha=alpha,
        default_shots=default_shots,
        seed=seed,
        confint_method=confint_method,
        exact_p_fail=exact_p_fail,
        run_grover_validation=run_grover_validation,
        grover_max_k=3,
    )
    return oracle_result, mlae_result

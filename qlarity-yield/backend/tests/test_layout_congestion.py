"""test_layout_congestion.py — Tests for Challenges 1 & 2 (Density + Routing Congestion QAOA)."""

from __future__ import annotations

import random
import numpy as np
import pytest
from fastapi.testclient import TestClient
from httpx import ASGITransport, AsyncClient

from backend.app.physics.layout_congestion import (
    build_layout_scenario,
    evaluate_layout,
    get_presets,
)
from backend.app.quantum.qaoa_layout import (
    bits_to_bitstring,
    build_density_qubo,
    build_routing_qubo,
    evaluate_qubo,
    qubo_to_ising,
    solve_density_qaoa,
    solve_routing_congestion_qaoa,
    _select_density_candidates,
    _select_routing_nets,
)
from backend.app.routes_layout import LayoutOptimizeRequest, run_layout_protocol


def _ising_diagonal_energy(ising_op, offset: float, bits: list[int]) -> float:
    """Evaluate <x | ising_op | x> + offset directly from Pauli Z terms (no full matrix needed)."""
    n = len(bits)
    total = float(offset)
    for pauli, coeff in ising_op.to_list():
        val = 1.0
        for q_idx in range(n):
            p_char = pauli[n - 1 - q_idx]
            if p_char == "Z":
                val *= 1.0 - 2.0 * bits[q_idx]
        total += float(np.real(coeff)) * val
    return total


def test_qubo_to_ising_exact_equivalence():
    """QUBO energy and Ising expectation + offset must match exactly across bitstrings."""
    rng = random.Random(123)
    n = 8
    L = np.array([rng.uniform(-3.0, 3.0) for _ in range(n)], dtype=float)
    Q = np.zeros((n, n), dtype=float)
    for i in range(n):
        for j in range(i + 1, n):
            if rng.random() < 0.6:
                Q[i, j] = rng.uniform(-2.5, 2.5)
    const = 4.25

    ising_op, offset, _, _ = qubo_to_ising(L, Q, const)

    # Check against Qiskit's full diagonal matrix for n=8 (256 states)
    diag = np.real(ising_op.to_matrix().diagonal())
    for _ in range(50):
        bits = [rng.randint(0, 1) for _ in range(n)]
        mask = int(bits_to_bitstring(bits), 2)
        e_qubo = evaluate_qubo(bits, L, Q, const)
        e_ising_pauli = _ising_diagonal_energy(ising_op, offset, bits)
        e_ising_mat = float(diag[mask] + offset)
        assert abs(e_qubo - e_ising_pauli) < 1e-9
        assert abs(e_qubo - e_ising_mat) < 1e-9


def test_problem_qubos_match_ising_equivalence():
    """Verify both Density QUBO and Routing QUBO map identically to SparsePauliOp."""
    blk = build_layout_scenario("center_hotspot", target_util=0.72, seed=42)
    cands = _select_density_candidates(blk)
    L_d, Q_d, c_d, _ = build_density_qubo(blk, cands)
    op_d, off_d, _, _ = qubo_to_ising(L_d, Q_d, c_d)

    nets, _ = _select_routing_nets(blk)
    L_r, Q_r, c_r, _ = build_routing_qubo(blk, nets)
    op_r, off_r, _, _ = qubo_to_ising(L_r, Q_r, c_r)

    rng = random.Random(7)
    for _ in range(32):
        bd = [rng.randint(0, 1) for _ in range(len(cands))]
        assert abs(evaluate_qubo(bd, L_d, Q_d, c_d) - _ising_diagonal_energy(op_d, off_d, bd)) < 1e-8
        br = [rng.randint(0, 1) for _ in range(len(nets))]
        assert abs(evaluate_qubo(br, L_r, Q_r, c_r) - _ising_diagonal_energy(op_r, off_r, br)) < 1e-8


@pytest.mark.parametrize("preset_id", ["center_hotspot", "bus_chokepoint"])
def test_hotspot_presets_strictly_reduce_density_and_overflow(preset_id: str):
    """Both peak tile density and total routing overflow must strictly decrease on hotspot presets."""
    out = run_layout_protocol(
        LayoutOptimizeRequest(preset_id=preset_id, target_util=0.72, qaoa_reps=1, shots=512, seed=42)
    )
    summary = out["summary"]
    assert summary["peak_utilization_after"] < summary["peak_utilization_before"]
    assert summary["density_overflow_after"] < summary["density_overflow_before"]
    assert summary["total_overflow_after"] < summary["total_overflow_before"]
    assert summary["peak_density_reduction_pct"] > 0.0
    assert summary["overflow_cleared_pct"] > 0.0
    assert summary["mean_delay_multiplier_after"] < summary["mean_delay_multiplier_before"]


def test_qubit_bounds_and_heavy_hex_transpilation():
    """Solvers must stay within 6-10 qubits and produce valid transpiled Qiskit circuit stats."""
    out = run_layout_protocol(
        LayoutOptimizeRequest(preset_id="center_hotspot", target_util=0.72, qaoa_reps=2, shots=512, seed=42)
    )
    for key in ("density_solver", "routing_solver"):
        rep = out[key]
        res = rep["circuit_resources"]
        assert 6 <= res["num_qubits"] <= 10
        assert res["qaoa_reps"] == 2
        assert res["two_qubit_gate_count"] > 0
        assert res["transpiled_depth"] > 0
        assert res["basis_gates"] == ["rz", "sx", "x", "cx"]
        assert 0.5 <= rep["approximation_ratio"] <= 1.0
        assert "greedy" in rep["baselines"]
        assert "exact_brute_force" in rep["baselines"]
        assert len(rep["convergence_history"]) > 0


def test_deterministic_seeded_execution():
    """Identical seeds must produce bit-identical QAOA results."""
    req = LayoutOptimizeRequest(preset_id="center_hotspot", target_util=0.72, qaoa_reps=1, shots=512, seed=99)
    a = run_layout_protocol(req)
    b = run_layout_protocol(req)
    assert a["summary"] == b["summary"]
    assert a["density_solver"]["best_bits"] == b["density_solver"]["best_bits"]
    assert a["routing_solver"]["best_bits"] == b["routing_solver"]["best_bits"]


def test_congestion_delay_multiplier_export():
    """Expose 1 + beta * overflow cleanly per tile and per net for timing integration."""
    blk = build_layout_scenario("center_hotspot", target_util=0.72, seed=42, beta_delay=0.25)
    snap = evaluate_layout(blk)
    for net in snap["nets"]:
        expected = round(1.0 + 0.25 * net["active_overflow_tracks"], 4)
        assert net["congestion_delay_multiplier"] == pytest.approx(expected, abs=1e-4)
    for tile in snap["tiles"]:
        expected = round(1.0 + 0.25 * tile["local_edge_overflow"], 4)
        assert tile["congestion_delay_multiplier"] == pytest.approx(expected, abs=1e-4)


@pytest.mark.asyncio
async def test_api_endpoints_on_main_app():
    """Verify router registration and endpoints on backend.app.main:app without breaking existing routes."""
    from backend.app.main import app

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        r_health = await ac.get("/")
        assert r_health.status_code == 200

        r_presets = await ac.get("/api/layout/presets")
        assert r_presets.status_code == 200
        presets = r_presets.json()["presets"]
        assert {p["preset_id"] for p in presets} >= {"center_hotspot", "bus_chokepoint", "nominal_block"}

        r_opt = await ac.post(
            "/api/layout/optimize",
            json={"preset_id": "center_hotspot", "target_util": 0.72, "qaoa_reps": 1, "shots": 512, "seed": 42},
        )
        assert r_opt.status_code == 200
        body = r_opt.json()
        assert body["summary"]["total_overflow_after"] < body["summary"]["total_overflow_before"]
        assert len(body["before"]["tiles"]) == 16
        assert len(body["after"]["edges"]) == 24

        r_bad = await ac.post("/api/layout/optimize", json={"preset_id": "nonexistent"})
        assert r_bad.status_code == 422


def test_api_endpoints_on_serve_app():
    """Verify serve.py also exposes /api/layout/presets and /api/layout/optimize alongside /api/model."""
    from backend.serve import app

    with TestClient(app) as client:
        assert client.get("/api/model").status_code == 200
        r = client.get("/api/layout/presets")
        assert r.status_code == 200
        assert len(r.json()["presets"]) == len(get_presets())

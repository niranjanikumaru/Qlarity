"""Tests for coupled timing-leakage physics, quantum MLAE/IQAE/Grover/QAOA timing closure, and API routes."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from qiskit.quantum_info import Statevector

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from backend.app.main import app as main_app
from backend.app.physics.leakage import NominalDevice
from backend.app.physics.timing import (
    CellClass,
    TimingStage,
    compute_hold_slack_ps,
    compute_setup_slack_ps,
    evaluate_macro,
    gate_delay_ps,
    get_timing_preset,
    stage_timing_and_leakage,
    wire_delay_ps,
)
from backend.app.quantum.timing_opt import (
    _build_timing_oracle_and_state_prep,
    analyze_and_optimize_timing,
)
from backend.serve import app as serve_app


class TestCoupledTimingPhysics:

    def test_analytical_setup_hold_and_sakurai_newton_equations(self):
        dev = NominalDevice()
        # Sakurai-Newton exact check at delta_Leff = 0
        t_gate = gate_delay_ps(
            k_gate=4.0,
            c_load_fF=10.0,
            v_dd_V=1.0,
            v_th_cell_V=0.35,
            delta_vth_V=0.02,
            delta_leff_nm=0.0,
            alpha=1.35,
            device=dev,
        )
        expected_gate = 4.0 * (10.0 * 1.0) / ((1.0 - 0.37) ** 1.35)
        assert t_gate == pytest.approx(expected_gate, rel=1e-9)

        # Congestion-coupled wire delay
        assert wire_delay_ps(20.0, edge_overflow=0.5, beta=0.4) == pytest.approx(24.0)

        # Setup & hold slack equations
        # Slack_setup = T_clk + t_skew - t_setup - (t_clk_q + D_p_max)
        assert compute_setup_slack_ps(500.0, -10.0, 42.0, 72.0, 390.0) == pytest.approx(-14.0)
        # Slack_hold = (t_clk_q + D_p_min) - t_hold - t_skew
        assert compute_hold_slack_ps(52.0, 28.0, 32.0, 55.0) == pytest.approx(-7.0)

    def test_cell_class_tradeoff_uses_leakage_physics(self):
        stage = TimingStage("S_test", "Test Gate", k_gate=3.8, c_load_fF=10.0, t_rc_0_ps=20.0)
        svt = stage_timing_and_leakage(stage.with_cell_class(CellClass.SVT), 1.0, 300.0)
        lvt = stage_timing_and_leakage(stage.with_cell_class(CellClass.LVT), 1.0, 300.0)
        hvt = stage_timing_and_leakage(stage.with_cell_class(CellClass.HVT), 1.0, 300.0)
        buf = stage_timing_and_leakage(stage.with_cell_class(CellClass.BUFFER), 1.0, 300.0)

        # LVT reduces delay and increases leakage
        assert lvt["stage_delay_max_ps"] < svt["stage_delay_max_ps"]
        assert lvt["leakage_A"] > svt["leakage_A"] * 5.0
        # HVT increases delay and lowers leakage
        assert hvt["stage_delay_min_ps"] > svt["stage_delay_min_ps"]
        assert hvt["leakage_A"] < svt["leakage_A"]
        # BUFFER adds hold margin delay
        assert buf["stage_delay_min_ps"] > svt["stage_delay_min_ps"] + 20.0


class TestQuantumTimingClosure:

    def test_oracle_statevector_and_coupled_qaoa_closure(self):
        macro = get_timing_preset("coupled_setup_hold_leakage")
        ctx = _build_timing_oracle_and_state_prep(macro)
        assert ctx["n_total_qubits"] <= 10
        p_sv = float(Statevector(ctx["A_circuit"]).probabilities([ctx["flag_qubit"]])[1])
        assert p_sv == pytest.approx(ctx["exact_p_fail"], abs=1e-10)

        rep = analyze_and_optimize_timing(macro, n_qaoa_stages=4, qaoa_reps=2, seed=42)
        b, a = rep["before"], rep["after"]
        g, q = rep["grover_search"], rep["qaoa_optimization"]

        # Hardware viability: all circuits <= 10 qubits and transpiled cleanly
        assert b["oracle_resources"]["num_qubits"] <= 10
        assert b["oracle_resources"]["two_qubit_gate_count"] > 0
        assert g["circuit_resources"]["num_qubits"] <= 10
        assert q["circuit_resources"]["num_qubits"] <= 10
        assert q["circuit_resources"]["two_qubit_gate_count"] > 0
        assert q["circuit_resources"]["transpiled_depth"] > 0

        # Pre-opt had violations and nontrivial failure probability; post-opt eliminates them
        assert b["setup_wns_ps"] < 0.0 and b["hold_wns_ps"] < 0.0
        assert a["setup_wns_ps"] > b["setup_wns_ps"]
        assert a["hold_wns_ps"] > b["hold_wns_ps"]
        assert a["setup_tns_ps"] > b["setup_tns_ps"]
        assert a["hold_tns_ps"] > b["hold_tns_ps"]
        assert a["exact_p_fail"] < b["exact_p_fail"] * 0.1
        assert a["mlae"]["p_fail"] < b["mlae"]["p_fail"] * 0.1
        assert a["iqae"]["p_fail"] < b["iqae"]["p_fail"] * 0.15
        assert a["within_leakage_budget"] is True
        assert g["amplified_failure_hit_rate"] > g["baseline_failure_hit_rate"]
        assert q["qaoa_approx_ratio"] >= 0.85

        # Optional visual telemetry fields for TimingClosureTab UI
        assert set(g["iteration_sweeps"]["iterations"].keys()) == {"0", "1", "2"}
        assert len(q["cvar_distribution"]["sorted_bins"]) == 32
        assert len(rep["stage_details"]) == 12
        assert "before_arrival" in rep["paths"][0] and "after_arrival" in rep["paths"][0]


class TestTimingAPIRoutes:

    @pytest.mark.parametrize("application", [main_app, serve_app])
    def test_presets_and_analyze_and_optimize_endpoints(self, application):
        client = TestClient(application)
        r_presets = client.get("/api/timing/presets")
        assert r_presets.status_code == 200
        ids = {p["id"] for p in r_presets.json()["presets"]}
        assert {"coupled_setup_hold_leakage", "tight_clock_setup", "skewed_clock_hold"} <= ids

        r_run = client.post(
            "/api/timing/analyze-and-optimize",
            json={"preset": "coupled_setup_hold_leakage", "n_qaoa_stages": 4, "qaoa_reps": 1, "seed": 42},
        )
        assert r_run.status_code == 200
        body = r_run.json()
        assert body["before"]["setup_wns_ps"] < 0.0
        assert body["after"]["setup_wns_ps"] >= 0.0
        assert body["after"]["mlae"]["p_fail"] < body["before"]["mlae"]["p_fail"]

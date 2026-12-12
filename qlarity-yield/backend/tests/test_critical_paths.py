"""Tests for Challenge 4: Critical path identification, setup/hold reduction, and Grover root-cause attribution."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from backend.app.main import app as main_app
from backend.app.physics.critical_paths import get_critical_path_preset, list_critical_path_presets
from backend.app.quantum.grover_root_cause import analyze_critical_paths
from backend.serve import app as serve_app


class TestGroverRootCauseAndClosure:

    @pytest.mark.parametrize(
        "preset_id",
        ["balanced_setup_hold", "litho_gate_length_drift", "clock_tree_skew_stress"],
    )
    def test_pie_sums_and_zero_post_eco_or_cross_violations(self, preset_id: str):
        macro = get_critical_path_preset(preset_id)
        res = analyze_critical_paths(macro, grover_k=2, seed=42)

        setup_sum = sum(item["pct"] for item in res["setup_root_cause"])
        hold_sum = sum(item["pct"] for item in res["hold_root_cause"])
        assert setup_sum == pytest.approx(100.0, abs=0.11)
        assert hold_sum == pytest.approx(100.0, abs=0.11)

        # Must start with violations and close cleanly with zero cross-violations
        assert (
            res["before_summary"]["setup_violations"] > 0
            or res["before_summary"]["hold_violations"] > 0
        )
        assert res["after_summary"]["setup_wns_ps"] >= 0.0
        assert res["after_summary"]["hold_wns_ps"] >= 0.0
        assert res["after_summary"]["setup_violations"] == 0
        assert res["after_summary"]["hold_violations"] == 0
        assert res["after_summary"]["new_cross_violations"] == 0

        # 8-qubit hardware-viable Grover circuit
        assert res["circuit_metrics"]["num_qubits"] == 8
        assert res["circuit_metrics"]["transpiled_depth"] > 0
        assert res["circuit_metrics"]["two_qubit_gate_count"] > 0

    def test_grover_amplifies_failure_probability_for_k1_and_k2(self):
        macro = get_critical_path_preset("balanced_setup_hold")
        res_k1 = analyze_critical_paths(macro, grover_k=1, seed=42)
        res_k2 = analyze_critical_paths(macro, grover_k=2, seed=42)

        for res in (res_k1, res_k2):
            boost = res["grover_boost"]
            assert boost["setup_p_amplified"] > boost["setup_p0"]
            assert boost["hold_p_amplified"] > boost["hold_p0"]
            assert boost["setup_boost_x"] > 2.0
            assert boost["hold_boost_x"] > 2.0

    def test_presets_show_contrasting_dominant_physical_drivers(self):
        litho = analyze_critical_paths(get_critical_path_preset("litho_gate_length_drift"), grover_k=2, seed=42)
        skew = analyze_critical_paths(get_critical_path_preset("clock_tree_skew_stress"), grover_k=2, seed=42)

        litho_top_setup = litho["setup_root_cause"][0]["factor"]
        skew_top_hold = skew["hold_root_cause"][0]["factor"]

        assert "Gate Length" in litho_top_setup
        assert "Clock Skew" in skew_top_hold


class TestCriticalPathsAPI:

    @pytest.mark.parametrize("app_obj", [main_app, serve_app])
    def test_presets_and_analyze_endpoints(self, app_obj):
        client = TestClient(app_obj)
        resp_p = client.get("/api/critical-paths/presets")
        assert resp_p.status_code == 200
        presets = resp_p.json()["presets"]
        assert len(presets) == len(list_critical_path_presets()) == 3

        resp_a = client.post(
            "/api/critical-paths/analyze",
            json={"preset": "balanced_setup_hold", "grover_k": 2, "seed": 42},
        )
        assert resp_a.status_code == 200
        body = resp_a.json()
        assert body["circuit_metrics"]["num_qubits"] == 8
        assert body["after_summary"]["setup_violations"] == 0
        assert body["after_summary"]["hold_violations"] == 0
        assert len(body["paths"]) == 8
        assert len(body["stages"]) == 10

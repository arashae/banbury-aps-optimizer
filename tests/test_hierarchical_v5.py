from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import optimizer as o
import banbury_aps.hierarchical_search as hs
from banbury_aps.core import SolveResult


def test_auto_small_hierarchical_case_uses_exact_v5_and_proves_all_stages():
    plant = o.load_yaml(ROOT / "plant.yaml")
    scenario = o.load_yaml(ROOT / "examples" / "scenario_small.yaml")
    scenario["engine"] = "auto"
    scenario["objective_mode"] = "hierarchical_v3"
    scenario["allow_unmet"] = True
    scenario["solver_time_limit_sec"] = 60
    scenario["lexicographic_mip_rel_gap"] = 0.0
    scenario["exact_job_threshold"] = 100
    scenario["exact_arc_threshold"] = 10000

    result = o.solve_auto(plant, scenario)

    assert result.success
    assert result.status == "OPTIMAL_LEXICOGRAPHIC"
    assert result.kpis["engine"] == "highs_lexicographic_v5"
    assert result.kpis["lexicographic_optimal"] is True
    stages = result.kpis["lexicographic_stages"]
    expected_stage_names = [
        "total_service_shortage_batches",
        "max_shortage_ratio",
        "negative_production_utility",
        "total_tardiness_sec",
        "extension_cost",
        "emergency_batches",
        "c_contamination_batches",
        "weighing_relief_violations",
        "heavy_adjacencies",
        "baseline_machine_changes",
        "baseline_start_deviation_sec",
        "sequence_setup_sec",
        "makespan_sec",
    ]
    assert [row["name"] for row in stages] == expected_stage_names
    assert all(row["proven_optimal"] for row in stages)
    assert result.kpis["solver_selection"]["selected_engine"] == (
        "highs_lexicographic_v5"
    )
    assert result.kpis["validation"]["valid"]

    # The exact model and the independent post-solve policy audit must describe the
    # same 13-dimensional objective. Stage fixing permits only tiny numerical drift.
    stage_by_name = {row["name"]: row for row in stages}
    policy = result.kpis["policy_objective"]
    exact_to_audit = {
        "total_service_shortage_batches": float(
            policy["total_service_shortage_batches"]
        ),
        "max_shortage_ratio": float(policy["max_shortage_ratio"]),
        "negative_production_utility": -float(policy["production_utility"]),
        "total_tardiness_sec": float(policy["total_tardiness_sec"]),
        "extension_cost": float(policy["overtime_cost"]),
        "emergency_batches": float(policy["emergency_batches"]),
        "c_contamination_batches": float(policy["c_contamination_batches"]),
        "weighing_relief_violations": float(
            policy["weighing_relief_violations"]
        ),
        "heavy_adjacencies": float(policy["heavy_adjacencies"]),
        "baseline_machine_changes": float(policy["baseline_machine_changes"]),
        "baseline_start_deviation_sec": float(
            policy["baseline_start_deviation_sec"]
        ),
        "sequence_setup_sec": float(policy["sequence_setup_sec"]),
        "makespan_sec": float(policy["makespan_sec"]),
    }
    for name, audited_value in exact_to_audit.items():
        assert stage_by_name[name]["objective_value"] == pytest.approx(
            audited_value, abs=1e-4
        ), name


def test_explicit_milp_accepts_route_safe_production_utility_under_v5():
    plant = o.load_yaml(ROOT / "plant.yaml")
    scenario = o.load_yaml(ROOT / "examples" / "scenario_small.yaml")
    scenario["engine"] = "milp"
    scenario["objective_mode"] = "hierarchical_v3"
    scenario["allow_unmet"] = True
    scenario["solver_time_limit_sec"] = 60
    scenario["lexicographic_mip_rel_gap"] = 0.0
    scenario["production_utility_policy"] = {
        "enabled": True,
        "max_production_multiplier": 1.10,
        "target_surplus_by_product": {"RT03": 2},
        "surplus_to_target_value": 0.25,
        "surplus_beyond_target_value": 0.05,
    }

    result = o.solve_auto(plant, scenario)

    assert result.success
    assert result.kpis["engine"] == "highs_lexicographic_v5"
    assert "objective_compatibility_warning" not in result.kpis
    policy = result.kpis["policy_objective"]
    assert policy["total_service_shortage_batches"] == 0
    assert result.kpis["validation"]["valid"]

    # Exact internal surplus accounting must agree with the independent policy
    # audit. This guards against algebraically allowing simultaneous shortage and
    # surplus for one product when stage 3 maximizes production utility.
    stage_by_name = {
        row["name"]: row for row in result.kpis["lexicographic_stages"]
    }
    exact_negative_utility = stage_by_name[
        "negative_production_utility"
    ]["objective_value"]
    assert exact_negative_utility == pytest.approx(
        -float(policy["production_utility"]), abs=1e-7
    )


def test_soft_due_tardiness_may_exceed_planning_horizon_without_forcing_shortage():
    plant = o.load_yaml(ROOT / "plant.yaml")
    scenario = {
        "horizon_sec": 10000,
        "default_due_sec": 10000,
        "direct_due_sec": 0,
        "allow_unmet": True,
        "engine": "milp",
        "objective_mode": "hierarchical_v3",
        "solver_time_limit_sec": 30,
        "lexicographic_mip_rel_gap": 0.0,
        "shifts": {
            "A": [{"start_sec": 0, "end_sec": 10000}],
            "B": [{"start_sec": 0, "end_sec": 10000}],
            "C": [{"start_sec": 0, "end_sec": 10000}],
        },
        "machine_downtime": {"A": [], "B": [], "C": []},
        "demand_by_product": {},
        "usable_inventory": {},
        "due_by_product_sec": {},
        "direct_requirements": {"FIN03": 1},
        "line_rework_requested": {},
        "main_compound_planned_batches": {},
        "fixed_jobs": {},
    }

    result = o.solve_auto(plant, scenario)

    assert result.success
    assert result.kpis["validation"]["valid"]
    policy = result.kpis["policy_objective"]
    assert policy["direct_shortage_batches"] == 0
    assert len(result.schedule) == 1
    assert result.schedule[0]["job_id"] == "DIRECT__FIN03__L1"
    assert result.schedule[0]["tardiness_sec"] > scenario["horizon_sec"]


def _base_for_policy_search():
    return SolveResult(
        status="HEURISTIC_FEASIBLE",
        success=True,
        objective=0.0,
        mip_gap=None,
        solve_seconds=0.0,
        message="base",
        schedule=[
            {
                "job_id": "A",
                "machine": "M",
                "start_sec": 0.0,
                "end_sec": 1.0,
            },
            {
                "job_id": "B",
                "machine": "M",
                "start_sec": 2.0,
                "end_sec": 3.0,
            },
        ],
        unscheduled=[],
        kpis={},
    )


def test_hierarchical_relocation_selects_policy_better_move_even_when_scalar_worsens(
    monkeypatch,
):
    base = _base_for_policy_search()
    plant = {"machines": {"M": {}}}
    scenario = {
        "local_search_radius": 10,
        "local_search_passes": 1,
        "local_search_cross_machine": False,
        "fixed_jobs": {},
    }

    def fake_eval(_plant, _scenario, _ids, sequences, _assignment, _unscheduled):
        order = tuple(sequences["M"])
        policy_rank = 0.0 if order == ("B", "A") else 1.0
        # Deliberately make the policy winner much worse under the legacy scalar.
        legacy_score = 1000.0 if order == ("B", "A") else 0.0
        rows = [
            {
                "job_id": job_id,
                "machine": "M",
                "start_sec": float(index * 2),
                "end_sec": float(index * 2 + 1),
            }
            for index, job_id in enumerate(order)
        ]
        metrics = {
            "makespan_sec": rows[-1]["end_sec"],
            "total_tardiness_sec": 0.0,
            "sequence_setup_sec": 0.0,
            "heavy_adjacencies": 0,
            "baseline_start_deviation_sec": 0.0,
            "baseline_machine_changes": 0,
        }
        return (
            rows,
            legacy_score,
            {},
            metrics,
            (0.0, policy_rank),
            {"rank": policy_rank},
            {"enabled": False, "used_shifts": [], "total_cost": 0.0},
        )

    monkeypatch.setattr(hs, "_policy_eval", fake_eval)

    result = hs.improve_schedule_hierarchical(plant, scenario, base)

    assert [row["job_id"] for row in result.schedule] == ["B", "A"]
    audit = result.kpis["hierarchical_local_search"]
    assert audit["final_key"] < audit["initial_key"]
    assert audit["final_legacy_scalar"] > audit["initial_legacy_scalar"]

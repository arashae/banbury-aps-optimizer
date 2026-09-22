from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import optimizer as o


def _minimal_plant(route_stage_coefficients=None):
    return {
        "machines": {
            "A": {"label": "A"},
            "B": {"label": "B"},
            "C": {"label": "C"},
        },
        "rules": {
            "between_priority_sec": {"A": 0, "B": 0, "C": 0},
            "default_inter_batch_gap_sec": 0,
            "default_max_batches_per_priority": 999999,
            "final_default_max_batches_per_priority": 60,
            "line_rework_max_batches_per_priority": 30,
            "max_batches_per_priority": {},
            "b_extra_masters": [],
            "c_normal_compounds": [],
            "c_line_rework_compounds": [],
            "eligibility_overrides": {},
            "weighing_heavy_masters": [],
            "weighing_semi_heavy_masters": [],
            "c_contamination_penalty_compounds": [],
            "special_final_120min_compounds": [],
            "avoid_consecutive_on_A": [],
            "duration_fallback_sec": {},
            "line_rework_daily_fraction": 0.30,
        },
        "objective_weights": {},
        "compounds": {
            "F": {
                "type": "Final",
                "mix_sec": {"A": 10, "B": 10, "C": None},
                "age_after_sec": 0,
            }
        },
        "routes": {},
        "route_stage_coefficients": route_stage_coefficients or {},
        "line_rework_to_main": {},
    }


def _base_scenario(engine):
    return {
        "horizon_sec": 1000,
        "default_due_sec": 1000,
        "allow_unmet": True,
        "engine": engine,
        "objective_mode": "hierarchical_v3",
        "solver_time_limit_sec": 30,
        "lexicographic_mip_rel_gap": 0.0,
        "heuristic_restarts": 1,
        "local_search_enabled": False,
        "pair_swap_enabled": False,
        "lns_enabled": False,
        "shifts": {
            "A": [{"start_sec": 0, "end_sec": 1000}],
            "B": [{"start_sec": 0, "end_sec": 1000}],
            "C": [{"start_sec": 0, "end_sec": 1000}],
        },
        "machine_downtime": {"A": [], "B": [], "C": []},
        "due_by_product_sec": {},
        "direct_requirements": {},
        "line_rework_requested": {},
        "main_compound_planned_batches": {},
        "fixed_jobs": {},
    }


@pytest.mark.parametrize("engine", ["milp", "heuristic"])
def test_shared_final_inventory_is_native_in_solver_and_audit(engine):
    plant = _minimal_plant()
    plant["routes"] = {"P1": ["F"], "P2": ["F"]}
    scenario = _base_scenario(engine)
    scenario["demand_by_product"] = {"P1": 5, "P2": 5}
    scenario["usable_inventory"] = {"F": 5}

    result = o.solve_auto(plant, scenario)

    assert result.success
    assert result.kpis["validation"]["valid"]
    policy = result.kpis["policy_objective"]
    assert policy["total_service_shortage_batches"] == pytest.approx(0.0)
    assert policy["shortage_by_product"] == {"P1": 0.0, "P2": 0.0}
    assert policy["service_available_by_product"] == {"P1": 5.0, "P2": 5.0}

    # Route generation allocates the one shared physical stock pool to P1 first;
    # only P2 needs a generated Final lot, which the solver schedules.
    route_rows = [row for row in result.schedule if row["source"] == "route"]
    assert len(route_rows) == 1
    assert route_rows[0]["product"] == "P2"
    assert route_rows[0]["qty_batches"] == 5

    if engine == "milp":
        stage = {
            row["name"]: row
            for row in result.kpis["lexicographic_stages"]
        }["total_service_shortage_batches"]
        assert stage["objective_value"] == pytest.approx(
            policy["total_service_shortage_batches"], abs=1e-7
        )


@pytest.mark.parametrize("engine", ["milp", "heuristic"])
def test_nonunit_final_coefficient_is_native_in_solver_and_audit(engine):
    plant = _minimal_plant({"P": {"F": 0.5}})
    plant["routes"] = {"P": ["F"]}
    scenario = _base_scenario(engine)
    scenario["demand_by_product"] = {"P": 10}
    scenario["usable_inventory"] = {"F": 2}

    result = o.solve_auto(plant, scenario)

    assert result.success
    assert result.kpis["validation"]["valid"]
    policy = result.kpis["policy_objective"]
    assert policy["total_service_shortage_batches"] == pytest.approx(0.0)
    assert policy["service_available_by_product"] == {"P": 10.0}

    # 2 physical Final batches in inventory represent 4 customer-equivalent
    # batches. The generated/scheduled 3 physical batches represent the remaining 6.
    route_rows = [row for row in result.schedule if row["source"] == "route"]
    assert sum(row["qty_batches"] for row in route_rows) == 3

    if engine == "milp":
        stage = {
            row["name"]: row
            for row in result.kpis["lexicographic_stages"]
        }["total_service_shortage_batches"]
        assert stage["objective_value"] == pytest.approx(
            policy["total_service_shortage_batches"], abs=1e-7
        )

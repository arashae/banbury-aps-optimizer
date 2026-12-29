from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import optimizer


def _downtime_split_plant():
    return {
        "machines": {"B": {}},
        "rules": {
            "between_priority_sec": {"B": 0},
            "default_inter_batch_gap_sec": 0,
            "final_default_max_batches_per_priority": 60,
        },
        "compounds": {
            "FINAL": {
                "type": "Final",
                "mix_sec": {"B": 10},
                "age_after_sec": 0,
            }
        },
        "routes": {"P": ["FINAL"]},
        "objective_weights": {
            "unmet_batch": 10_000_000,
            "tardiness_sec": 20,
            "makespan_sec": 1,
            "setup_sec": 0.05,
            "heavy_adjacency": 50_000,
            "emergency_assignment": 200_000,
        },
    }


def _downtime_split_scenario():
    return {
        "horizon_sec": 100,
        "default_due_sec": 100,
        "direct_due_sec": 100,
        "allow_unmet": True,
        "engine": "heuristic",
        "objective_mode": "hierarchical_v3",
        "shifts": {"B": [{"start_sec": 0, "end_sec": 100}]},
        # The nominal 100-second shift becomes two 40-second usable windows.
        # An 8-batch lot would not fit either; canonical normalization must split
        # the generated demand into two 4-batch lots before heuristic scheduling.
        "machine_downtime": {
            "B": [{"start_sec": 40, "end_sec": 60}]
        },
        "demand_by_product": {"P": 8},
        "usable_inventory": {},
        "due_by_product_sec": {},
        "direct_requirements": {},
        "line_rework_requested": {},
        "main_compound_planned_batches": {},
        "fixed_jobs": {},
        "production_utility_policy": {"enabled": False},
        "heuristic_restarts": 1,
        "heuristic_seed": 1405,
    }


def test_heuristic_portfolio_generates_lots_from_downtime_normalized_windows():
    result = optimizer.solve_auto(
        _downtime_split_plant(), _downtime_split_scenario()
    )

    assert result.success
    assert result.kpis["validation"]["valid"]
    assert result.kpis["solver_selection"]["scenario_semantics"] == (
        "prepared_and_normalized_before_job_generation"
    )
    assert result.kpis["policy_objective"]["total_service_shortage_batches"] == 0
    assert [row["qty_batches"] for row in result.schedule] == [4, 4]
    assert [(row["start_sec"], row["end_sec"]) for row in result.schedule] == [
        (0.0, 40.0),
        (60.0, 100.0),
    ]

from __future__ import annotations

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import optimizer
from banbury_aps import validate_inputs
from banbury_aps.scenario_policy import prepare_operational_scenario


def test_surplus_with_positive_shared_intermediate_inventory_fails_preflight():
    plant = optimizer.load_yaml(ROOT / "plant.yaml")
    scenario = {
        "horizon_sec": 172800,
        "default_due_sec": 172800,
        "allow_unmet": True,
        "shifts": {
            "A": [{"start_sec": 0, "end_sec": 172800}],
            "B": [{"start_sec": 0, "end_sec": 172800}],
            "C": [{"start_sec": 0, "end_sec": 172800}],
        },
        "machine_downtime": {"A": [], "B": [], "C": []},
        "demand_by_product": {"HTU": 10, "ILU": 10},
        "usable_inventory": {"BHLVX": 3},
        "due_by_product_sec": {"HTU": 172800, "ILU": 172800},
        "product_priority": {"HTU": 10, "ILU": 0},
        "direct_requirements": {},
        "release_by_compound_sec": {},
        "line_rework_requested": {},
        "main_compound_planned_batches": {},
        "blocked_compounds": [],
        "fixed_jobs": {},
        "production_utility_policy": {
            "enabled": True,
            "max_production_multiplier": 1.5,
            "target_surplus_by_product": {"HTU": 2, "ILU": 0},
            "surplus_to_target_value": 0.25,
            "surplus_beyond_target_value": 0.05,
        },
        "shift_extension_policy": {"enabled": False},
    }

    prepared = prepare_operational_scenario(scenario)
    assert prepared["_service_demand_by_product"] == {"HTU": 10, "ILU": 10}
    assert prepared["demand_by_product"]["HTU"] == 15

    report = validate_inputs(plant, prepared)
    rules = {row["rule"] for row in report["errors"]}
    assert "surplus_shared_inventory" in rules

    guard = next(
        row for row in report["errors"] if row["rule"] == "surplus_shared_inventory"
    )
    assert guard["compound"] == "BHLVX"
    assert set(guard["consumers"]) == {"HTU", "ILU"}

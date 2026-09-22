from copy import deepcopy
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import optimizer as o


def _base_direct_scenario(quantity: int):
    return {
        "horizon_sec": 4000,
        # GHSUW carries an 8h post-process aging time. Keep the due point well
        # beyond this tiny calendar regression so we test window semantics only.
        "default_due_sec": 40000,
        "direct_due_sec": 40000,
        "allow_unmet": False,
        "engine": "milp",
        "objective_mode": "legacy_weighted",
        "continuous_capacity_windows": True,
        "shift_extension_policy": {"enabled": False},
        "shifts": {
            "A": [],
            "B": [{"start_sec": 0, "end_sec": 4000}],
            "C": [],
        },
        "demand_by_product": {},
        "direct_requirements": {"GHSUW": quantity},
        "usable_inventory": {},
        "machine_downtime": {"A": [], "B": [], "C": []},
    }


def test_touching_windows_form_one_continuous_capacity_block():
    plant = o.load_yaml(ROOT / "plant.yaml")
    scenario = _base_direct_scenario(10)
    scenario["shifts"]["B"] = [
        {"start_sec": 0, "end_sec": 1000},
        {"start_sec": 1000, "end_sec": 2000},
    ]
    scenario["horizon_sec"] = 2000

    jobs, *_ = o.generate_jobs(plant, scenario)
    assert [job.qty for job in jobs] == [10]

    result = o.solve_auto(plant, scenario)
    validation = o.validate_result(result, plant, scenario)
    assert result.success, result.message
    assert validation["valid"], validation["errors"]
    assert len(result.schedule) == 1
    row = result.schedule[0]
    assert row["start_sec"] < 1000 < row["end_sec"]


def test_real_downtime_remains_a_hard_gap_inside_continuous_mode():
    plant = o.load_yaml(ROOT / "plant.yaml")
    scenario = _base_direct_scenario(10)
    scenario["shifts"]["B"] = [
        {"start_sec": 0, "end_sec": 1000},
        {"start_sec": 1000, "end_sec": 2000},
    ]
    scenario["horizon_sec"] = 2000
    scenario["machine_downtime"]["B"] = [
        {"start_sec": 900, "end_sec": 1100}
    ]

    jobs, *_ = o.generate_jobs(plant, scenario)
    quantities = [job.qty for job in jobs]
    assert len(quantities) >= 2
    assert sum(quantities) == 10
    # GHSUW takes 132 s/batch; neither 900-second block can hold 7 batches.
    assert max(quantities) <= 6


def test_bounded_lot_sizing_rebalances_small_remainder():
    plant = o.load_yaml(ROOT / "plant.yaml")
    scenario = _base_direct_scenario(22)
    scenario["lot_sizing_policy"] = {
        "enabled": True,
        "by_compound": {
            "GHSUW": {
                "min_batches_per_job": 5,
                "max_batches_per_job": 10,
            }
        },
    }

    jobs, *_ = o.generate_jobs(plant, scenario)
    quantities = [job.qty for job in jobs]
    assert quantities == [10, 7, 5]
    assert sum(quantities) == 22
    assert all(5 <= quantity <= 10 for quantity in quantities)


def test_lot_sizing_uses_compound_specific_bounds():
    plant = o.load_yaml(ROOT / "plant.yaml")
    scenario = _base_direct_scenario(27)
    scenario["direct_requirements"] = {"GHSUW": 27, "GHTUW": 23}
    scenario["lot_sizing_policy"] = {
        "enabled": True,
        "default_min_batches_per_job": 3,
        "default_max_batches_per_job": 15,
        "by_compound": {
            "GHSUW": {"min_batches_per_job": 4, "max_batches_per_job": 10},
            "GHTUW": {"min_batches_per_job": 3, "max_batches_per_job": 15},
        },
    }

    jobs, *_ = o.generate_jobs(plant, scenario)
    by_compound = {}
    for job in jobs:
        by_compound.setdefault(job.compound, []).append(job.qty)

    assert by_compound["GHSUW"] == [10, 10, 7]
    assert by_compound["GHTUW"] == [15, 8]
    assert all(4 <= q <= 10 for q in by_compound["GHSUW"])
    assert all(3 <= q <= 15 for q in by_compound["GHTUW"])


def test_infeasible_bounded_partition_fails_explicitly():
    plant = o.load_yaml(ROOT / "plant.yaml")
    scenario = _base_direct_scenario(5)
    scenario["lot_sizing_policy"] = {
        "enabled": True,
        "by_compound": {
            "GHSUW": {
                "min_batches_per_job": 3,
                "max_batches_per_job": 3,
            }
        },
    }

    with pytest.raises(ValueError, match="cannot partition 5 batches of GHSUW"):
        o.generate_jobs(plant, scenario)


def test_disabling_policy_keeps_legacy_max_only_split():
    plant = deepcopy(o.load_yaml(ROOT / "plant.yaml"))
    scenario = _base_direct_scenario(22)
    scenario["lot_sizing_policy"] = {"enabled": False}
    plant["rules"].setdefault("max_batches_per_priority", {})["GHSUW"] = 10

    jobs, *_ = o.generate_jobs(plant, scenario)
    assert [job.qty for job in jobs] == [10, 10, 2]

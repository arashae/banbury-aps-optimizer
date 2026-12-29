from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import optimizer as o


def _scenario():
    return {
        "horizon_sec": 86400,
        "default_due_sec": 86400,
        "allow_unmet": True,
        "shifts": {
            "A": [{"start_sec": 0, "end_sec": 25200}],
            "B": [{"start_sec": 0, "end_sec": 25200}],
            "C": [{"start_sec": 0, "end_sec": 25200}],
        },
        # Deliberately put RT04 first to prove allocation is not YAML-order driven.
        "demand_by_product": {"RT04": 12, "RT06": 10},
        "usable_inventory": {"MS01": 5},
        "due_by_product_sec": {"RT04": 20000, "RT06": 10000},
        "product_priority": {},
        "release_by_compound_sec": {},
        "blocked_compounds": [],
        "direct_requirements": {},
        "direct_due_sec": 86400,
        "line_rework_requested": {},
        "main_compound_planned_batches": {},
        "fixed_jobs": {},
    }


def _ms01_required_by_product(plant, scenario):
    jobs, _, _, _ = o.generate_jobs(plant, scenario)
    out = {"RT04": 0, "RT06": 0}
    for job in jobs:
        if job.compound == "MS01" and job.product in out:
            out[job.product] += job.qty
    return out


def test_shared_inventory_uses_earlier_due_before_yaml_order():
    plant = o.load_yaml(ROOT / "plant.yaml")
    scenario = _scenario()

    required = _ms01_required_by_product(plant, scenario)

    # RT06 is due first, so it consumes all five usable MS01 batches.
    # RT04 therefore has to produce its four required MS01 batches.
    assert required == {"RT04": 4, "RT06": 0}


def test_explicit_product_priority_overrides_due_order():
    plant = o.load_yaml(ROOT / "plant.yaml")
    scenario = _scenario()
    scenario["product_priority"] = {"RT04": 100, "RT06": 0}

    required = _ms01_required_by_product(plant, scenario)

    # Higher business priority wins even though RT04 has the later due time.
    # RT04 consumes four of five batches; RT06 receives the remaining one and
    # must produce four MS01 batches itself.
    assert required == {"RT04": 0, "RT06": 4}

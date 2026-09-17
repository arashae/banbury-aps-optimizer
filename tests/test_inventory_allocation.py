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
        # Deliberately put HTU first to prove allocation is not YAML-order driven.
        "demand_by_product": {"HTU": 12, "ILU": 10},
        "usable_inventory": {"BHLVX": 5},
        "due_by_product_sec": {"HTU": 20000, "ILU": 10000},
        "product_priority": {},
        "release_by_compound_sec": {},
        "blocked_compounds": [],
        "direct_requirements": {},
        "direct_due_sec": 86400,
        "line_rework_requested": {},
        "main_compound_planned_batches": {},
        "fixed_jobs": {},
    }


def _bhlvx_required_by_product(plant, scenario):
    jobs, _, _, _ = o.generate_jobs(plant, scenario)
    out = {"HTU": 0, "ILU": 0}
    for job in jobs:
        if job.compound == "BHLVX" and job.product in out:
            out[job.product] += job.qty
    return out


def test_shared_inventory_uses_earlier_due_before_yaml_order():
    plant = o.load_yaml(ROOT / "plant.yaml")
    scenario = _scenario()

    required = _bhlvx_required_by_product(plant, scenario)

    # ILU is due first, so it consumes all five usable BHLVX batches.
    # HTU therefore has to produce its four required BHLVX batches.
    assert required == {"HTU": 4, "ILU": 0}


def test_explicit_product_priority_overrides_due_order():
    plant = o.load_yaml(ROOT / "plant.yaml")
    scenario = _scenario()
    scenario["product_priority"] = {"HTU": 100, "ILU": 0}

    required = _bhlvx_required_by_product(plant, scenario)

    # Higher business priority wins even though HTU has the later due time.
    # HTU consumes four of five batches; ILU receives the remaining one and
    # must produce four BHLVX batches itself.
    assert required == {"HTU": 0, "ILU": 4}

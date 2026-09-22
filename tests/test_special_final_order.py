from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from banbury_aps.core import generate_jobs


def test_special_final_precedence_preserves_generated_lot_order_past_l9():
    plant = {
        "machines": {"B": {}},
        "compounds": {
            "GIKUW": {
                "type": "Final",
                "mix_sec": {"B": 10},
                "age_after_sec": 0,
            }
        },
        "routes": {"P": ["GIKUW"]},
        "rules": {
            "final_default_max_batches_per_priority": 1,
            "special_final_120min_compounds": ["GIKUW"],
        },
    }
    scenario = {
        "horizon_sec": 1000,
        "default_due_sec": 1000,
        "allow_unmet": True,
        "shifts": {"B": [{"start_sec": 0, "end_sec": 1000}]},
        "demand_by_product": {"P": 11},
        "usable_inventory": {},
        "due_by_product_sec": {},
        "release_by_compound_sec": {},
        "blocked_compounds": [],
        "direct_requirements": {},
        "line_rework_requested": {},
        "main_compound_planned_batches": {},
    }

    jobs, precedence, lot_order, _ = generate_jobs(plant, scenario)

    expected = [f"P__S1__GIKUW__L{i}" for i in range(1, 12)]
    assert [job.id for job in jobs] == expected
    assert lot_order["GIKUW"] == expected
    assert precedence == list(zip(expected, expected[1:]))
    assert ("P__S1__GIKUW__L1", "P__S1__GIKUW__L10") not in precedence

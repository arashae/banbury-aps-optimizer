import pytest

from banbury_aps.exact import solve


def test_exact_entry_point_rejects_v4_instead_of_mislabeling_v5():
    plant = {
        "machines": {"A": {}},
        "compounds": {
            "F": {"type": "Final", "mix_sec": {"A": 100}, "age_after_sec": 0}
        },
        "routes": {"P": ["F"]},
        "rules": {
            "between_priority_sec": {"A": 0},
            "weighing_heavy_masters": [],
        },
    }
    scenario = {
        "horizon_sec": 1000,
        "objective_mode": "hierarchical_v4",
        "allow_unmet": True,
        "shifts": {"A": [{"start_sec": 0, "end_sec": 1000}]},
        "demand_by_product": {"P": 1},
        "usable_inventory": {},
    }

    with pytest.raises(ValueError, match="intentionally not routed"):
        solve(plant, scenario)

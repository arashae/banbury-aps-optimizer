from banbury_aps.v4_reporting import reporting_shift_membership
from banbury_aps.v4_scenario import prepare_v4_runtime_scenario


def test_shift_reporting_preserves_labels_and_modes_separate_from_capacity():
    scenario = {
        "horizon_sec": 1000,
        "service_horizon_sec": 1000,
        "planning_horizon_sec": 2000,
        "objective_mode": "hierarchical_v4",
        "shifts": {
            "A": [
                {"start_sec": 0, "end_sec": 800, "label": "روز", "mode": "normal"},
                {"start_sec": 800, "end_sec": 1200, "label": "همپوشانی", "mode": "overlap"},
            ]
        },
    }
    plant = {
        "machines": {"A": {}},
        "compounds": {},
        "rules": {"between_priority_sec": {"A": 0}},
    }

    prepared = prepare_v4_runtime_scenario(plant, scenario)
    report = reporting_shift_membership(
        machine="A",
        start_sec=700,
        end_sec=900,
        scenario=prepared,
    )

    assert prepared["reporting_shifts"]["A"][0]["label"] == "روز"
    assert report["reporting_shift_count"] == 2
    assert report["reporting_shift_labels"] == "روز | همپوشانی"
    assert report["reporting_shift_modes"] == "normal | overlap"
    # Equal overlap: earlier reporting interval wins the primary-label tie.
    assert report["primary_shift_label"] == "روز"
    assert report["primary_shift_mode"] == "normal"


def test_dedicated_reporting_shifts_override_capacity_labels():
    scenario = {
        "reporting_shifts": {
            "A": [
                {"start_sec": 0, "end_sec": 1000, "label": "تعاون", "mode": "cooperation"}
            ]
        },
        "shifts": {"A": [{"start_sec": 0, "end_sec": 1000}]},
    }
    report = reporting_shift_membership(
        machine="A",
        start_sec=100,
        end_sec=200,
        scenario=scenario,
    )

    assert report["primary_shift_label"] == "تعاون"
    assert report["primary_shift_mode"] == "cooperation"

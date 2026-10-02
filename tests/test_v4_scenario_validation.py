import pytest

from banbury_aps.v4_scenario import prepare_v4_runtime_scenario


def _plant():
    return {
        "machines": {"A": {}, "B": {}},
        "compounds": {
            "H": {"type": "Master 1", "mix_sec": {"A": 100, "B": 100}},
            "M2": {"type": "Master 2", "mix_sec": {"A": 100, "B": 100}},
        },
        "rules": {
            "between_priority_sec": {"A": 120, "B": 120},
            "weighing_heavy_masters": ["H"],
        },
    }


def _scenario():
    return {
        "horizon_sec": 86400,
        "service_horizon_sec": 86400,
        "planning_horizon_sec": 115200,
        "objective_mode": "hierarchical_v4",
    }


def test_rejects_planning_horizon_before_service_horizon():
    scenario = _scenario()
    scenario["planning_horizon_sec"] = 80000
    with pytest.raises(ValueError, match="planning_horizon_sec must be >="):
        prepare_v4_runtime_scenario(_plant(), scenario)


def test_rejects_recovery_checkpoint_before_or_at_service_horizon():
    scenario = _scenario()
    scenario["recovery_checkpoints_sec"] = [86400]
    with pytest.raises(ValueError, match="strictly after"):
        prepare_v4_runtime_scenario(_plant(), scenario)


def test_rejects_recovery_checkpoint_after_planning_horizon():
    scenario = _scenario()
    scenario["recovery_checkpoints_sec"] = [120000]
    with pytest.raises(ValueError, match="cannot exceed"):
        prepare_v4_runtime_scenario(_plant(), scenario)


def test_rejects_unknown_weighing_compound():
    scenario = _scenario()
    scenario["weighing_pending_compounds"] = ["UNKNOWN"]
    with pytest.raises(ValueError, match="unknown compound"):
        prepare_v4_runtime_scenario(_plant(), scenario)


def test_rejects_negative_remaining_weighing_time():
    scenario = _scenario()
    scenario["weighing_remaining_sec_by_compound"] = {"H": -1}
    with pytest.raises(ValueError, match="non-negative integer"):
        prepare_v4_runtime_scenario(_plant(), scenario)


def test_rejects_unknown_release_compound():
    scenario = _scenario()
    scenario["release_by_compound_sec"] = {"UNKNOWN": 100}
    with pytest.raises(ValueError, match="release_by_compound_sec references unknown"):
        prepare_v4_runtime_scenario(_plant(), scenario)


def test_rejects_bad_transition_matrix_at_scenario_boundary():
    plant = _plant()
    plant["rules"]["setup_sec_by_transition"] = {
        "BAD": {"H": {"M2": 100}},
    }
    with pytest.raises(ValueError, match="Invalid setup_sec_by_transition"):
        prepare_v4_runtime_scenario(plant, _scenario())


def test_v4_preparation_is_idempotent_for_weighing_release():
    scenario = _scenario()
    scenario.update(
        {
            "replan_time_sec": 1000,
            "weighing_pending_compounds": ["H"],
            "weighing_lead_sec": 7200,
        }
    )
    first = prepare_v4_runtime_scenario(_plant(), scenario)
    second = prepare_v4_runtime_scenario(_plant(), first)

    assert first["release_by_compound_sec"]["H"] == 8200
    assert second["release_by_compound_sec"]["H"] == 8200
    assert second["horizon_sec"] == 115200
    assert second["default_due_sec"] == 86400

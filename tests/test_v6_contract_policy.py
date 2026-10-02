import pytest

from banbury_aps.v6_contract_policy import resolve_v6_contract_policy


def test_v6_contract_policy_has_explicit_current_defaults():
    policy = resolve_v6_contract_policy({})

    assert policy == {
        "material_availability_mode": "after_priority_completion",
        "aging_reference": "priority_end",
        "direct_rework_service_mode": "reject",
        "running_wip_mode": "reject",
        "auxiliary_resource_mode": "not_modeled",
        "shift_mode_selection": "fixed_calendar",
        "recovery_objective": "checkpoint_right_endpoint",
        "objective_policy_version": "reviewed_2026_09_25",
    }


@pytest.mark.parametrize(
    "field,value",
    [
        ("material_availability_mode", "partial_within_priority"),
        ("aging_reference", "batch_end"),
        ("direct_rework_service_mode", "checkpoint"),
        ("running_wip_mode", "persistent_lot_state"),
        ("auxiliary_resource_mode", "finite_capacity"),
        ("shift_mode_selection", "optimizer_selected"),
        ("recovery_objective", "continuous_event_time"),
    ],
)
def test_v6_contract_policy_rejects_semantics_without_matching_constraints(
    field, value
):
    with pytest.raises(ValueError, match="not implemented"):
        resolve_v6_contract_policy({"v6_contract_policy": {field: value}})


def test_v6_contract_policy_rejects_unknown_fields():
    with pytest.raises(ValueError, match="unknown field"):
        resolve_v6_contract_policy({"v6_contract_policy": {"typo": "x"}})

import pytest

from banbury_aps.v6_slot_requirements import minimum_v6_slots_by_operation


def test_legacy_lot_index_enlarges_required_slot_universe():
    scenario = {
        "baseline_schedule": {
            "P__S1__F__L3": {"machine": "A", "start_sec": 20}
        }
    }
    assert minimum_v6_slots_by_operation(scenario) == {"P::S1::F": 3}


def test_fixed_and_baseline_take_maximum_slot_floor_per_operation():
    scenario = {
        "baseline_schedule": {
            "V6__P::S1::F__K2": {"machine": "A", "start_sec": 20}
        },
        "fixed_jobs": {
            "P__S1__F__L4": {"machine": "A", "start_sec": 40}
        },
    }
    assert minimum_v6_slots_by_operation(scenario) == {"P::S1::F": 4}


def test_explicit_slot_identity_participates_in_slot_floor():
    scenario = {
        "fixed_jobs": {
            "row": {
                "operation_id": "P::S2::F",
                "slot_index": 5,
                "machine": "A",
            }
        }
    }
    assert minimum_v6_slots_by_operation(scenario) == {"P::S2::F": 6}


def test_direct_legacy_identity_is_rejected_until_direct_v6_semantics_exist():
    with pytest.raises(ValueError, match="cannot resolve"):
        minimum_v6_slots_by_operation(
            {"baseline_schedule": {"DIRECT__F__L1": {"machine": "A"}}}
        )

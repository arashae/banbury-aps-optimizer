import pytest

from banbury_aps.v6_slot_identity import (
    parse_legacy_route_job_id,
    parse_v6_job_id,
    resolve_v6_slot_identity,
)


def test_parse_public_v6_job_id():
    assert parse_v6_job_id("V6__P::S2::F__K3") == ("P::S2::F", 2)


def test_parse_legacy_route_job_id():
    assert parse_legacy_route_job_id("P__S2__F__L3") == ("P::S2::F", 2)


def test_legacy_direct_and_rework_ids_are_not_mapped_as_route_slots():
    assert parse_legacy_route_job_id("DIRECT__F__L1") is None
    assert parse_legacy_route_job_id("REWORK__R__L1") is None


def test_explicit_operation_and_slot_take_precedence_over_job_id():
    assert resolve_v6_slot_identity(
        "anything",
        {"operation_id": "P::S1::F", "slot_index": 4},
        field_prefix="baseline_schedule",
    ) == ("P::S1::F", 4)


def test_partial_explicit_identity_is_rejected():
    with pytest.raises(ValueError, match="together"):
        resolve_v6_slot_identity(
            "anything",
            {"operation_id": "P::S1::F"},
            field_prefix="fixed_jobs",
        )


def test_unknown_identity_fails_instead_of_being_silently_ignored():
    with pytest.raises(ValueError, match="cannot resolve"):
        resolve_v6_slot_identity(
            "OLD_JOB",
            {},
            field_prefix="baseline_schedule",
        )

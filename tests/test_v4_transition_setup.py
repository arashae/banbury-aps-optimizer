from banbury_aps.core import Job
from banbury_aps.v4_policy_runtime import (
    sequence_setup_seconds_v4,
    transition_setup_v4,
    transition_setup_violations,
    validate_transition_setup_matrix,
)


def _job(job_id, compound):
    return Job(
        id=job_id,
        compound=compound,
        qty=1,
        product="P",
        stage_index=0,
        stage_count=1,
        compound_type="Master 1",
        source="route",
    )


def _plant():
    return {
        "machines": {"A": {}},
        "compounds": {
            "X": {"type": "Master 1", "mix_sec": {"A": 100}},
            "Y": {"type": "Master 1", "mix_sec": {"A": 100}},
        },
        "rules": {
            "between_priority_sec": {"A": 120},
            "setup_sec_by_transition": {
                "A": {
                    "X": {"Y": 600},
                }
            },
        },
    }


def test_explicit_transition_setup_overrides_legacy_pair_fallback():
    plant = _plant()
    x = _job("X1", "X")
    y = _job("Y1", "Y")

    assert transition_setup_v4(x, y, "A", plant) == 600
    assert transition_setup_v4(y, x, "A", plant) == 120


def test_transition_setup_validator_rejects_schedule_with_too_small_gap():
    plant = _plant()
    x = _job("X1", "X")
    y = _job("Y1", "Y")
    jobs = {x.id: x, y.id: y}
    schedule = [
        {"job_id": x.id, "machine": "A", "start_sec": 0, "end_sec": 100},
        {"job_id": y.id, "machine": "A", "start_sec": 500, "end_sec": 600},
    ]

    errors = transition_setup_violations(schedule, jobs, plant)
    assert len(errors) == 1
    assert errors[0]["required_setup_sec"] == 600
    assert errors[0]["required_next_start_sec"] == 700


def test_transition_setup_validator_accepts_exact_boundary():
    plant = _plant()
    x = _job("X1", "X")
    y = _job("Y1", "Y")
    jobs = {x.id: x, y.id: y}
    schedule = [
        {"job_id": x.id, "machine": "A", "start_sec": 0, "end_sec": 100},
        {"job_id": y.id, "machine": "A", "start_sec": 700, "end_sec": 800},
    ]

    assert transition_setup_violations(schedule, jobs, plant) == []
    assert sequence_setup_seconds_v4(schedule, jobs, plant) == 600.0


def test_setup_matrix_preflight_reports_unknown_references_and_bad_values():
    plant = _plant()
    plant["rules"]["setup_sec_by_transition"]["BAD_MACHINE"] = {
        "X": {"UNKNOWN": -2}
    }

    errors = validate_transition_setup_matrix(plant)
    rules = {row["rule"] for row in errors}
    assert "setup_matrix_machine" in rules
    assert "setup_matrix_compound" in rules
    assert "setup_matrix_value" in rules

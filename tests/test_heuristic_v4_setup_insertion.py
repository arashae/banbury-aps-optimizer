from banbury_aps.core import Job
from banbury_aps.heuristic_v4 import _find_insertion_slot_v4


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
            "Z": {"type": "Master 1", "mix_sec": {"A": 100}},
        },
        "rules": {
            "between_priority_sec": {"A": 120},
            "setup_sec_by_transition": {
                "A": {
                    "X": {"Y": 600},
                    "Y": {"Z": 300},
                    "X": {"Y": 600, "Z": 120},
                }
            },
        },
    }


def test_v4_gap_insertion_uses_explicit_setup_before_candidate():
    jobs = [_job("X1", "X"), _job("Y1", "Y")]
    rows = [
        {
            "_idx": 0,
            "start_sec": 0.0,
            "end_sec": 100.0,
            "machine": "A",
        }
    ]
    shifts = [{"start_sec": 0, "end_sec": 2000}]

    slot = _find_insertion_slot_v4(
        "A",
        1,
        jobs,
        rows,
        shifts,
        0.0,
        float("inf"),
        100,
        _plant(),
    )

    assert slot is not None
    _, _, start, end, incremental_setup = slot
    assert start == 700.0
    assert end == 800.0
    assert incremental_setup == 600.0


def test_v4_gap_insertion_respects_setup_to_following_job():
    plant = _plant()
    jobs = [_job("X1", "X"), _job("Y1", "Y"), _job("Z1", "Z")]
    rows = [
        {
            "_idx": 0,
            "start_sec": 0.0,
            "end_sec": 100.0,
            "machine": "A",
        },
        {
            "_idx": 2,
            "start_sec": 1200.0,
            "end_sec": 1300.0,
            "machine": "A",
        },
    ]
    shifts = [{"start_sec": 0, "end_sec": 2000}]

    slot = _find_insertion_slot_v4(
        "A",
        1,
        jobs,
        rows,
        shifts,
        0.0,
        float("inf"),
        100,
        plant,
    )

    assert slot is not None
    _, _, start, end, _ = slot
    assert start == 700.0
    assert end == 800.0
    # Y -> Z requires 300 sec, so end 800 leaves exactly 400 sec before Z starts.
    assert end + 300 <= 1200

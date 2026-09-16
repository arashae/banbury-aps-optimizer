from banbury_aps.core import Job
from banbury_aps.time_bounds import propagate_precedence_bounds


def _plant():
    return {
        "rules": {
            "special_final_120min_compounds": ["GIKUW", "GILUW", "GJKVW"],
            "special_final_min_separation_sec": 7200,
        }
    }


def _job(job_id, compound, *, age=0, mandatory=True):
    return Job(
        id=job_id,
        compound=compound,
        qty=1,
        product="P",
        stage_index=0,
        stage_count=2,
        compound_type="Master",
        age_after_sec=age,
        mandatory=mandatory,
    )


def test_mandatory_chain_propagates_earliest_and_latest_bounds():
    jobs = [
        _job("up", "UP", age=100, mandatory=True),
        _job("down", "DOWN", mandatory=True),
    ]
    lower, upper, must, stats = propagate_precedence_bounds(
        jobs,
        [("up", "down")],
        _plant(),
        fixed={},
        base_start_lb={0: 0, 1: 0},
        base_start_ub={0: 2000, 1: 1500},
        min_duration={0: 100, 1: 100},
    )

    assert lower[1] == 200  # 100 sec processing + 100 sec aging
    assert upper[0] == 1300  # downstream latest 1500 - 100 processing - 100 aging
    assert must == {0: True, 1: True}
    assert stats["precedence_bound_lb_updates"] == 1
    assert stats["precedence_bound_ub_updates"] == 1


def test_optional_downstream_does_not_back_tighten_upstream():
    jobs = [
        _job("up", "UP", age=100, mandatory=False),
        _job("down", "DOWN", mandatory=False),
    ]
    lower, upper, must, stats = propagate_precedence_bounds(
        jobs,
        [("up", "down")],
        _plant(),
        fixed={},
        base_start_lb={0: 0, 1: 0},
        base_start_ub={0: 2000, 1: 1500},
        min_duration={0: 100, 1: 100},
    )

    # If downstream is actually produced, its conditional earliest start is still valid.
    assert lower[1] == 200
    # But upstream must retain its original latest bound because downstream may be dropped.
    assert upper[0] == 2000
    assert must == {0: False, 1: False}
    assert stats["precedence_bound_ub_updates"] == 0

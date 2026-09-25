from types import SimpleNamespace

import numpy as np
from scipy.optimize import milp

from banbury_aps.checkpoint_milp import add_checkpoint_service_model
from banbury_aps.milp_v4 import Builder


def _solve_fixed_end(end_value: int, *, age_sec: int = 0):
    builder = Builder()
    present = builder.var("present", 1, 1, integer=True)
    end = builder.var("end", end_value, end_value)
    job = SimpleNamespace(
        id="P__S1__F__L1",
        compound="F",
        qty=1,
        product="P",
        stage_index=0,
        stage_count=1,
        compound_type="Final",
        age_after_sec=age_sec,
        source="route",
    )
    jobs = [job]
    plant = {
        "routes": {"P": ["F"]},
        "route_stage_coefficients": {},
    }
    scenario = {
        "demand_by_product": {"P": 1},
        "usable_inventory": {},
    }
    artifacts = add_checkpoint_service_model(
        builder=builder,
        jobs=jobs,
        jobs_by_id={job.id: job},
        present={0: present},
        missing=None,
        end={0: end},
        end_ub={0: 90000.0},
        plant=plant,
        scenario=scenario,
        service_horizon_sec=86400,
        planning_horizon_sec=90000,
        recovery_checkpoints_sec=[88200],
        epsilon_sec=1.0,
    )
    _, integrality, bounds, constraints = builder.build()
    objective = np.zeros(len(builder.names), dtype=float)
    for variable, coefficient in artifacts.eod_shortage_expr.items():
        objective[variable] = coefficient
    result = milp(
        c=objective,
        integrality=integrality,
        bounds=bounds,
        constraints=constraints,
        options={"mip_rel_gap": 0.0, "presolve": True},
    )
    assert result.x is not None
    return result.x, artifacts


def test_final_ready_exactly_at_service_horizon_is_on_time():
    values, artifacts = _solve_fixed_end(86400)
    assert values[artifacts.completion_by[0, 0]] > 0.5
    assert abs(values[artifacts.shortage["P", 0]]) <= 1e-9


def test_final_ready_one_second_after_service_horizon_is_late_at_eod():
    values, artifacts = _solve_fixed_end(86401)
    assert values[artifacts.completion_by[0, 0]] < 0.5
    assert abs(values[artifacts.shortage["P", 0]] - 1.0) <= 1e-9
    assert values[artifacts.completion_by[0, 1]] > 0.5
    assert values[artifacts.completion_by[0, 2]] > 0.5


def test_aging_can_make_a_physically_finished_final_late_for_service():
    values, artifacts = _solve_fixed_end(86390, age_sec=20)
    assert values[artifacts.completion_by[0, 0]] < 0.5
    assert abs(values[artifacts.shortage["P", 0]] - 1.0) <= 1e-9


def test_completion_flags_are_monotone_across_checkpoints():
    values, artifacts = _solve_fixed_end(87000)
    flags = [
        values[artifacts.completion_by[0, index]]
        for index in range(len(artifacts.checkpoints_sec))
    ]
    assert flags == sorted(flags)
    assert flags[0] < 0.5
    assert flags[-1] > 0.5


def test_direct_and_line_rework_missing_are_in_eod_service_stage_only():
    builder = Builder()
    jobs = [
        SimpleNamespace(
            id="DIRECT__D__L1",
            compound="D",
            qty=3,
            product="DIRECT:D",
            stage_index=0,
            stage_count=1,
            compound_type="Master 1",
            age_after_sec=0,
            source="direct",
        ),
        SimpleNamespace(
            id="REWORK__R__L1",
            compound="R",
            qty=2,
            product="REWORK:R",
            stage_index=0,
            stage_count=1,
            compound_type="Line Rework",
            age_after_sec=0,
            source="line_rework",
        ),
    ]
    present = {
        i: builder.var(f"present[{i}]", 0, 1, integer=True)
        for i in range(2)
    }
    missing = {
        i: builder.var(f"missing[{i}]", 0, 1, integer=True)
        for i in range(2)
    }
    end = {i: builder.var(f"end[{i}]", 0, 90000) for i in range(2)}
    for i in range(2):
        builder.eq({present[i]: 1.0, missing[i]: 1.0}, 1.0)

    artifacts = add_checkpoint_service_model(
        builder=builder,
        jobs=jobs,
        jobs_by_id={job.id: job for job in jobs},
        present=present,
        missing=missing,
        end=end,
        end_ub={0: 90000.0, 1: 90000.0},
        plant={"routes": {}, "route_stage_coefficients": {}},
        scenario={"demand_by_product": {}, "usable_inventory": {}},
        service_horizon_sec=86400,
        planning_horizon_sec=90000,
        recovery_checkpoints_sec=[88200],
    )
    assert artifacts.eod_shortage_expr[missing[0]] == 3.0
    assert artifacts.eod_shortage_expr[missing[1]] == 2.0
    assert missing[0] not in artifacts.recovery_right_expr
    assert missing[1] not in artifacts.recovery_right_expr


def test_fractional_checkpoint_is_rejected_instead_of_truncated():
    builder = Builder()
    present = builder.var("present", 1, 1, integer=True)
    end = builder.var("end", 0, 90000)
    job = SimpleNamespace(
        id="P__S1__F__L1",
        compound="F",
        qty=1,
        product="P",
        stage_index=0,
        stage_count=1,
        compound_type="Final",
        age_after_sec=0,
        source="route",
    )
    try:
        add_checkpoint_service_model(
            builder=builder,
            jobs=[job],
            jobs_by_id={job.id: job},
            present={0: present},
            missing=None,
            end={0: end},
            end_ub={0: 90000.0},
            plant={"routes": {"P": ["F"]}, "route_stage_coefficients": {}},
            scenario={"demand_by_product": {"P": 1}, "usable_inventory": {}},
            service_horizon_sec=86400,
            planning_horizon_sec=90000,
            recovery_checkpoints_sec=[88200.5],
        )
    except ValueError as exc:
        assert "integer seconds" in str(exc)
    else:
        raise AssertionError("fractional checkpoint must fail fast")

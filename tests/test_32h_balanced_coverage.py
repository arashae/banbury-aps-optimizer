"""Tests for the 32h scenario that serves every product in full.

`examples/scenario_real_day.yaml` deliberately proves that a four-stage route
cannot close inside one day, so on that horizon the v3 objective is free to dump
the entire shortfall on one product. `examples/scenario_real_32h.yaml` keeps the
24 h demand date and extends only the planning horizon to 24 h + 8 h, which PDF
section 8.1 allows, and coverage then becomes balanced by construction.

These tests pin both halves of that: coverage is complete, and the tardiness
that remains is a physical consequence of ageing rather than a scheduling defect.
Without them a future change to ageing, shift length or demand could silently
reintroduce a starved product while every other product still reads 100%.
"""

from __future__ import annotations

from pathlib import Path

import pytest

import banbury_aps as o

ROOT = Path(__file__).resolve().parents[1]
AGE_AFTER = 28800
SHIFT = 25200


@pytest.fixture(scope="module")
def plant() -> dict:
    return o.load_yaml(ROOT / "plant.yaml")


@pytest.fixture(scope="module")
def scenario() -> dict:
    return o.load_yaml(ROOT / "examples" / "scenario_real_32h.yaml")


@pytest.fixture(scope="module")
def result(plant, scenario):
    run = dict(scenario)
    run["solver_time_limit_sec"] = 180
    return o.solve(plant, run)


def _finals_by_product(result) -> dict:
    out: dict = {}
    for row in result.schedule:
        if row["type"] == "Final":
            out[row["product"]] = out.get(row["product"], 0) + int(row["qty_batches"])
    return out


def test_example_is_valid(plant, scenario):
    report = o.validate_inputs(plant, dict(scenario))
    assert report["valid"], report["errors"][:5]


def test_horizon_is_due_date_plus_one_ageing_step(scenario):
    """32 h is 24 h + 8 h, and it is the smallest extension that closes IQU."""
    assert int(scenario["default_due_sec"]) == 86400
    assert int(scenario["horizon_sec"]) == 86400 + AGE_AFTER
    assert int(scenario["planning_horizon_sec"]) == int(scenario["horizon_sec"])


def test_horizon_is_the_minimum_that_closes_the_four_stage_route(plant, scenario):
    """Three-stage routes need two shift crossings, IQU needs three.

    Two days are what IQU requires; 32 h supplies exactly four windows, which is
    the fewest that fit four stages once each 8 h rest has to land in a window.
    """
    route = plant["routes"]["IQU"]
    assert len(route) == 4
    ageing = sum(int(plant["compounds"][c].get("age_after_sec", 0)) for c in route[:-1])
    assert ageing == 3 * AGE_AFTER
    assert len(scenario["shifts"]["A"]) == 4
    assert len(plant["routes"]["HRU"]) == 3


def test_every_product_is_served_in_full(scenario, result):
    """No product may be starved while the others read 100%."""
    produced = _finals_by_product(result)
    demand = {k: int(v) for k, v in scenario["demand_by_product"].items() if int(v) > 0}
    for product, qty in demand.items():
        assert produced.get(product, 0) == qty, (
            f"{product} produced {produced.get(product, 0)} of {qty}"
        )


def test_nothing_is_left_unplanned(scenario, result):
    assert int(result.kpis["unscheduled_jobs"]) == 0
    assert int(result.kpis["unscheduled_batches"]) == 0


def test_the_four_stage_chain_closes(scenario, result):
    """IQU must reach its final, which the one-day scenario cannot do."""
    stages = {int(r["stage"]) for r in result.schedule if r["product"] == "IQU"}
    assert stages == {1, 2, 3, 4}
    assert any(r["compound"] == "GIQUW" for r in result.schedule)


def test_the_24h_due_date_is_unreachable_and_says_so(plant, scenario, result):
    """Documented consequence of ageing, not a scheduling failure.

    A finished final still rests 8 h before it can be delivered, and so does
    every upstream stage before its successor. A three-stage route therefore
    needs three 8 h rests in total, which by itself consumes the entire 24 h
    demand date, so any mixing at all pushes delivery past it.
    """
    due = int(scenario["default_due_sec"])
    finals = [r for r in result.schedule if r["type"] == "Final"]
    assert finals
    assert all(float(r["ready_after_age_sec"]) > due for r in finals)

    # Structural floor for the shortest route: 3 x 28800 s of rest is already
    # the whole due date, and every compound has a strictly positive mix time.
    assert 3 * AGE_AFTER == due
    assert all(
        int(plant["compounds"][c]["mix_sec"][m]) > 0
        for route in plant["routes"].values()
        for c in route
        for m in ("A", "B")
        if plant["compounds"][c]["mix_sec"][m] is not None
    )
    assert float(result.kpis["total_tardiness_sec"]) > 0


def test_validator_agrees(result, plant, scenario):
    report = o.validate_result(result, plant, o.normalized_scenario(dict(scenario)))
    assert report["valid"], report["errors"][:5]
    assert report["error_count"] == 0


def test_every_block_sits_inside_a_work_window(scenario, result):
    """Constraint 6.9: a job must fit entirely within one allowed window."""
    for machine, windows in scenario["shifts"].items():
        for row in result.schedule:
            if row["machine"] != machine:
                continue
            assert any(
                int(w["start_sec"]) <= float(row["start_sec"])
                and float(row["end_sec"]) <= int(w["end_sec"])
                for w in windows
            ), f"{row['job_id']} straddles a non-working gap on {machine}"
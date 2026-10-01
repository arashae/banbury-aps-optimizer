"""Tests for the two-day scenario that actually serves every product.

`examples/scenario_real_day.yaml` deliberately proves that a four-stage route
cannot close inside one day, so on that horizon the v3 objective is free to dump
the entire shortfall on one product. `examples/scenario_real_two_day.yaml`
extends the calendar to 48 h, which PDF section 8.1 explicitly allows, and the
plan becomes balanced by construction.

These tests pin that property. Without them a future change to ageing, the shift
length or the demand could silently reintroduce a starved product while every
other product still reads 100%.
"""

from __future__ import annotations

from pathlib import Path

import pytest

import banbury_aps as o

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def plant() -> dict:
    return o.load_yaml(ROOT / "plant.yaml")


@pytest.fixture(scope="module")
def scenario() -> dict:
    return o.load_yaml(ROOT / "examples" / "scenario_real_two_day.yaml")


@pytest.fixture(scope="module")
def result(plant, scenario):
    run = dict(scenario)
    run["solver_time_limit_sec"] = 180
    return o.solve(plant, run)


def _final_batches_by_product(result) -> dict:
    out: dict = {}
    for row in result.schedule:
        if row["type"] == "Final":
            out[row["product"]] = out.get(row["product"], 0) + int(row["qty_batches"])
    return out


def test_example_is_valid(plant, scenario):
    report = o.validate_inputs(plant, dict(scenario))
    assert report["valid"], report["errors"][:5]


def test_horizon_is_long_enough_for_the_four_stage_route(plant, scenario):
    """The single reason this scenario exists.

    ageing is 28800 s against a 25200 s shift, so each stage transition has to
    cross a shift boundary. Three-stage routes need two boundaries and fit in a
    day; IQU needs three, so a single day can never close it.
    """
    ageing = sum(
        int(plant["compounds"][c].get("age_after_sec", 0))
        for c in plant["routes"]["IQU"][:-1]
    )
    assert len(plant["routes"]["IQU"]) == 4
    assert ageing == 3 * 28800
    assert int(scenario["horizon_sec"]) >= ageing + int(scenario["default_due_sec"]) - 28800 * 3
    assert int(scenario["horizon_sec"]) > 86400


def test_every_product_is_served_in_full(scenario, result):
    """No product may be starved while the others read 100%."""
    produced = _final_batches_by_product(result)
    demand = {k: int(v) for k, v in scenario["demand_by_product"].items() if int(v) > 0}
    for product, qty in demand.items():
        assert produced.get(product, 0) == qty, (
            f"{product} produced {produced.get(product, 0)} of {qty}"
        )


def test_nothing_is_left_unplanned(scenario, result):
    assert int(result.kpis["unscheduled_jobs"]) == 0
    assert int(result.kpis["unscheduled_batches"]) == 0


def test_the_four_stage_chain_closes(scenario, result):
    """IQU must reach its final, which is what the one-day scenario cannot do."""
    stages = {int(r["stage"]) for r in result.schedule if r["product"] == "IQU"}
    assert stages == {1, 2, 3, 4}
    assert any(r["compound"] == "GIQUW" for r in result.schedule)


def test_finals_are_delivered_inside_the_due_date(scenario, result):
    due = int(scenario["default_due_sec"])
    finals = [r for r in result.schedule if r["type"] == "Final"]
    assert finals
    for row in finals:
        assert float(row["ready_after_age_sec"]) <= due, row["job_id"]
    assert float(result.kpis["total_tardiness_sec"]) == 0.0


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
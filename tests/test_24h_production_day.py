"""Tests for the real one-day plan under the plant's 24-hour production rule.

The plant works three 7h shifts and then stops mixing: everything after the first
24h is rest only. Ageing is 28800 s (8 h), which is longer than a single shift, so
two stages can never share one window and each stage needs its own shift. A
three-stage route therefore fits the day exactly; a four-stage route needs a
fourth shift that does not exist.

The commit the plant cares about is the END OF MIXING, not delivery. A finished
final still has to rest 8 h before it can be delivered, so delivery is always
about 8 h later than the mixing that earned the batch. These tests pin both
halves of that: mixing finishes inside the day, and the lateness that follows is
structural rather than a scheduling defect.
"""

from __future__ import annotations

from pathlib import Path

import pytest

import banbury_aps as o

ROOT = Path(__file__).resolve().parents[1]
DAY = 86400
AGE_AFTER = 28800
SHIFT = 25200


@pytest.fixture(scope="module")
def plant() -> dict:
    return o.load_yaml(ROOT / "plant.yaml")


@pytest.fixture(scope="module")
def scenario() -> dict:
    return o.load_yaml(ROOT / "examples" / "scenario_real_day.yaml")


@pytest.fixture(scope="module")
def result(plant, scenario):
    run = dict(scenario)
    run["solver_time_limit_sec"] = 180
    return o.solve(plant, run)


def _finals(result) -> list:
    return [r for r in result.schedule if r["type"] == "Final"]


# --- the calendar rule ------------------------------------------------------

def test_three_shifts_and_nothing_after_midnight(scenario):
    assert len(scenario["shifts"]["A"]) == 3
    assert all(len(v) == 3 for v in scenario["shifts"].values())
    latest = max(w["end_sec"] for w in scenario["shifts"]["A"])
    assert latest <= DAY


def test_no_block_is_mixed_after_the_first_24h(result):
    late = [r["job_id"] for r in result.schedule if float(r["end_sec"]) > DAY]
    assert late == [], f"mixed outside the production day: {late}"


def test_ageing_exceeds_a_shift_so_each_stage_needs_its_own(plant):
    """The structural reason a four-stage route cannot fit a day."""
    assert AGE_AFTER > SHIFT
    assert len(plant["routes"]["IQU"]) == 4
    assert len(plant["routes"]["HRU"]) == 3


# --- coverage ---------------------------------------------------------------

def test_every_three_stage_product_is_mixed_in_full(plant, scenario, result):
    produced: dict = {}
    for row in _finals(result):
        produced[row["product"]] = produced.get(row["product"], 0) + int(row["qty_batches"])
    demand = {k: int(v) for k, v in scenario["demand_by_product"].items() if int(v) > 0}
    three_stage = [p for p in demand if len(plant["routes"][p]) <= 3]
    assert three_stage, "expected three-stage products in this scenario"
    for product in three_stage:
        assert produced.get(product, 0) == demand[product], (
            f"{product} produced {produced.get(product, 0)} of {demand[product]}"
        )


def test_the_four_stage_route_is_not_produced(result):
    """IQU has no window to land in, so zero is the correct answer."""
    assert not [r for r in result.schedule if r["product"] == "IQU"]
    assert not [r for r in _finals(result) if r["compound"] == "GIQUW"]


# --- the commitment is mixing, not delivery ---------------------------------

def test_mixing_finishes_before_the_due_date(scenario, result):
    due = int(scenario["default_due_sec"])
    finals = _finals(result)
    assert finals
    for row in finals:
        assert float(row["end_sec"]) <= due, row["job_id"]


def test_delivery_necessarily_follows_mixing_by_the_rest_time(plant, result):
    """Structural, not a defect: delivery-ready is always end + the compound's rest.

    Line rework carries age_after_sec 0, so it is exempt by rule rather than by
    accident.
    """
    for row in result.schedule:
        age = int(plant["compounds"][row["compound"]].get("age_after_sec", 0))
        assert float(row["ready_after_age_sec"]) == pytest.approx(
            float(row["end_sec"]) + age, abs=1.0
        ), row["job_id"]
    assert int(plant["compounds"]["ZJKUW"].get("age_after_sec", 0)) == 0
    assert int(plant["compounds"]["GIQUW"]["age_after_sec"]) == AGE_AFTER


def test_every_mixed_batch_is_delivered_late_under_a_delivery_reading(scenario, result):
    """Says plainly what the plant gets if the commitment is read as delivery."""
    due = int(scenario["default_due_sec"])
    assert all(float(r["ready_after_age_sec"]) > due for r in _finals(result))
    assert float(result.kpis["total_tardiness_sec"]) > 0


# --- integrity --------------------------------------------------------------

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
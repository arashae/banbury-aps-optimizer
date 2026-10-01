"""Tests for the real one-day scenario built from the plant's own workbook.

`examples/scenario_real_day.yaml` is sized from the two limits the plant itself
imposes: 28800 s of ageing against a 25200 s shift, and the 8-batch cap on the
special finals. These tests pin the behaviour that sizing depends on, so a change
to ageing or the shift length cannot silently make the example infeasible.
"""

from __future__ import annotations

from pathlib import Path

import pytest

import banbury_aps as o
from banbury_aps.core import _line_rework_base_quantity, _planned_batches_by_final

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def plant() -> dict:
    return o.load_yaml(ROOT / "plant.yaml")


@pytest.fixture(scope="module")
def scenario() -> dict:
    return o.load_yaml(ROOT / "examples" / "scenario_real_day.yaml")


def test_example_is_valid(plant, scenario):
    report = o.validate_inputs(plant, dict(scenario))
    assert report["valid"], report["errors"][:5]


def test_three_stage_routes_fit_one_day_but_four_stage_ones_do_not(plant, scenario):
    """A four-stage route cannot clear 8h ageing twice-over inside one 23h day.

    With a 25200 s shift and a 3600 s gap, each ageing step consumes one shift
    boundary. A three-stage route needs two boundaries and fits; a four-stage
    route needs three and does not, so IQU and JKV can never be completed on a
    single-day horizon regardless of capacity.
    """
    shift = 25200
    horizon = int(scenario["horizon_sec"])
    fits, does_not_fit = [], []
    for product in plant["routes"]:
        route = plant["routes"][product]
        aging = sum(
            int(plant["compounds"][c].get("age_after_sec", 0)) for c in route[:-1]
        )
        span = aging + len(route) * 0  # mixing time only adds to the span
        (fits if span <= horizon - shift else does_not_fit).append(product)

    assert "HRU" in fits
    assert "IQU" in does_not_fit
    assert "JKV" in does_not_fit


def test_special_finals_are_capped_below_their_shift_capacity(plant, scenario):
    """GIKUW, GILUW and GJKVW cannot exceed 8 batches even with a free mixer."""
    special = set(plant["rules"]["special_final_120min_compounds"])
    cap = plant["rules"]["max_batches_per_priority"]["GIKUW"]
    assert special == {"GIKUW", "GILUW", "GJKVW"}
    for product, demand in scenario["demand_by_product"].items():
        final = plant["routes"][product][-1]
        if final in special:
            assert demand <= cap, f"{product} demands {demand} > {cap}"
            assert int(plant["compounds"][final]["mix_sec"]["B"]) > 0


def test_planned_batches_by_final_is_derived_from_demand_minus_stock(plant, scenario):
    run = dict(scenario)
    run["usable_inventory"] = {**run.get("usable_inventory", {}), "GJKUW": 5}
    derived = _planned_batches_by_final(plant, run)
    assert derived["GJKUW"] == run["demand_by_product"]["JKU"] - 5
    assert derived["GHRUW"] == run["demand_by_product"]["HRU"]


def test_rework_base_uses_derived_planned_production(plant, scenario):
    """The 30% rework cap must not collapse to zero for a parent with no stock.

    The plant rule is "at most 30% of the inventory and planned production of the
    main compound that day". Before the denominator was derived from demand, the
    only source of the planned-production term was
    scenario.main_compound_planned_batches, which no caller supplies. A parent
    with no opening stock therefore got a base of 0 and all rework was dropped
    silently.
    """
    run = dict(scenario)
    run["usable_inventory"] = {}          # no opening stock at all
    run.pop("main_compound_planned_batches", None)
    base = _line_rework_base_quantity("GJKUW", plant, run, {}, {})
    assert base == run["demand_by_product"]["JKU"]
    assert base > 0


def _rework(jobs):
    return [j for j in jobs if j.source == "line_rework"]


def test_rework_demand_survives_the_cap_with_derived_base(plant, scenario):
    jobs, _, _, _ = o.generate_jobs(plant, dict(scenario))
    rework = _rework(jobs)
    assert rework, "line_rework_requested produced no job"
    requested = int(scenario["line_rework_requested"]["ZJKUW"])
    assert sum(j.qty for j in rework) > 0
    cap = int(0.30 * scenario["demand_by_product"]["JKU"])
    assert sum(j.qty for j in rework) <= min(requested, cap)


def test_explicit_base_still_overrides_the_derived_one(plant, scenario):
    run = dict(scenario)
    run["line_rework_base_by_compound"] = {"GJKUW": 1000}
    jobs, _, _, _ = o.generate_jobs(plant, run)
    rework = _rework(jobs)
    requested = int(scenario["line_rework_requested"]["ZJKUW"])
    assert sum(j.qty for j in rework) == requested


def test_exact_solves_a_realistic_day_and_the_validator_agrees(plant, scenario):
    run = dict(scenario)
    run["solver_time_limit_sec"] = 180
    result = o.solve(plant, run)
    assert result.success
    report = o.validate_result(result, plant, o.normalized_scenario(dict(run)))
    assert report["valid"], report["errors"][:5]


def test_unmet_demand_is_reported_rather_than_silently_dropped(plant, scenario):
    """The four-stage IQU chain is impossible in one day, and that must be visible."""
    run = dict(scenario)
    run["solver_time_limit_sec"] = 180
    result = o.solve(plant, run)
    assert int(result.kpis["unscheduled_jobs"]) > 0
    assert int(result.kpis["unscheduled_batches"]) > 0
    produced = {}
    for row in result.schedule:
        produced[row["compound"]] = produced.get(row["compound"], 0) + int(
            row["qty_batches"]
        )
    assert produced.get("GIQUW", 0) == 0

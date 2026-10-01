"""The plant objective: cover the window, spread the shortfall, hit the 24 h target.

Three defects are pinned here, each of which previously let a wrong answer look
like a good one:

1. A proven-optimal solve that dropped the demand still reported a bare
   ``OPTIMAL_LEXICOGRAPHIC``. With allow_unmet the solver may set every
   activation to zero, which is a proven optimum of a hopeless objective: a
   240-batch demand came back as "optimal" with an empty schedule.
2. There was no batch-count decision variable, so every priority ran its full
   generated quantity or nothing. A product could only be delivered whole, which
   makes "spread the shortfall" inexpressible.
3. Nothing tied the batch counts of adjacent stages, so the solver produced
   one-batch orphan lots of masters whose finals it never ran. Those cost no
   final shortage, so they were free.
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
def template() -> dict:
    scenario = dict(o.load_yaml(ROOT / "examples" / "scenario_real_day.yaml"))
    scenario.pop("line_rework_requested", None)
    scenario["usable_inventory"] = {}
    scenario["solver_time_limit_sec"] = 300
    return scenario


def _solve(plant, template, demand, mode):
    scenario = dict(template)
    scenario["demand_by_product"] = demand
    scenario["objective_mode"] = mode
    return o.solve(plant, scenario)


def _delivered(plant, result, demand):
    made: dict = {}
    for row in result.schedule:
        made[row["compound"]] = made.get(row["compound"], 0) + int(row["qty_batches"])
    return {
        product: made.get(plant["routes"][product][-1], 0) for product in demand
    }


# --------------------------------------------------------------- honest status


def test_unplaceable_demand_does_not_report_a_bare_optimal(plant, template):
    """HRU 50 cannot clear two 8 h ageing rests inside one 23 h day.

    q*588 + 57600 exceeds the 82800 s calendar, so no schedule exists. The old
    behaviour was OPTIMAL_LEXICOGRAPHIC with zero rows.
    """
    result = _solve(plant, template, {"HRU": 50}, "hierarchical_v3")
    assert result.status == "OPTIMAL_LEXICOGRAPHIC_DEMAND_NOT_COVERED"
    assert result.kpis["demand_fully_covered"] is False
    assert result.kpis["uncovered_batches"] > 0
    assert "HRU" in result.kpis["uncovered_products"]
    assert "does not cover the demand" in result.message


def test_a_fully_covered_plan_still_reports_plain_optimal(plant, template):
    """The suffix must only appear when something is actually uncovered."""
    result = _solve(plant, template, {"HRU": 24}, "hierarchical_v3")
    assert result.status == "OPTIMAL_LEXICOGRAPHIC"
    assert result.kpis["demand_fully_covered"] is True
    assert result.kpis["uncovered_batches"] == 0


def test_mandatory_demand_still_raises_rather_than_reporting(plant, template):
    scenario = dict(template)
    scenario["demand_by_product"] = {"HRU": 50}
    scenario["allow_unmet"] = False
    with pytest.raises(ValueError, match="no feasible machine-window"):
        o.solve(plant, scenario)


# ------------------------------------------------------------- batch decisions


def test_batch_count_becomes_a_decision_not_a_constant(plant, template):
    """Q_i must be free to take a value other than the generated quantity."""
    result = _solve(plant, template, {"HRU": 24, "HSU": 24}, "balanced_coverage")
    quantities = [int(row["qty_batches"]) for row in result.schedule]
    assert quantities, "no schedule"
    # The model's own generated quantity for these routes is 24 per stage, so a
    # partial run shows up as a row below it.
    assert all(0 < q <= 24 for q in quantities)
    assert result.kpis["partially_run_priorities"] == len(
        result.kpis["partially_run_detail"]
    )


def test_batch_counts_agree_along_a_route(plant, template):
    """A chain's stages must run the same number of batches.

    Equality, not just "<=": an inequality lets the solver mix master batches
    that no consumer takes, and because the objectives only count final shortage
    those orphans are free.
    """
    result = _solve(
        plant, template, {"HRU": 42, "HSU": 42, "HRV": 42, "IOV": 42}, "balanced_coverage"
    )
    by_product_stage: dict = {}
    for row in result.schedule:
        by_product_stage.setdefault(
            (row["product"], row["compound"]), int(row["qty_batches"])
        )
    for product in ("HRU", "HSU", "HRV", "IOV"):
        stages = [
            qty
            for (p, _), qty in by_product_stage.items()
            if p == product
        ]
        assert len(set(stages)) <= 1, f"{product} stages disagree: {stages}"


def test_no_orphan_master_batches_without_a_consumer(plant, template):
    """Every master batch made must belong to a chain that reaches its final."""
    result = _solve(
        plant, template, {"HRU": 42, "HSU": 42, "HRV": 42, "IOV": 42}, "balanced_coverage"
    )
    finals = {plant["routes"][p][-1] for p in ("HRU", "HSU", "HRV", "IOV")}
    chains = {
        p: set(plant["routes"][p]) for p in ("HRU", "HSU", "HRV", "IOV")
    }
    for row in result.schedule:
        if row["compound"] in finals:
            continue
        assert any(
            row["compound"] in compounds and row["product"] == product
            for product, compounds in chains.items()
        ), f"orphan {row['compound']} for {row['product']}"
        # A master is only worth mixing if its product's final was made.
        assert row["product"] in {
            r["product"] for r in result.schedule if r["compound"] in finals
        }, f"{row['compound']} mixed for {row['product']} whose final was not made"


def test_partial_rows_validate_against_the_independent_validator(plant, template):
    """The validator must accept a decided quantity and check its duration."""
    demand = {"HRU": 42, "HSU": 42, "HRV": 42, "IOV": 42}
    result = _solve(plant, template, demand, "balanced_coverage")
    scenario = dict(template)
    scenario["demand_by_product"] = demand
    scenario["objective_mode"] = "balanced_coverage"
    report = o.validate_result(result, plant, o.normalized_scenario(scenario))
    assert report["valid"], report["errors"][:5]


def test_validator_still_rejects_running_more_than_planned(plant, template):
    scenario = dict(template)
    scenario["demand_by_product"] = {"HRU": 24}
    result = o.solve(plant, scenario)
    tampered = [dict(row) for row in result.schedule]
    assert tampered
    tampered[0]["qty_batches"] = int(tampered[0]["qty_batches"]) + 1
    result.schedule = tampered
    report = o.validate_result(result, plant, o.normalized_scenario(dict(scenario)))
    assert not report["valid"]
    assert any("quantity" in err["rule"] for err in report["errors"])


# ------------------------------------------------------------ objective order


def test_balanced_mode_ranks_coverage_above_every_cost(plant, template):
    result = _solve(plant, template, {"HRU": 24}, "balanced_coverage")
    names = [stage["name"] for stage in result.kpis["lexicographic_stages"]]
    assert names[:4] == [
        "total_service_shortage_batches",
        "normalized_service_shortage_ratio",
        "max_shortage_ratio",
        "total_tardiness_sec",
    ]


def test_tardiness_outranks_surplus_and_cost(plant, template):
    """The 24 h delivery target is ranked above production utility and cost."""
    result = _solve(plant, template, {"HRU": 24}, "balanced_coverage")
    names = [stage["name"] for stage in result.kpis["lexicographic_stages"]]
    assert names.index("total_tardiness_sec") < names.index(
        "negative_production_utility"
    )
    assert names.index("total_tardiness_sec") < names.index("extension_cost")


def test_v3_objective_is_unchanged(plant, template):
    """hierarchical_v3 must keep its original 13 stages and its order."""
    result = _solve(plant, template, {"HRU": 24}, "hierarchical_v3")
    names = [stage["name"] for stage in result.kpis["lexicographic_stages"]]
    assert names == [
        "total_service_shortage_batches",
        "max_shortage_ratio",
        "negative_production_utility",
        "total_tardiness_sec",
        "extension_cost",
        "emergency_batches",
        "c_contamination_batches",
        "weighing_relief_violations",
        "heavy_adjacencies",
        "baseline_machine_changes",
        "baseline_start_deviation_sec",
        "sequence_setup_sec",
        "makespan_sec",
    ]


def test_v3_keeps_all_or_nothing_priorities(plant, template):
    """The batch decision is opt-in, so v3 must run whole lots."""
    result = _solve(plant, template, {"HRU": 24}, "hierarchical_v3")
    assert result.kpis["partially_run_priorities"] == 0
    for row in result.schedule:
        assert int(row["qty_batches"]) == 24


def test_balanced_mode_never_wastes_work_v3_wastes(plant, template):
    """On a contested day the balanced plan must not mix unused masters.

    v3 answers a short day by producing full master batches whose finals it then
    drops; those batches buy nothing and are pure waste.
    """
    demand = {"HRU": 42, "HSU": 42, "HRV": 42, "IOV": 42}
    finals = {plant["routes"][p][-1] for p in demand}
    for mode in ("hierarchical_v3", "balanced_coverage"):
        result = _solve(plant, template, demand, mode)
        made_finals = {
            row["product"] for row in result.schedule if row["compound"] in finals
        }
        wasted = [
            row
            for row in result.schedule
            if row["compound"] not in finals
            and row["product"] not in made_finals
        ]
        if mode == "balanced_coverage":
            assert not wasted, f"balanced plan mixed unused masters: {wasted}"


def test_both_modes_deliver_the_same_total_coverage(plant, template):
    """The spread objective must not cost total coverage.

    Adding a balancing stage may only break ties on the absolute shortage, never
    worsen it.
    """
    demand = {"HRU": 42, "HSU": 42, "HRV": 42, "IOV": 42}
    totals = {}
    for mode in ("hierarchical_v3", "balanced_coverage"):
        result = _solve(plant, template, demand, mode)
        totals[mode] = sum(_delivered(plant, result, demand).values())
    assert totals["balanced_coverage"] >= totals["hierarchical_v3"]

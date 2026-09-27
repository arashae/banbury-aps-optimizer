from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from banbury_aps.capacity_policy import expand_shift_tiers, overtime_tier_usage
from banbury_aps.core import Job
from banbury_aps.objective_policy import hierarchical_objective, mark_service_jobs, service_shortage
from banbury_aps.preprocess import normalized_scenario
from banbury_aps.scenario_policy import order_shared_inventory_consumers, prepare_operational_scenario


def _job(job_id, product, qty, stage, count, compound="X", compound_type="Final"):
    return Job(
        id=job_id, compound=compound, qty=qty, product=product,
        stage_index=stage, stage_count=count, compound_type=compound_type, source="route",
    )


def test_service_shortage_does_not_double_count_upstream_stages():
    jobs = {
        "P__S1": _job("P__S1", "P", 10, 0, 2, compound="M1", compound_type="Master 1"),
        "P__S2": _job("P__S2", "P", 10, 1, 2),
        "Q__S2": _job("Q__S2", "Q", 5, 1, 2),
    }
    marked = mark_service_jobs(
        [{"job_id": "P__S1", "product": "P", "qty": 10},
         {"job_id": "P__S2", "product": "P", "qty": 10},
         {"job_id": "Q__S2", "product": "Q", "qty": 5}],
        jobs,
    )
    metrics = service_shortage(marked, {"demand_by_product": {"P": 20, "Q": 10}})
    assert metrics["demand_shortage_batches"] == 15
    assert metrics["shortage_by_product"] == {"P": 10, "Q": 5}


def test_customer_service_cannot_be_bought_off_by_lower_level_kpis():
    job = _job("P__S1", "P", 20, 0, 1)
    jobs = {"P__S1": job}
    scenario = {"demand_by_product": {"P": 20}}
    plant = {"rules": {}}
    one_batch_short = hierarchical_objective(
        [], [{"job_id": "P__S1", "product": "P", "qty": 1}], jobs, plant, scenario
    )
    served_late = hierarchical_objective(
        [{"job_id": "P__S1", "machine": "A", "end_sec": 999999, "tardiness_sec": 999999}],
        [], jobs, plant, scenario,
    )
    assert served_late.key < one_batch_short.key


def test_route_safe_surplus_is_not_counted_as_service_shortage():
    jobs = {"P__S1": _job("P__S1", "P", 30, 0, 1)}
    scenario = {
        "demand_by_product": {"P": 20},
        "_service_demand_by_product": {"P": 20},
        "production_utility_policy": {
            "target_surplus_by_product": {"P": 5},
            "surplus_to_target_value": 0.25,
            "surplus_beyond_target_value": 0.05,
        },
    }
    audit = hierarchical_objective(
        [{"job_id": "P__S1", "machine": "A", "end_sec": 10}],
        [], jobs, {"rules": {}}, scenario,
    )
    assert audit.metrics["total_service_shortage_batches"] == 0
    assert audit.metrics["surplus_to_target_batches"] == 5
    assert audit.metrics["surplus_beyond_target_batches"] == 5
    assert audit.metrics["production_utility"] == pytest.approx(1.5)


def test_route_safe_surplus_policy_expands_complete_demand_target():
    scenario = {
        "horizon_sec": 86400, "shifts": {}, "demand_by_product": {"P": 10},
        "production_utility_policy": {
            "enabled": True, "max_production_multiplier": 2.0,
            "target_surplus_by_product": {"P": 5},
        },
    }
    prepared = prepare_operational_scenario(scenario)
    assert prepared["_service_demand_by_product"] == {"P": 10}
    assert prepared["demand_by_product"] == {"P": 20}


def _extension_scenario():
    return {
        "horizon_sec": 57600,
        "shifts": {"A": [{"start_sec": 0, "end_sec": 25200}, {"start_sec": 28800, "end_sec": 54000}]},
        "machine_downtime": {"A": []},
        "shift_extension_policy": {"enabled": True, "tiers": [
            {"extra_sec": 0, "cost": 0, "label": "420"},
            {"extra_sec": 1200, "cost": 10, "label": "440"},
            {"extra_sec": 2400, "cost": 30, "label": "460"},
            {"extra_sec": 3600, "cost": 60, "label": "480"},
        ]},
    }


def test_shift_extension_uses_smallest_420_440_460_480_tier():
    expanded = expand_shift_tiers(_extension_scenario())
    cost, detail = overtime_tier_usage(
        [{"machine": "A", "shift_index": 0, "start_sec": 25000, "end_sec": 26100}], expanded
    )
    assert cost == 10
    assert detail["used_shifts"][0]["tier_label"] == "440"


def test_shared_inventory_order_is_priority_then_due_then_original_order():
    scenario = {
        "horizon_sec": 86400, "default_due_sec": 86400,
        "demand_by_product": {"HTU": 12, "ILU": 10, "IRU": 6},
        "due_by_product_sec": {"HTU": 20000, "ILU": 10000, "IRU": 15000},
        "product_priority": {"HTU": 100, "ILU": 0, "IRU": 0},
    }
    assert list(order_shared_inventory_consumers(scenario)["demand_by_product"]) == ["HTU", "ILU", "IRU"]


def test_usable_final_inventory_counts_toward_customer_service():
    jobs = {"P__S1": _job("P__S1", "P", 15, 0, 1, compound="FINAL")}
    scenario = {"demand_by_product": {"P": 20}, "usable_inventory": {"FINAL": 5}}
    audit = hierarchical_objective(
        [{"job_id": "P__S1", "machine": "A", "end_sec": 10}],
        [], jobs, {"rules": {}, "routes": {"P": ["MASTER", "FINAL"]}}, scenario,
    )
    assert audit.metrics["total_service_shortage_batches"] == 0
    assert audit.metrics["usable_final_inventory_by_product"] == {"P": 5}
    assert audit.metrics["scheduled_final_by_product"] == {"P": 15}


def test_unscheduled_direct_requirement_is_not_hidden_by_routed_schedule():
    jobs = {"P__S1": _job("P__S1", "P", 20, 0, 1)}
    audit = hierarchical_objective(
        [{"job_id": "P__S1", "machine": "A", "end_sec": 10}],
        [{"job_id": "DIRECT__X", "product": "DIRECT:X", "qty": 3}],
        jobs, {"rules": {}}, {"demand_by_product": {"P": 20}},
    )
    assert audit.metrics["direct_shortage_batches"] == 3
    assert audit.metrics["total_service_shortage_batches"] == 3


def test_master2_relief_is_required_only_between_two_heavy_masters():
    jobs = {
        "H1": _job("H1", "P", 1, 0, 1, compound="H1", compound_type="Master 1"),
        "S": _job("S", "P", 1, 0, 1, compound="S", compound_type="Master 1"),
        "H2": _job("H2", "P", 1, 0, 1, compound="H2", compound_type="Master 1"),
        "M2": _job("M2", "P", 1, 0, 1, compound="M2", compound_type="Master 2"),
    }
    plant = {"rules": {"weighing_heavy_masters": ["H1", "H2"], "weighing_semi_heavy_masters": ["S"]}}
    without_relief = hierarchical_objective(
        [{"job_id": "H1", "machine": "A", "start_sec": 0, "end_sec": 1},
         {"job_id": "S", "machine": "A", "start_sec": 2, "end_sec": 3},
         {"job_id": "H2", "machine": "A", "start_sec": 4, "end_sec": 5}],
        [], jobs, plant, {"demand_by_product": {"P": 0}},
    )
    with_relief = hierarchical_objective(
        [{"job_id": "H1", "machine": "A", "start_sec": 0, "end_sec": 1},
         {"job_id": "M2", "machine": "A", "start_sec": 2, "end_sec": 3},
         {"job_id": "H2", "machine": "A", "start_sec": 4, "end_sec": 5}],
        [], jobs, plant, {"demand_by_product": {"P": 0}},
    )
    assert without_relief.metrics["weighing_relief_violations"] == 1
    assert with_relief.metrics["weighing_relief_violations"] == 0

from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from banbury_aps.capacity_policy import expand_shift_tiers, overtime_tier_usage
from banbury_aps.core import Job
from banbury_aps.objective_policy import (
    hierarchical_objective,
    mark_service_jobs,
    service_shortage,
)
from banbury_aps.preprocess import normalized_scenario
from banbury_aps.scenario_policy import (
    order_shared_inventory_consumers,
    prepare_operational_scenario,
)


def _job(job_id, product, qty, stage, count):
    return Job(
        id=job_id,
        compound="X",
        qty=qty,
        product=product,
        stage_index=stage,
        stage_count=count,
        compound_type="Final",
        source="route",
    )


def test_service_shortage_does_not_double_count_upstream_stages():
    jobs = {
        "P__S1__X__L1": _job("P__S1__X__L1", "P", 10, 0, 2),
        "P__S2__Y__L1": _job("P__S2__Y__L1", "P", 10, 1, 2),
        "Q__S2__Y__L1": _job("Q__S2__Y__L1", "Q", 5, 1, 2),
    }
    raw = [
        {"job_id": "P__S1__X__L1", "product": "P", "qty": 10},
        {"job_id": "P__S2__Y__L1", "product": "P", "qty": 10},
        {"job_id": "Q__S2__Y__L1", "product": "Q", "qty": 5},
    ]
    marked = mark_service_jobs(raw, jobs)
    metrics = service_shortage(
        marked, {"demand_by_product": {"P": 20, "Q": 10}}
    )

    assert metrics["demand_shortage_batches"] == 15
    assert metrics["shortage_by_product"] == {"P": 10, "Q": 5}
    assert metrics["max_shortage_ratio"] == pytest.approx(0.5)


def test_hierarchical_shortage_cannot_be_bought_off_by_lower_level_kpis():
    jobs = {
        "P__S1__X__L1": _job("P__S1__X__L1", "P", 1, 0, 1),
    }
    scenario = {"demand_by_product": {"P": 20}}
    plant = {"rules": {"avoid_consecutive_on_A": []}}

    one_batch_short = hierarchical_objective(
        [],
        [{"job_id": "P__S1__X__L1", "product": "P", "qty": 1}],
        jobs,
        plant,
        scenario,
    )
    huge_lateness_but_no_shortage = hierarchical_objective(
        [{"job_id": "unused", "machine": "A", "end_sec": 999999, "tardiness_sec": 999999}],
        [],
        jobs,
        plant,
        scenario,
    )

    assert huge_lateness_but_no_shortage.key < one_batch_short.key


def _extension_scenario():
    return {
        "horizon_sec": 57600,
        "shifts": {
            "A": [
                {"start_sec": 0, "end_sec": 25200},
                {"start_sec": 28800, "end_sec": 54000},
            ]
        },
        "machine_downtime": {"A": []},
        "shift_extension_policy": {
            "enabled": True,
            "tiers": [
                {"extra_sec": 0, "cost": 0, "label": "420"},
                {"extra_sec": 1200, "cost": 10, "label": "440"},
                {"extra_sec": 2400, "cost": 30, "label": "460"},
                {"extra_sec": 3600, "cost": 60, "label": "480"},
            ],
        },
    }


def test_shift_extension_uses_smallest_420_440_460_480_tier():
    scenario = _extension_scenario()
    expanded = expand_shift_tiers(scenario)
    assert expanded["shifts"]["A"][0]["end_sec"] == 28800

    schedule = [{"machine": "A", "shift_index": 0, "start_sec": 25000, "end_sec": 26100}]
    cost, detail = overtime_tier_usage(schedule, expanded)
    assert cost == 10
    assert detail["used_shifts"][0]["tier_label"] == "440"


def test_shift_extension_maps_downtime_split_window_back_to_nominal_shift():
    scenario = _extension_scenario()
    scenario["machine_downtime"] = {"A": [{"start_sec": 10000, "end_sec": 12000}]}
    prepared = expand_shift_tiers(scenario)
    normalized = normalized_scenario(prepared)

    # Downtime splits nominal shift 0 into effective indexes 0 and 1. A job in the
    # post-downtime segment must still be charged against nominal shift 0.
    assert len(normalized["shifts"]["A"]) >= 3
    schedule = [
        {
            "job_id": "POST_DOWNTIME",
            "machine": "A",
            "shift_index": 1,
            "start_sec": 25000,
            "end_sec": 26100,
        }
    ]
    cost, detail = overtime_tier_usage(schedule, prepared)
    assert cost == 10
    assert detail["used_shifts"][0]["nominal_shift_index"] == 0
    assert detail["used_shifts"][0]["effective_shift_indices"] == [1]


def test_shared_inventory_order_is_priority_then_due_then_original_order():
    scenario = {
        "horizon_sec": 86400,
        "default_due_sec": 86400,
        "demand_by_product": {"HTU": 12, "ILU": 10, "IRU": 6},
        "due_by_product_sec": {"HTU": 20000, "ILU": 10000, "IRU": 15000},
        "product_priority": {"HTU": 100, "ILU": 0, "IRU": 0},
    }
    prepared = order_shared_inventory_consumers(scenario)
    assert list(prepared["demand_by_product"]) == ["HTU", "ILU", "IRU"]


def test_coverage_policy_fails_fast_until_route_safe_surplus_generation_exists():
    scenario = {
        "horizon_sec": 86400,
        "shifts": {},
        "demand_by_product": {},
        "coverage_policy": {"enabled": True, "target_days": 2.0},
    }
    with pytest.raises(ValueError, match="not yet route-safe"):
        prepare_operational_scenario(scenario)

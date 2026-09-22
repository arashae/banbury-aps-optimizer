from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from banbury_aps.core import Job
from banbury_aps.objective_policy import service_shortage
from banbury_aps.service_accounting import (
    allocated_final_inventory_equivalents,
    assert_solver_service_accounting_supported,
    scheduled_final_equivalents,
)


def _final_job(job_id, product, compound, qty):
    return Job(
        id=job_id,
        compound=compound,
        qty=qty,
        product=product,
        stage_index=0,
        stage_count=1,
        compound_type="Final",
        source="route",
        mandatory=False,
    )


def test_shared_final_inventory_is_not_credited_twice():
    plant = {
        "routes": {"P1": ["F"], "P2": ["F"]},
        "route_stage_coefficients": {},
    }
    p2_job = _final_job("P2__F__L1", "P2", "F", 5)
    jobs = {p2_job.id: p2_job}
    scenario = {
        "_service_demand_by_product": {"P1": 5, "P2": 5},
        "demand_by_product": {"P1": 5, "P2": 5},
        "usable_inventory": {"F": 5},
    }

    allocated = allocated_final_inventory_equivalents(jobs, plant, scenario)
    assert allocated == {"P1": 5.0, "P2": 0.0}

    shortage = service_shortage(
        [], scenario, schedule=[], jobs_by_id=jobs, plant=plant
    )
    assert shortage["shortage_by_product"] == {"P1": 0.0, "P2": 5.0}
    assert shortage["total_service_shortage_batches"] == 5.0

    schedule = [{"job_id": p2_job.id}]
    shortage = service_shortage(
        [], scenario, schedule=schedule, jobs_by_id=jobs, plant=plant
    )
    assert shortage["total_service_shortage_batches"] == 0.0


def test_final_stage_coefficient_is_converted_to_customer_equivalents():
    plant = {
        "routes": {"P": ["F"]},
        "route_stage_coefficients": {"P": {"F": 0.5}},
    }
    job = _final_job("P__F__L1", "P", "F", 3)
    jobs = {job.id: job}
    scenario = {
        "_service_demand_by_product": {"P": 10},
        "demand_by_product": {"P": 10},
        "usable_inventory": {"F": 2},
    }

    allocated = allocated_final_inventory_equivalents(jobs, plant, scenario)
    produced = scheduled_final_equivalents(
        [{"job_id": job.id}], jobs, plant
    )
    assert allocated == {"P": 4.0}
    assert produced == {"P": 6.0}

    shortage = service_shortage(
        [],
        scenario,
        schedule=[{"job_id": job.id}],
        jobs_by_id=jobs,
        plant=plant,
    )
    assert shortage["service_available_by_product"] == {"P": 10.0}
    assert shortage["total_service_shortage_batches"] == 0.0


def test_direct_shortage_uses_canonical_job_quantity_not_output_row_payload():
    direct = Job(
        id="DIRECT__X__L1",
        compound="X",
        qty=2,
        product="DIRECT:X",
        stage_index=0,
        stage_count=1,
        compound_type="Master 1",
        source="direct",
        mandatory=False,
    )
    jobs = {direct.id: direct}
    scenario = {
        "_service_demand_by_product": {},
        "demand_by_product": {},
    }
    tampered = [
        {
            "job_id": direct.id,
            "product": "DIRECT:X",
            "compound": "X",
            "qty": 999,
        }
    ]

    shortage = service_shortage(
        tampered,
        scenario,
        schedule=[],
        jobs_by_id=jobs,
        plant={"routes": {}},
    )
    assert shortage["direct_shortage_batches"] == 2.0
    assert shortage["total_service_shortage_batches"] == 2.0


def test_solver_guard_rejects_shared_positive_final_inventory_until_native_parity():
    plant = {
        "routes": {"P1": ["F"], "P2": ["F"]},
        "route_stage_coefficients": {},
    }
    scenario = {
        "_service_demand_by_product": {"P1": 5, "P2": 5},
        "demand_by_product": {"P1": 5, "P2": 5},
        "usable_inventory": {"F": 1},
    }
    with pytest.raises(ValueError, match="shared by multiple demanded products"):
        assert_solver_service_accounting_supported(plant, scenario)


def test_solver_guard_rejects_nonunit_final_coefficient_until_native_parity():
    plant = {
        "routes": {"P": ["F"]},
        "route_stage_coefficients": {"P": {"F": 0.5}},
    }
    scenario = {
        "_service_demand_by_product": {"P": 5},
        "demand_by_product": {"P": 5},
        "usable_inventory": {},
    }
    with pytest.raises(ValueError, match="unit Final-stage route coefficient"):
        assert_solver_service_accounting_supported(plant, scenario)

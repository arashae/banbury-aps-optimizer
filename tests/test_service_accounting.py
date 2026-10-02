from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from banbury_aps.core import Job, is_route_final_job
from banbury_aps.objective_policy import service_shortage
from banbury_aps.service_accounting import (
    allocated_final_inventory_equivalents,
    final_stage_coefficient,
    generated_final_compound_batches_by_product,
    scheduled_final_equivalents,
    scheduled_final_equivalents_by_checkpoint,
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


def test_route_position_does_not_turn_master_into_customer_final():
    master = Job(
        id="P__S2__M2__L1", compound="M2", qty=4, product="P",
        stage_index=1, stage_count=2, compound_type="Master 2", source="route",
    )
    assert not is_route_final_job(master)
    assert not generated_final_compound_batches_by_product({master.id: master})
    with pytest.raises(ValueError, match="not typed as Final"):
        final_stage_coefficient(
            "P", {"routes": {"P": ["M2"]}, "compounds": {"M2": {"type": "Master 2"}}}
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


def test_checkpoint_service_uses_ready_after_age_not_only_end_time():
    plant = {
        "routes": {"P": ["F"]},
        "route_stage_coefficients": {},
    }
    job = _final_job("P__F__L1", "P", "F", 4)
    job.age_after_sec = 100
    jobs = {job.id: job}
    schedule = [{"job_id": job.id, "end_sec": 1000}]

    assert scheduled_final_equivalents_by_checkpoint(
        schedule, jobs, plant, 1099
    ) == {}
    assert scheduled_final_equivalents_by_checkpoint(
        schedule, jobs, plant, 1100
    ) == {"P": 4.0}


def test_checkpoint_service_does_not_double_credit_duplicate_rows():
    plant = {
        "routes": {"P": ["F"]},
        "route_stage_coefficients": {},
    }
    job = _final_job("P__F__L1", "P", "F", 4)
    jobs = {job.id: job}
    schedule = [
        {"job_id": job.id, "ready_after_age_sec": 900},
        {"job_id": job.id, "ready_after_age_sec": 950},
    ]

    assert scheduled_final_equivalents_by_checkpoint(
        schedule, jobs, plant, 1000
    ) == {"P": 4.0}


def test_checkpoint_service_uses_first_valid_duplicate_row_as_canonical():
    plant = {
        "routes": {"P": ["F"]},
        "route_stage_coefficients": {},
    }
    job = _final_job("P__F__L1", "P", "F", 4)
    jobs = {job.id: job}
    schedule = [
        {"job_id": job.id, "ready_after_age_sec": 1200},
        {"job_id": job.id, "ready_after_age_sec": 900},
    ]

    assert scheduled_final_equivalents_by_checkpoint(
        schedule, jobs, plant, 1000
    ) == {}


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


def test_schedule_aware_standalone_service_shortage_fails_without_canonical_jobs():
    scenario = {
        "demand_by_product": {"P1": 5, "P2": 5},
        "usable_inventory": {"F": 5},
    }
    plant = {"routes": {"P1": ["F"], "P2": ["F"]}}

    with pytest.raises(ValueError, match="schedule-aware service_shortage requires"):
        service_shortage(
            [],
            scenario,
            schedule=[{"job_id": "P2__F__L1", "product": "P2"}],
            plant=plant,
        )


def test_partial_canonical_context_fails_instead_of_falling_back():
    scenario = {"demand_by_product": {"P": 1}}
    job = _final_job("P__F__L1", "P", "F", 1)

    with pytest.raises(ValueError, match="canonical context is incomplete"):
        service_shortage([], scenario, jobs_by_id={job.id: job})

    with pytest.raises(ValueError, match="canonical context is incomplete"):
        service_shortage([], scenario, plant={"routes": {"P": ["F"]}})


def test_legacy_unscheduled_only_mode_remains_available_without_schedule():
    scenario = {"demand_by_product": {"P": 10}}
    shortage = service_shortage(
        [
            {
                "job_id": "P__FINAL__L1",
                "product": "P",
                "qty": 3,
                "is_service_job": True,
            }
        ],
        scenario,
    )
    assert shortage["shortage_by_product"] == {"P": 3.0}
    assert shortage["total_service_shortage_batches"] == 3.0

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from banbury_aps.core import Job
from banbury_aps.heuristic import (
    _choose_constructive_candidate,
    _service_critical_indices,
)


def _job(job_id, product, qty, stage, count, compound, source="route"):
    return Job(
        id=job_id,
        compound=compound,
        qty=qty,
        product=product,
        stage_index=stage,
        stage_count=count,
        compound_type="Final" if stage == count - 1 else "Master 1",
        source=source,
    )


def test_service_critical_marks_only_demand_final_lots_and_their_predecessors():
    jobs = [
        _job("M1", "P", 10, 0, 2, "MASTER"),
        _job("F1", "P", 11, 1, 2, "FINAL"),
        _job("F2", "P", 4, 1, 2, "FINAL"),
    ]
    predecessors = {0: [], 1: [0], 2: []}
    plant = {"routes": {"P": ["MASTER", "FINAL"]}}
    scenario = {
        "_service_demand_by_product": {"P": 10},
        "demand_by_product": {"P": 15},
        "usable_inventory": {},
    }

    critical = _service_critical_indices(
        jobs, predecessors, plant, scenario
    )

    # F1 straddles the 10-batch demand boundary, so the complete lot is protected.
    # Its actual upstream predecessor is protected too. F2 is pure capacity-fill.
    assert critical == {0, 1}


def test_usable_final_inventory_reduces_service_critical_production_requirement():
    jobs = [
        _job("F1", "P", 5, 0, 1, "FINAL"),
        _job("F2", "P", 5, 0, 1, "FINAL"),
    ]
    predecessors = {0: [], 1: []}
    plant = {"routes": {"P": ["FINAL"]}}
    scenario = {
        "_service_demand_by_product": {"P": 10},
        "demand_by_product": {"P": 15},
        "usable_inventory": {"FINAL": 10},
    }

    critical = _service_critical_indices(
        jobs, predecessors, plant, scenario
    )
    assert critical == set()


def test_candidate_selection_never_lets_earlier_surplus_jump_a_ready_service_job():
    # Candidate shape is (placement-key, job-index, best-place), where best-place
    # stores start_sec at position 3. The surplus job can start much earlier, but
    # service must be committed first; gap insertion may backfill surplus later.
    surplus = ((0.0,), 1, ((0.0,), "A", 0, 0.0, 10.0))
    service = ((10.0,), 0, ((10.0,), "A", 0, 100.0, 110.0))

    chosen = _choose_constructive_candidate(
        [surplus, service], {0}, lookahead=10.0
    )
    assert chosen[1] == 0


def test_candidate_selection_keeps_normal_earliest_window_logic_without_service_work():
    early = ((5.0,), 1, ((5.0,), "A", 0, 0.0, 10.0))
    late = ((1.0,), 2, ((1.0,), "A", 0, 100.0, 110.0))

    chosen = _choose_constructive_candidate(
        [early, late], set(), lookahead=10.0
    )
    assert chosen[1] == 1

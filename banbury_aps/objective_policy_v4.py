from __future__ import annotations

from typing import Any, Dict, Mapping, Sequence

from .model_vnext import resolve_horizon_policy
from .objective_policy import (
    ObjectiveAudit,
    _production_utility,
    _sequence_and_emergency_metrics,
    _stability_metrics,
    service_shortage,
)
from .service_accounting import (
    allocated_final_inventory_equivalents,
    scheduled_final_equivalents_by_checkpoint,
    service_demand,
)


def _direct_and_rework_shortage(
    unscheduled: Sequence[Mapping[str, Any]],
    jobs_by_id: Mapping[str, Any],
) -> tuple[float, float]:
    direct = 0.0
    rework = 0.0
    seen = set()
    for row in unscheduled:
        job_id = str(row.get("job_id", ""))
        if not job_id or job_id in seen:
            continue
        seen.add(job_id)
        job = jobs_by_id.get(job_id)
        if job is None:
            continue
        source = str(getattr(job, "source", ""))
        qty = float(getattr(job, "qty", 0) or 0)
        if source == "direct":
            direct += qty
        elif source == "line_rework":
            rework += qty
    return direct, rework


def _service_at_checkpoint(
    schedule: Sequence[Mapping[str, Any]],
    unscheduled: Sequence[Mapping[str, Any]],
    jobs_by_id: Mapping[str, Any],
    plant: Mapping[str, Any],
    scenario: Mapping[str, Any],
    checkpoint_sec: int,
) -> Dict[str, Any]:
    demand = service_demand(scenario)
    inventory = allocated_final_inventory_equivalents(
        jobs_by_id, plant, scenario
    )
    scheduled = scheduled_final_equivalents_by_checkpoint(
        schedule, jobs_by_id, plant, checkpoint_sec
    )
    available = {
        product: float(inventory.get(product, 0.0))
        + float(scheduled.get(product, 0.0))
        for product in demand
    }
    shortage_by_product = {
        product: max(0.0, float(quantity) - available[product])
        for product, quantity in demand.items()
    }
    ratios = {
        product: shortage_by_product[product] / max(1, quantity)
        for product, quantity in demand.items()
    }
    direct, rework = _direct_and_rework_shortage(unscheduled, jobs_by_id)
    return {
        "checkpoint_sec": int(checkpoint_sec),
        "scheduled_final_by_product": scheduled,
        "usable_final_inventory_by_product": inventory,
        "service_available_by_product": available,
        "shortage_by_product": shortage_by_product,
        "demand_shortage_batches": sum(shortage_by_product.values()),
        "direct_shortage_batches": direct,
        "rework_shortage_batches": rework,
        "total_service_shortage_batches": (
            sum(shortage_by_product.values()) + direct + rework
        ),
        "shortage_ratio_by_product": ratios,
        "max_shortage_ratio": max(ratios.values(), default=0.0),
    }


def hierarchical_objective_v4(
    schedule: Sequence[Mapping[str, Any]],
    unscheduled: Sequence[Mapping[str, Any]],
    jobs_by_id: Mapping[str, Any],
    plant: Mapping[str, Any],
    scenario: Mapping[str, Any],
    *,
    overtime_cost: float = 0.0,
) -> ObjectiveAudit:
    """Reviewed service-first objective with explicit post-EOD recovery.

    Order:
      1. service shortage at service horizon
      2. maximum normalized shortage at service horizon
      3. recovery area after service horizon
      4. negative production utility over the full planning horizon
      5+. existing tardiness/extension/operational/stability criteria

    ``hierarchical_v3`` remains untouched for reproducibility. This function is the
    candidate/audit contract for the reviewed next model and can be wired into solver
    dispatch only when the matching exact/search formulation is selected.
    """
    horizons = resolve_horizon_policy(scenario)
    service = _service_at_checkpoint(
        schedule,
        unscheduled,
        jobs_by_id,
        plant,
        scenario,
        horizons.service_horizon_sec,
    )

    recovery_shortage: Dict[int, Dict[str, float]] = {}
    recovery_area = 0.0
    previous = horizons.service_horizon_sec
    demand = service_demand(scenario)
    inventory = service["usable_final_inventory_by_product"]
    for checkpoint in horizons.recovery_checkpoints_sec:
        scheduled = scheduled_final_equivalents_by_checkpoint(
            schedule, jobs_by_id, plant, checkpoint
        )
        by_product = {
            product: max(
                0.0,
                float(quantity)
                - float(inventory.get(product, 0.0))
                - float(scheduled.get(product, 0.0)),
            )
            for product, quantity in demand.items()
        }
        recovery_shortage[int(checkpoint)] = by_product
        recovery_area += (checkpoint - previous) * sum(by_product.values())
        previous = checkpoint

    # Surplus is deliberately evaluated over the full planning horizon. It may never
    # purchase worse service/recovery because it is lexicographically below them.
    all_horizon = service_shortage(
        unscheduled,
        scenario,
        schedule,
        jobs_by_id,
        plant,
    )
    utility = _production_utility(all_horizon, scenario)
    seq = _sequence_and_emergency_metrics(schedule, jobs_by_id, plant)
    stability = _stability_metrics(schedule, scenario)
    tardiness = sum(
        float(row.get("tardiness_sec", 0) or 0) for row in schedule
    )
    makespan = max(
        (float(row.get("end_sec", 0) or 0) for row in schedule), default=0.0
    )

    key = (
        float(service["total_service_shortage_batches"]),
        float(service["max_shortage_ratio"]),
        float(recovery_area),
        -float(utility["production_utility"]),
        float(tardiness),
        float(overtime_cost),
        float(seq["emergency_batches"]),
        float(seq["c_contamination_batches"]),
        float(seq["weighing_relief_violations"]),
        float(seq["heavy_adjacencies"]),
        float(stability["baseline_machine_changes"]),
        float(stability["baseline_start_deviation_sec"]),
        float(seq["sequence_setup_sec"]),
        float(makespan),
    )
    return ObjectiveAudit(
        key=key,
        metrics={
            **service,
            **utility,
            **seq,
            **stability,
            "recovery_area_batch_seconds": float(recovery_area),
            "recovery_shortage_by_checkpoint": recovery_shortage,
            "total_tardiness_sec": float(tardiness),
            "overtime_cost": float(overtime_cost),
            "makespan_sec": float(makespan),
            "objective_mode": "hierarchical_v4",
            "service_horizon_sec": horizons.service_horizon_sec,
            "planning_horizon_sec": horizons.planning_horizon_sec,
        },
    )

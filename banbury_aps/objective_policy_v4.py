from __future__ import annotations

import math
from typing import Any, Dict, Mapping, Sequence

from .model_vnext import resolve_horizon_policy
from .objective_policy import (
    ObjectiveAudit,
    _production_utility,
    _sequence_and_emergency_metrics,
    _stability_metrics,
)
from .service_accounting import (
    allocated_final_inventory_equivalents,
    final_stage_coefficient,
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
    surplus_by_product = {
        product: max(0.0, available[product] - float(quantity))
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
        "surplus_by_product": surplus_by_product,
        "demand_shortage_batches": sum(shortage_by_product.values()),
        "direct_shortage_batches": direct,
        "rework_shortage_batches": rework,
        "total_service_shortage_batches": (
            sum(shortage_by_product.values()) + direct + rework
        ),
        "total_surplus_batches": sum(surplus_by_product.values()),
        "shortage_ratio_by_product": ratios,
        "max_shortage_ratio": max(ratios.values(), default=0.0),
    }


def _ready_time(row: Mapping[str, Any], job: Any) -> float | None:
    try:
        value = float(
            row.get(
                "ready_after_age_sec",
                float(row.get("end_sec", 0) or 0)
                + float(getattr(job, "age_after_sec", 0) or 0),
            )
        )
    except (TypeError, ValueError, OverflowError):
        return None
    return value if math.isfinite(value) and value >= 0 else None


def _exact_recovery_area(
    schedule: Sequence[Mapping[str, Any]],
    jobs_by_id: Mapping[str, Any],
    plant: Mapping[str, Any],
    *,
    shortage_at_service: Mapping[str, float],
    service_horizon_sec: int,
    planning_horizon_sec: int,
) -> tuple[float, Dict[str, float]]:
    """Exact area under the post-service Final-shortage curve."""
    service = float(service_horizon_sec)
    planning = float(planning_horizon_sec)
    if planning <= service:
        return 0.0, {str(p): 0.0 for p in shortage_at_service}

    events: Dict[str, list[tuple[float, float]]] = {
        str(product): [] for product in shortage_at_service
    }
    seen = set()
    for row in schedule:
        job_id = str(row.get("job_id", ""))
        if not job_id or job_id in seen:
            continue
        job = jobs_by_id.get(job_id)
        if job is None:
            continue
        if not (
            str(getattr(job, "source", "")) == "route"
            and int(getattr(job, "stage_index", 0))
            == int(getattr(job, "stage_count", 1)) - 1
        ):
            continue
        product = str(getattr(job, "product", ""))
        if product not in events:
            continue
        ready = _ready_time(row, job)
        if ready is None or ready <= service + 1e-9 or ready > planning + 1e-9:
            continue
        seen.add(job_id)
        quantity = float(getattr(job, "qty", 0) or 0) / final_stage_coefficient(
            product, plant
        )
        if quantity > 0:
            events[product].append((ready, quantity))

    by_product: Dict[str, float] = {}
    total = 0.0
    for product, raw_shortage in shortage_at_service.items():
        remaining = max(0.0, float(raw_shortage))
        previous = service
        area = 0.0
        for ready, quantity in sorted(events.get(str(product), [])):
            if remaining <= 1e-12:
                break
            area += remaining * max(0.0, ready - previous)
            remaining = max(0.0, remaining - quantity)
            previous = ready
        if remaining > 1e-12:
            area += remaining * max(0.0, planning - previous)
        by_product[str(product)] = area
        total += area
    return total, by_product


def _checkpoint_recovery_bounds(
    *,
    service_horizon_sec: int,
    planning_horizon_sec: int,
    shortage_at_service: Mapping[str, float],
    shortage_by_checkpoint: Mapping[int, Mapping[str, float]],
) -> tuple[float, float]:
    """Return right/left endpoint area bounds for a monotone shortage curve."""
    service = int(service_horizon_sec)
    planning = int(planning_horizon_sec)
    if planning <= service:
        return 0.0, 0.0

    checkpoints = sorted(
        checkpoint
        for checkpoint in shortage_by_checkpoint
        if service < int(checkpoint) <= planning
    )
    if not checkpoints or checkpoints[-1] != planning:
        raise ValueError(
            "checkpoint recovery bounds require an explicit shortage snapshot at "
            "planning_horizon_sec"
        )

    previous_time = service
    previous_shortage = sum(float(v) for v in shortage_at_service.values())
    right_area = 0.0
    left_area = 0.0
    for checkpoint in checkpoints:
        current_shortage = sum(
            float(v) for v in shortage_by_checkpoint[int(checkpoint)].values()
        )
        if current_shortage > previous_shortage + 1e-7:
            raise ValueError(
                "Final service shortage must be non-increasing by checkpoint"
            )
        delta = int(checkpoint) - previous_time
        left_area += delta * previous_shortage
        right_area += delta * current_shortage
        previous_time = int(checkpoint)
        previous_shortage = current_shortage
    return right_area, left_area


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

    Production utility is credited only for Final output usable by ``H_plan``;
    physically completed Final whose aging ends after the planning horizon receives
    no planning-horizon surplus credit.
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

    recovery_area, recovery_area_by_product = _exact_recovery_area(
        schedule,
        jobs_by_id,
        plant,
        shortage_at_service=service["shortage_by_product"],
        service_horizon_sec=horizons.service_horizon_sec,
        planning_horizon_sec=horizons.planning_horizon_sec,
    )

    recovery_shortage: Dict[int, Dict[str, float]] = {}
    demand = service_demand(scenario)
    inventory = service["usable_final_inventory_by_product"]
    checkpoints_for_audit = list(horizons.recovery_checkpoints_sec)
    if (
        horizons.planning_horizon_sec > horizons.service_horizon_sec
        and horizons.planning_horizon_sec not in checkpoints_for_audit
    ):
        checkpoints_for_audit.append(horizons.planning_horizon_sec)
    for checkpoint in sorted(set(checkpoints_for_audit)):
        scheduled = scheduled_final_equivalents_by_checkpoint(
            schedule, jobs_by_id, plant, checkpoint
        )
        recovery_shortage[int(checkpoint)] = {
            product: max(
                0.0,
                float(quantity)
                - float(inventory.get(product, 0.0))
                - float(scheduled.get(product, 0.0)),
            )
            for product, quantity in demand.items()
        }

    if horizons.planning_horizon_sec > horizons.service_horizon_sec:
        checkpoint_right, checkpoint_left = _checkpoint_recovery_bounds(
            service_horizon_sec=horizons.service_horizon_sec,
            planning_horizon_sec=horizons.planning_horizon_sec,
            shortage_at_service=service["shortage_by_product"],
            shortage_by_checkpoint=recovery_shortage,
        )
    else:
        checkpoint_right = 0.0
        checkpoint_left = 0.0

    tolerance = 1e-6 * max(1.0, checkpoint_left, recovery_area)
    if (
        recovery_area < checkpoint_right - tolerance
        or recovery_area > checkpoint_left + tolerance
    ):
        raise ValueError(
            "continuous recovery audit fell outside checkpoint monotonic bounds"
        )

    planning_service = _service_at_checkpoint(
        schedule,
        unscheduled,
        jobs_by_id,
        plant,
        scenario,
        horizons.planning_horizon_sec,
    )
    utility = _production_utility(planning_service, scenario)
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
            "planning_horizon_scheduled_final_by_product": planning_service[
                "scheduled_final_by_product"
            ],
            "planning_horizon_service_available_by_product": planning_service[
                "service_available_by_product"
            ],
            "planning_horizon_surplus_by_product": planning_service[
                "surplus_by_product"
            ],
            "planning_horizon_total_surplus_batches": planning_service[
                "total_surplus_batches"
            ],
            "recovery_area_batch_seconds": float(recovery_area),
            "recovery_area_by_product_batch_seconds": recovery_area_by_product,
            "recovery_shortage_by_checkpoint": recovery_shortage,
            "recovery_checkpoint_right_endpoint_batch_seconds": float(
                checkpoint_right
            ),
            "recovery_checkpoint_left_endpoint_batch_seconds": float(
                checkpoint_left
            ),
            "recovery_checkpoint_envelope_width_batch_seconds": float(
                checkpoint_left - checkpoint_right
            ),
            "recovery_continuous_minus_right_endpoint_batch_seconds": float(
                recovery_area - checkpoint_right
            ),
            "recovery_left_endpoint_minus_continuous_batch_seconds": float(
                checkpoint_left - recovery_area
            ),
            "total_tardiness_sec": float(tardiness),
            "overtime_cost": float(overtime_cost),
            "makespan_sec": float(makespan),
            "objective_mode": "hierarchical_v4",
            "service_horizon_sec": horizons.service_horizon_sec,
            "planning_horizon_sec": horizons.planning_horizon_sec,
        },
    )

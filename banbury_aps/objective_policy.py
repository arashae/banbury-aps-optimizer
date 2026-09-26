from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Mapping, Sequence, Tuple

from .service_accounting import (
    allocated_final_inventory_equivalents,
    scheduled_final_equivalents,
    service_demand,
)


@dataclass(frozen=True)
class ObjectiveAudit:
    key: Tuple[float, ...]
    metrics: Dict[str, Any]


def _row_qty(row: Mapping[str, Any]) -> int:
    try:
        return int(row.get("qty", row.get("qty_batches", 0)) or 0)
    except (TypeError, ValueError, OverflowError):
        return 0


def _service_demand(scenario: Mapping[str, Any]) -> Dict[str, int]:
    """Backward-compatible internal alias for the shared service contract."""
    return service_demand(scenario)


def _fallback_final_inventory(
    demand: Mapping[str, int],
    scenario: Mapping[str, Any],
    plant: Mapping[str, Any] | None,
) -> Dict[str, float]:
    """Legacy unscheduled-only helper path without a canonical job universe.

    This helper is intentionally not used for schedule-aware accounting. A schedule
    cannot be interpreted safely without canonical generated jobs because output rows
    alone do not reliably identify route-Final work, shared inventory allocation, or
    non-unit Final-stage coefficients.
    """
    final_inventory = {product: 0.0 for product in demand}
    if plant is None:
        return final_inventory
    routes = plant.get("routes", {}) if isinstance(plant, Mapping) else {}
    usable = scenario.get("usable_inventory", {})
    for product in demand:
        route = routes.get(product, []) if isinstance(routes, Mapping) else []
        if route:
            try:
                final_inventory[product] = max(
                    0.0, float(usable.get(route[-1], 0) or 0)
                )
            except (TypeError, ValueError, OverflowError):
                final_inventory[product] = 0.0
    return final_inventory


def service_shortage(
    unscheduled: Sequence[Mapping[str, Any]],
    scenario: Mapping[str, Any],
    schedule: Sequence[Mapping[str, Any]] | None = None,
    jobs_by_id: Mapping[str, Any] | None = None,
    plant: Mapping[str, Any] | None = None,
) -> Dict[str, Any]:
    """Measure customer shortage in final-equivalent units without route double count.

    Schedule-aware accounting requires the canonical generated-job universe plus
    plant routes. This is how the operational path avoids double-crediting shared
    Final stock and converts non-unit Final-stage coefficients correctly.

    A legacy unscheduled-only compatibility mode remains available when ``schedule``
    is omitted. It uses explicitly marked unscheduled service rows and does not claim
    to reconstruct scheduled Final output or canonical shared-inventory allocation.
    """
    demand = service_demand(scenario)

    has_jobs = jobs_by_id is not None
    has_plant = plant is not None
    canonical = has_jobs and has_plant

    if schedule is not None and not canonical:
        raise ValueError(
            "schedule-aware service_shortage requires jobs_by_id and plant so Final "
            "output, shared Final inventory, and Final-stage coefficients are "
            "accounted canonically"
        )
    if has_jobs != has_plant:
        raise ValueError(
            "service_shortage canonical context is incomplete: jobs_by_id and plant "
            "must either both be supplied or both be omitted"
        )

    if canonical:
        final_inventory = allocated_final_inventory_equivalents(
            jobs_by_id, plant, scenario
        )
        scheduled_final = scheduled_final_equivalents(
            schedule or [], jobs_by_id, plant
        )
    else:
        final_inventory = _fallback_final_inventory(demand, scenario, plant)
        scheduled_final = {product: 0.0 for product in demand}

    produced = {
        product: float(final_inventory.get(product, 0.0))
        + float(scheduled_final.get(product, 0.0))
        for product in demand
    }

    direct_short = 0.0
    rework_short = 0.0
    seen_unscheduled = set()
    for row in unscheduled:
        job_id = str(row.get("job_id", ""))
        if job_id and job_id in seen_unscheduled:
            continue
        if job_id:
            seen_unscheduled.add(job_id)

        if canonical:
            job = jobs_by_id.get(job_id)
            if job is None:
                # A direct/rework unscheduled row may arrive from an external
                # requirement stream without a generated route job. Keep its
                # customer shortage visible in the audit.
                product = str(row.get("product", ""))
                qty = float(_row_qty(row))
                if product.startswith("DIRECT:") or job_id.startswith("DIRECT__"):
                    direct_short += qty
                elif product.startswith("REWORK:") or job_id.startswith("REWORK__"):
                    rework_short += qty
                continue
            source = str(getattr(job, "source", ""))
            qty = float(getattr(job, "qty", 0))
            if source == "direct":
                direct_short += qty
            elif source == "line_rework":
                rework_short += qty
        else:
            product = str(row.get("product", ""))
            qty = float(_row_qty(row))
            if product.startswith("DIRECT:") or job_id.startswith("DIRECT__"):
                direct_short += qty
            elif product.startswith("REWORK:") or job_id.startswith("REWORK__"):
                rework_short += qty

    if not canonical and schedule is None:
        # Legacy standalone compatibility: infer routed loss only from explicitly
        # marked unscheduled Final rows when no generated job universe is available.
        produced = {product: float(demand[product]) for product in demand}
        for row in unscheduled:
            product = str(row.get("product", ""))
            if bool(row.get("is_service_job", False)) and product in produced:
                produced[product] -= float(max(0, _row_qty(row)))
        final_inventory = {product: 0.0 for product in demand}
        scheduled_final = {
            product: max(0.0, produced[product]) for product in demand
        }

    shortage_by_product = {
        product: max(0.0, float(demand[product]) - produced.get(product, 0.0))
        for product in demand
    }
    surplus_by_product = {
        product: max(0.0, produced.get(product, 0.0) - float(demand[product]))
        for product in demand
    }
    ratios = {
        product: shortage_by_product[product] / max(1, demand[product])
        for product in demand
    }
    total_shortage = (
        sum(shortage_by_product.values()) + direct_short + rework_short
    )
    return {
        "demand_shortage_batches": sum(shortage_by_product.values()),
        "direct_shortage_batches": direct_short,
        "rework_shortage_batches": rework_short,
        "total_service_shortage_batches": total_shortage,
        "scheduled_final_by_product": {
            product: float(scheduled_final.get(product, 0.0))
            for product in demand
        },
        "usable_final_inventory_by_product": {
            product: float(final_inventory.get(product, 0.0))
            for product in demand
        },
        "service_available_by_product": produced,
        "shortage_by_product": shortage_by_product,
        "surplus_by_product": surplus_by_product,
        "total_surplus_batches": sum(surplus_by_product.values()),
        "shortage_ratio_by_product": ratios,
        "max_shortage_ratio": max(ratios.values(), default=0.0),
        "mean_shortage_ratio": (
            sum(ratios.values()) / len(ratios) if ratios else 0.0
        ),
    }


def mark_service_jobs(
    unscheduled: Sequence[Mapping[str, Any]],
    jobs_by_id: Mapping[str, Any],
) -> List[Dict[str, Any]]:
    """Backward-compatible annotation for callers using unscheduled rows alone."""
    out: List[Dict[str, Any]] = []
    for raw in unscheduled:
        row = dict(raw)
        job = jobs_by_id.get(str(row.get("job_id", "")))
        is_service = False
        if job is not None:
            source = str(getattr(job, "source", ""))
            if source == "route":
                is_service = int(getattr(job, "stage_index", 0)) == int(
                    getattr(job, "stage_count", 1)
                ) - 1
            elif source in {"direct", "line_rework"}:
                is_service = True
        row["is_service_job"] = is_service
        out.append(row)
    return out


def _production_utility(
    shortage: Mapping[str, Any], scenario: Mapping[str, Any]
) -> Dict[str, float]:
    """Piecewise-linear utility for output above promised demand."""
    policy = scenario.get("production_utility_policy", {})
    target = {
        str(product): int(qty)
        for product, qty in policy.get("target_surplus_by_product", {}).items()
    }
    alpha = float(policy.get("surplus_to_target_value", 0.25))
    beta = float(policy.get("surplus_beyond_target_value", 0.05))
    first_band = 0.0
    beyond = 0.0
    for product, surplus in shortage["surplus_by_product"].items():
        cap = max(0, target.get(product, 0))
        first_band += min(float(surplus), float(cap))
        beyond += max(0.0, float(surplus) - float(cap))
    return {
        "surplus_to_target_batches": first_band,
        "surplus_beyond_target_batches": beyond,
        "production_utility": alpha * first_band + beta * beyond,
    }


def _sequence_and_emergency_metrics(
    schedule: Sequence[Mapping[str, Any]],
    jobs_by_id: Mapping[str, Any],
    plant: Mapping[str, Any],
) -> Dict[str, float]:
    from .core import transition_setup

    rules = plant.get("rules", {}) if isinstance(plant, Mapping) else {}
    heavy = set(
        rules.get(
            "weighing_heavy_masters", rules.get("avoid_consecutive_on_A", [])
        )
    )
    c_contamination = set(
        rules.get("c_contamination_penalty_compounds", ["BINVX"])
    )
    by_machine: Dict[str, List[Mapping[str, Any]]] = {}
    emergency = 0
    contamination = 0

    for row in schedule:
        machine = str(row.get("machine", ""))
        by_machine.setdefault(machine, []).append(row)
        job = jobs_by_id.get(str(row.get("job_id", "")))
        if job is None:
            continue
        compound = str(getattr(job, "compound", ""))
        if compound == "BINVX" and machine == "C":
            emergency += int(getattr(job, "qty", 0))
        if getattr(job, "compound_type", None) == "Line Rework" and machine == "B":
            emergency += int(getattr(job, "qty", 0))
        if machine == "C" and compound in c_contamination:
            contamination += int(getattr(job, "qty", 0))

    setup = 0.0
    heavy_adjacencies = 0
    relief_violations = 0
    for machine, rows in by_machine.items():
        ordered = sorted(rows, key=lambda r: float(r.get("start_sec", 0)))
        seen_heavy_since_master2 = False
        for left, right in zip(ordered, ordered[1:]):
            ja = jobs_by_id.get(str(left.get("job_id", "")))
            jb = jobs_by_id.get(str(right.get("job_id", "")))
            if ja is None or jb is None:
                continue
            setup += float(transition_setup(ja, jb, machine, plant))
            left_compound = str(getattr(ja, "compound", ""))
            right_compound = str(getattr(jb, "compound", ""))
            if left_compound in heavy and right_compound in heavy:
                heavy_adjacencies += 1

        for row in ordered:
            job = jobs_by_id.get(str(row.get("job_id", "")))
            if job is None:
                continue
            compound = str(getattr(job, "compound", ""))
            if str(getattr(job, "compound_type", "")) == "Master 2":
                seen_heavy_since_master2 = False
            elif compound in heavy:
                if seen_heavy_since_master2:
                    relief_violations += 1
                seen_heavy_since_master2 = True

    return {
        "emergency_batches": float(emergency),
        "c_contamination_batches": float(contamination),
        "heavy_adjacencies": float(heavy_adjacencies),
        "weighing_relief_violations": float(relief_violations),
        "sequence_setup_sec": float(setup),
    }


def _baseline_map(
    scenario: Mapping[str, Any]
) -> Dict[str, Dict[str, Any]]:
    raw = scenario.get("baseline_schedule", scenario.get("baseline_jobs", {}))
    if isinstance(raw, dict):
        return {str(k): dict(v) for k, v in raw.items()}
    if isinstance(raw, list):
        return {
            str(r["job_id"]): dict(r)
            for r in raw
            if isinstance(r, dict) and "job_id" in r
        }
    return {}


def _stability_metrics(
    schedule: Sequence[Mapping[str, Any]], scenario: Mapping[str, Any]
) -> Dict[str, float]:
    baseline = _baseline_map(scenario)
    machine_changes = 0
    start_deviation = 0.0
    for row in schedule:
        spec = baseline.get(str(row.get("job_id", "")), {})
        if spec.get("machine") and str(spec.get("machine")) != str(
            row.get("machine")
        ):
            machine_changes += 1
        if "start_sec" in spec:
            start_deviation += abs(
                float(row.get("start_sec", 0)) - float(spec["start_sec"])
            )
    return {
        "baseline_machine_changes": float(machine_changes),
        "baseline_start_deviation_sec": float(start_deviation),
    }


def hierarchical_objective(
    schedule: Sequence[Mapping[str, Any]],
    unscheduled: Sequence[Mapping[str, Any]],
    jobs_by_id: Mapping[str, Any],
    plant: Mapping[str, Any],
    scenario: Mapping[str, Any],
    *,
    overtime_cost: float = 0.0,
) -> ObjectiveAudit:
    """Strict operational lexicographic policy.

    1) customer shortage; 2) balance of shortages; 3) useful surplus output;
    4+) time, shift and soft-policy costs. Later terms can never purchase worse
    demand service, fairness, or production utility.
    """
    marked = mark_service_jobs(unscheduled, jobs_by_id)
    shortage = service_shortage(
        marked, scenario, schedule, jobs_by_id, plant
    )
    utility = _production_utility(shortage, scenario)
    seq = _sequence_and_emergency_metrics(schedule, jobs_by_id, plant)
    stability = _stability_metrics(schedule, scenario)
    tardiness = sum(
        float(row.get("tardiness_sec", 0) or 0) for row in schedule
    )
    makespan = max(
        (float(row.get("end_sec", 0) or 0) for row in schedule), default=0.0
    )
    key = (
        float(shortage["total_service_shortage_batches"]),
        float(shortage["max_shortage_ratio"]),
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
            **shortage,
            **utility,
            **seq,
            **stability,
            "total_tardiness_sec": tardiness,
            "overtime_cost": float(overtime_cost),
            "makespan_sec": float(makespan),
            "objective_mode": "hierarchical_v3",
        },
    )

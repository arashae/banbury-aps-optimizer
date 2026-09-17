from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Mapping, Sequence, Tuple


@dataclass(frozen=True)
class ObjectiveAudit:
    key: Tuple[float, ...]
    metrics: Dict[str, Any]


def _row_qty(row: Mapping[str, Any]) -> int:
    return int(row.get("qty", row.get("qty_batches", 0)) or 0)


def service_shortage(
    unscheduled: Sequence[Mapping[str, Any]],
    scenario: Mapping[str, Any],
) -> Dict[str, Any]:
    """Demand-facing shortage without double-counting upstream route stages."""
    demand = {
        str(k): int(v)
        for k, v in scenario.get("demand_by_product", {}).items()
        if int(v) > 0
    }
    short_by_product = {p: 0 for p in demand}
    direct_short = 0
    rework_short = 0

    for row in unscheduled:
        product = str(row.get("product", ""))
        job_id = str(row.get("job_id", ""))
        qty = _row_qty(row)
        if qty <= 0:
            continue
        if product.startswith("DIRECT:") or job_id.startswith("DIRECT__"):
            direct_short += qty
            continue
        if product.startswith("REWORK:") or job_id.startswith("REWORK__"):
            rework_short += qty
            continue
        if bool(row.get("is_service_job", False)) and product in short_by_product:
            short_by_product[product] += qty

    ratios = {
        p: min(1.0, short_by_product[p] / max(1, demand[p])) for p in demand
    }
    total = sum(short_by_product.values()) + direct_short + rework_short
    return {
        "demand_shortage_batches": sum(short_by_product.values()),
        "direct_shortage_batches": direct_short,
        "rework_shortage_batches": rework_short,
        "total_service_shortage_batches": total,
        "shortage_by_product": short_by_product,
        "shortage_ratio_by_product": ratios,
        "max_shortage_ratio": max(ratios.values(), default=0.0),
        "mean_shortage_ratio": sum(ratios.values()) / len(ratios) if ratios else 0.0,
    }


def mark_service_jobs(
    unscheduled: Sequence[Mapping[str, Any]],
    jobs_by_id: Mapping[str, Any],
) -> List[Dict[str, Any]]:
    """Mark customer/downstream-facing jobs.

    For routed products, only the final stage counts as service shortage.
    Direct and line-rework requirements count directly.
    """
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


def _sequence_and_emergency_metrics(
    schedule: Sequence[Mapping[str, Any]],
    jobs_by_id: Mapping[str, Any],
    plant: Mapping[str, Any],
) -> Dict[str, float]:
    from .core import transition_setup

    rules = plant.get("rules", {}) if isinstance(plant, Mapping) else {}
    avoid = set(rules.get("avoid_consecutive_on_A", []))
    by_machine: Dict[str, List[Mapping[str, Any]]] = {}
    emergency = 0
    for row in schedule:
        machine = str(row.get("machine", ""))
        by_machine.setdefault(machine, []).append(row)
        job = jobs_by_id.get(str(row.get("job_id", "")))
        if job is None:
            continue
        if getattr(job, "compound", None) == "BINVX" and machine == "C":
            emergency += int(getattr(job, "qty", 0))
        if getattr(job, "compound_type", None) == "Line Rework" and machine == "B":
            emergency += int(getattr(job, "qty", 0))

    setup = 0.0
    heavy = 0
    for machine, rows in by_machine.items():
        ordered = sorted(rows, key=lambda r: float(r.get("start_sec", 0)))
        for left, right in zip(ordered, ordered[1:]):
            ja = jobs_by_id.get(str(left.get("job_id", "")))
            jb = jobs_by_id.get(str(right.get("job_id", "")))
            if ja is None or jb is None:
                continue
            setup += float(transition_setup(ja, jb, machine, plant))
            if (
                machine == "A"
                and getattr(ja, "compound", None) in avoid
                and getattr(jb, "compound", None) in avoid
            ):
                heavy += 1
    return {
        "emergency_batches": float(emergency),
        "heavy_adjacencies": float(heavy),
        "sequence_setup_sec": float(setup),
    }


def _baseline_map(scenario: Mapping[str, Any]) -> Dict[str, Dict[str, Any]]:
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
    schedule: Sequence[Mapping[str, Any]],
    scenario: Mapping[str, Any],
) -> Dict[str, float]:
    baseline = _baseline_map(scenario)
    machine_changes = 0
    start_deviation = 0.0
    for row in schedule:
        spec = baseline.get(str(row.get("job_id", "")), {})
        if spec.get("machine") and str(spec.get("machine")) != str(row.get("machine")):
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
    """Strict lexicographic policy used for operational candidate selection.

    Later terms can never compensate an earlier one:
      1) demand-facing shortage batches
      2) worst normalized shortage across products (fairness)
      3) tardiness
      4) shift-extension cost
      5) emergency routing
      6) heavy adjacency
      7) baseline machine changes
      8) baseline start deviation
      9) setup
      10) makespan
    """
    marked = mark_service_jobs(unscheduled, jobs_by_id)
    shortage = service_shortage(marked, scenario)
    seq = _sequence_and_emergency_metrics(schedule, jobs_by_id, plant)
    stability = _stability_metrics(schedule, scenario)
    tardiness = sum(float(r.get("tardiness_sec", 0) or 0) for r in schedule)
    makespan = max(
        (float(r.get("end_sec", 0) or 0) for r in schedule), default=0.0
    )
    key = (
        float(shortage["total_service_shortage_batches"]),
        float(shortage["max_shortage_ratio"]),
        float(tardiness),
        float(overtime_cost),
        float(seq["emergency_batches"]),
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
            **seq,
            **stability,
            "total_tardiness_sec": tardiness,
            "overtime_cost": float(overtime_cost),
            "makespan_sec": float(makespan),
            "objective_mode": "hierarchical_v2",
        },
    )

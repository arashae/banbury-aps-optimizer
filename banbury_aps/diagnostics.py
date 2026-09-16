from __future__ import annotations

from typing import Any, Dict, List

from .core import generate_jobs, machine_duration
from .preprocess import effective_shifts, feasible_machines, normalized_scenario


def _edge_lag_sec(up, dn, plant: Dict[str, Any]) -> int:
    rules = plant["rules"]
    special = set(rules.get("special_final_120min_compounds", ["GIKUW", "GILUW", "GJKVW"]))
    if up.compound == dn.compound and up.compound in special:
        return int(rules.get("special_final_min_separation_sec", 7200))
    return int(up.age_after_sec)


def preflight_diagnostics(plant: Dict[str, Any], scenario: Dict[str, Any]) -> Dict[str, Any]:
    """Cheap deterministic checks before invoking an optimization engine.

    The purpose is not to prove global feasibility. It catches malformed input,
    individually impossible mandatory jobs, obvious capacity pressure and an
    optimistic critical-path lateness lower bound so planners get an explanation
    before a solver spends its time budget.
    """
    errors: List[Dict[str, Any]] = []
    warnings: List[Dict[str, Any]] = []

    try:
        H = int(scenario.get("horizon_sec", 0))
    except Exception:
        H = 0
    if H <= 0:
        errors.append({"rule": "horizon", "detail": "horizon_sec must be a positive integer"})

    known_products = set(plant.get("routes", {}))
    known_compounds = set(plant.get("compounds", {}))
    for product, q in scenario.get("demand_by_product", {}).items():
        if product not in known_products:
            errors.append({"rule": "unknown_product", "product": product})
        if float(q) < 0:
            errors.append({"rule": "negative_demand", "product": product, "value": q})
    for field in ("usable_inventory", "direct_requirements", "release_by_compound_sec"):
        for compound, value in scenario.get(field, {}).items():
            if compound not in known_compounds:
                errors.append({"rule": "unknown_compound", "field": field, "compound": compound})
            if float(value) < 0:
                errors.append({"rule": "negative_value", "field": field, "compound": compound, "value": value})
    for compound in scenario.get("blocked_compounds", []):
        if compound not in known_compounds:
            errors.append({"rule": "unknown_blocked_compound", "compound": compound})

    normalized = normalized_scenario(scenario)
    available_sec: Dict[str, int] = {}
    for m in plant.get("machines", {}):
        wins = effective_shifts(normalized, m)
        available_sec[m] = sum(max(0, int(w["end_sec"]) - int(w["start_sec"])) for w in wins)
        if not wins:
            warnings.append({"rule": "no_machine_capacity", "machine": m})

    # Avoid cascading generation exceptions into opaque solver errors.
    try:
        jobs, precedence, _, generation_warnings = generate_jobs(plant, normalized)
    except Exception as exc:
        errors.append({"rule": "job_generation", "detail": str(exc)})
        return {
            "valid_input": False,
            "errors": errors,
            "warnings": warnings,
            "generation_warnings": [],
            "n_jobs": 0,
            "available_sec": available_sec,
        }

    jid = {j.id: i for i, j in enumerate(jobs)}
    machine_options: Dict[int, List[str]] = {}
    compulsory_load_sec = {m: 0 for m in plant.get("machines", {})}
    optimistic_total_work_sec = 0

    for i, j in enumerate(jobs):
        opts = feasible_machines(j, plant, normalized)
        machine_options[i] = opts
        if not opts:
            payload = {"rule": "no_feasible_machine_window", "job_id": j.id, "compound": j.compound, "qty": j.qty}
            if j.mandatory:
                errors.append(payload)
            else:
                warnings.append(payload)
            continue
        durs = {m: machine_duration(j, m, plant) for m in opts}
        optimistic_total_work_sec += min(durs.values())
        if len(opts) == 1:
            compulsory_load_sec[opts[0]] += durs[opts[0]]

    compulsory_utilization = {}
    for m, load in compulsory_load_sec.items():
        cap = available_sec.get(m, 0)
        util = (load / cap) if cap > 0 else (float("inf") if load else 0.0)
        compulsory_utilization[m] = util
        if cap > 0 and load > cap:
            warnings.append({
                "rule": "compulsory_machine_overload",
                "machine": m,
                "compulsory_load_sec": load,
                "available_sec": cap,
                "ratio": round(util, 4),
            })

    total_capacity = sum(available_sec.values())
    global_workload_lb = optimistic_total_work_sec / total_capacity if total_capacity > 0 else None
    if global_workload_lb is not None and global_workload_lb > 1:
        warnings.append({
            "rule": "global_capacity_lower_bound_overload",
            "optimistic_work_sec": optimistic_total_work_sec,
            "total_available_sec": total_capacity,
            "ratio": round(global_workload_lb, 4),
        })

    # Earliest completion lower bound ignoring machine contention. If this is
    # already late, no sequencing algorithm can make that final job on time.
    preds: Dict[int, List[int]] = {i: [] for i in range(len(jobs))}
    for up_id, dn_id in precedence:
        if up_id in jid and dn_id in jid:
            preds[jid[dn_id]].append(jid[up_id])

    earliest_end: Dict[int, float] = {}
    remaining = set(range(len(jobs)))
    while remaining:
        progressed = False
        for i in list(remaining):
            if any(p not in earliest_end for p in preds[i]):
                continue
            j = jobs[i]
            opts = machine_options.get(i, [])
            if not opts:
                earliest_end[i] = float("inf")
            else:
                release = float(j.release_sec)
                for p in preds[i]:
                    release = max(release, earliest_end[p] + _edge_lag_sec(jobs[p], j, plant))
                earliest_end[i] = release + min(machine_duration(j, m, plant) for m in opts)
            remaining.remove(i)
            progressed = True
        if not progressed:
            warnings.append({"rule": "precedence_cycle_or_unresolved_graph", "remaining_jobs": len(remaining)})
            break

    unavoidable_tardiness_lb_sec = 0.0
    late_jobs_lb: List[Dict[str, Any]] = []
    for i, j in enumerate(jobs):
        if j.due_sec is None or i not in earliest_end or earliest_end[i] == float("inf"):
            continue
        ready_lb = earliest_end[i] + int(j.age_after_sec)
        tard_lb = max(0.0, ready_lb - float(j.due_sec))
        if tard_lb > 0:
            unavoidable_tardiness_lb_sec += tard_lb
            late_jobs_lb.append({"job_id": j.id, "product": j.product, "tardiness_lb_sec": round(tard_lb, 3)})

    return {
        "valid_input": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
        "generation_warnings": generation_warnings,
        "n_jobs": len(jobs),
        "requested_batches": sum(j.qty for j in jobs),
        "available_sec": available_sec,
        "compulsory_load_sec": compulsory_load_sec,
        "compulsory_utilization": {m: (None if v == float("inf") else round(v, 4)) for m, v in compulsory_utilization.items()},
        "optimistic_total_work_sec": optimistic_total_work_sec,
        "global_workload_lower_bound": None if global_workload_lb is None else round(global_workload_lb, 4),
        "unavoidable_tardiness_lower_bound_sec": round(unavoidable_tardiness_lb_sec, 3),
        "late_jobs_lower_bound": late_jobs_lb,
    }

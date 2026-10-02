from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any, Dict, List, Tuple

from .model_parameters import (
    validate_parameter_contract as _validate_parameter_contract,
)
from .model_parameters import (
    provisional_report as _provisional_report,
)


def _add(
    errors: List[Dict[str, Any]],
    rule: str,
    detail: str,
    **context: Any,
) -> None:
    errors.append({"rule": rule, "detail": detail, **context})


def _finite(value: Any) -> float | None:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None


def _integer_like(value: Any) -> int | None:
    parsed = _finite(value)
    if parsed is None:
        return None
    rounded = round(parsed)
    if abs(parsed - rounded) > 1e-9:
        return None
    return int(rounded)


def _nonnegative_number(
    errors: List[Dict[str, Any]],
    *,
    rule: str,
    detail: str,
    value: Any,
    **context: Any,
) -> float | None:
    parsed = _finite(value)
    if parsed is None:
        _add(errors, rule, detail + " and must be finite", value=value, **context)
        return None
    if parsed < 0:
        _add(errors, rule, detail, value=value, **context)
    return parsed


def _quantity(
    errors: List[Dict[str, Any]],
    *,
    rule: str,
    detail: str,
    value: Any,
    allow_zero: bool = True,
    **context: Any,
) -> int | None:
    parsed = _integer_like(value)
    if parsed is None:
        _add(
            errors,
            rule,
            detail + " and must be a finite integer batch quantity",
            value=value,
            **context,
        )
        return None
    if parsed < 0 or (not allow_zero and parsed == 0):
        _add(errors, rule, detail, value=value, **context)
    return parsed


def _interval(raw: Any) -> Tuple[float, float] | None:
    if isinstance(raw, Mapping):
        start = _finite(raw.get("start_sec"))
        end = _finite(raw.get("end_sec"))
    elif isinstance(raw, (list, tuple)) and len(raw) == 2:
        start = _finite(raw[0])
        end = _finite(raw[1])
    else:
        return None
    if start is None or end is None:
        return None
    return start, end


def _validate_rule_compound_list(
    errors: List[Dict[str, Any]],
    rules: Mapping[str, Any],
    field: str,
    compounds: set[str],
) -> None:
    raw = rules.get(field, []) or []
    if not isinstance(raw, Sequence) or isinstance(raw, (str, bytes)):
        _add(errors, "rule_structure", f"rules.{field} must be a list", field=field)
        return
    for compound in raw:
        if compound not in compounds:
            _add(
                errors,
                "rule_compound",
                f"rules.{field} references an unknown compound",
                field=field,
                compound=compound,
            )


def validate_inputs(
    plant: Dict[str, Any], scenario: Dict[str, Any]
) -> Dict[str, Any]:
    """Validate deterministic data integrity before model construction.

    This layer intentionally does not decide optimization feasibility. It rejects
    malformed/non-finite data, broken master-data references and policy values that
    would otherwise be truncated, ignored or interpreted inconsistently by solver
    components.
    """
    errors: List[Dict[str, Any]] = []
    warnings: List[Dict[str, Any]] = []

    if not isinstance(plant, Mapping):
        return {
            "valid": False,
            "error_count": 1,
            "errors": [{"rule": "plant", "detail": "plant must be a mapping"}],
            "warning_count": 0,
            "warnings": [],
        }
    if not isinstance(scenario, Mapping):
        return {
            "valid": False,
            "error_count": 1,
            "errors": [
                {"rule": "scenario", "detail": "scenario must be a mapping"}
            ],
            "warning_count": 0,
            "warnings": [],
        }

    machine_map = plant.get("machines", {}) or {}
    compound_map = plant.get("compounds", {}) or {}
    routes = plant.get("routes", {}) or {}
    rules = plant.get("rules", {}) or {}
    if not isinstance(machine_map, Mapping):
        _add(errors, "machines", "plant.machines must be a mapping")
        machine_map = {}
    if not isinstance(compound_map, Mapping):
        _add(errors, "compounds", "plant.compounds must be a mapping")
        compound_map = {}
    if not isinstance(routes, Mapping):
        _add(errors, "routes", "plant.routes must be a mapping")
        routes = {}
    if not isinstance(rules, Mapping):
        _add(errors, "rules", "plant.rules must be a mapping")
        rules = {}

    machines = set(map(str, machine_map))
    compounds = set(map(str, compound_map))

    # The declared parameter contract is validated first so a malformed registry
    # value is reported under its own key instead of surfacing later as a
    # confusing failure inside a solver loop.
    errors.extend(_validate_parameter_contract(plant, scenario))

    horizon_value = _finite(scenario.get("horizon_sec", 0))
    horizon = horizon_value if horizon_value is not None else 0.0
    if horizon_value is None or horizon <= 0:
        _add(
            errors,
            "horizon",
            "horizon_sec must be a positive finite number",
            value=scenario.get("horizon_sec"),
        )

    # The legacy horizon remains the service/default-due reference for v4 inputs.
    # Capacity, downtime and frozen work may extend through the look-ahead plan.
    calendar_horizon = horizon
    if scenario.get("objective_mode") in {"hierarchical_v4", "lexicographic_v4"}:
        planning_raw = scenario.get("planning_horizon_sec", horizon)
        planning = _finite(planning_raw)
        if planning is None or planning <= 0:
            _add(
                errors,
                "planning_horizon",
                "planning_horizon_sec must be a positive finite number",
                value=planning_raw,
            )
        else:
            calendar_horizon = planning

    for field in ("default_due_sec", "direct_due_sec"):
        if field in scenario and scenario[field] is not None:
            _nonnegative_number(
                errors,
                rule="due_time",
                detail=f"{field} cannot be negative",
                value=scenario[field],
                field=field,
            )

    if scenario.get("solver_time_limit_sec") is not None:
        value = _finite(scenario["solver_time_limit_sec"])
        if value is None or value <= 0:
            _add(
                errors,
                "solver_time_limit",
                "solver_time_limit_sec must be a positive finite number",
                value=scenario.get("solver_time_limit_sec"),
            )

    for field in ("mip_rel_gap", "lexicographic_mip_rel_gap", "lexicographic_proof_gap", "lexicographic_fix_tolerance"):
        if scenario.get(field) is None:
            continue
        value = _finite(scenario[field])
        if value is None or value < 0:
            _add(
                errors,
                "solver_numeric",
                f"{field} must be a finite non-negative number",
                field=field,
                value=scenario.get(field),
            )

    for field in ("exact_job_threshold", "exact_arc_threshold"):
        if scenario.get(field) is None:
            continue
        value = _integer_like(scenario[field])
        if value is None or value < 0:
            _add(
                errors,
                "solver_threshold",
                f"{field} must be a non-negative integer",
                field=field,
                value=scenario.get(field),
            )

    freeze = scenario.get("freeze_until_sec")
    if freeze is not None:
        freeze_value = _nonnegative_number(
            errors,
            rule="freeze_boundary",
            detail="freeze_until_sec cannot be negative",
            value=freeze,
        )
        if freeze_value is not None and calendar_horizon > 0 and freeze_value > calendar_horizon:
            _add(
                errors,
                "freeze_boundary",
                ("freeze_until_sec cannot exceed the planning horizon"
                 if calendar_horizon != horizon else
                 "freeze_until_sec cannot exceed horizon_sec"),
                value=freeze,
                horizon_sec=calendar_horizon,
            )

    if not machines:
        _add(errors, "machines", "plant.machines is empty")
    if not compounds:
        _add(errors, "compounds", "plant.compounds is empty")

    for compound, raw_spec in compound_map.items():
        if not isinstance(raw_spec, Mapping):
            _add(
                errors,
                "compound_structure",
                "compound specification must be a mapping",
                compound=compound,
            )
            continue
        mix = raw_spec.get("mix_sec", {}) or {}
        if not isinstance(mix, Mapping):
            _add(
                errors,
                "mix_time",
                "mix_sec must be a mapping",
                compound=compound,
            )
            mix = {}
        for machine, value in mix.items():
            if str(machine) not in machines:
                _add(
                    errors,
                    "unknown_machine",
                    "compound mix_sec references an unknown machine",
                    compound=compound,
                    machine=machine,
                )
            if value is not None:
                parsed = _finite(value)
                if parsed is None or parsed <= 0:
                    _add(
                        errors,
                        "mix_time",
                        "processing time must be positive finite or null",
                        compound=compound,
                        machine=machine,
                        value=value,
                    )
        _nonnegative_number(
            errors,
            rule="aging_time",
            detail="age_after_sec cannot be negative",
            value=raw_spec.get("age_after_sec", 0),
            compound=compound,
        )
        if raw_spec.get("inter_batch_gap_sec") is not None:
            _nonnegative_number(
                errors,
                rule="inter_batch_gap",
                detail="inter_batch_gap_sec cannot be negative",
                value=raw_spec.get("inter_batch_gap_sec"),
                compound=compound,
            )

    for product, route in routes.items():
        if not isinstance(route, list) or not route:
            _add(
                errors,
                "route",
                "route must be a non-empty list",
                product=product,
            )
            continue
        for compound in route:
            if str(compound) not in compounds:
                _add(
                    errors,
                    "route_compound",
                    "route references an unknown compound",
                    product=product,
                    compound=compound,
                )

    coefficient_map = plant.get("route_stage_coefficients", {}) or {}
    if not isinstance(coefficient_map, Mapping):
        _add(
            errors,
            "coefficient_structure",
            "route_stage_coefficients must be a mapping",
        )
        coefficient_map = {}
    for product, coeffs in coefficient_map.items():
        route = routes.get(product)
        if route is None:
            _add(
                errors,
                "coefficient_product",
                "route_stage_coefficients references an unknown route",
                product=product,
            )
        if not isinstance(coeffs, Mapping):
            _add(
                errors,
                "coefficient_structure",
                "route_stage_coefficients product entry must be a mapping",
                product=product,
            )
            continue
        for compound, value in coeffs.items():
            if str(compound) not in compounds:
                _add(
                    errors,
                    "coefficient_compound",
                    "route coefficient references an unknown compound",
                    product=product,
                    compound=compound,
                )
            elif route is not None and compound not in route:
                _add(
                    errors,
                    "coefficient_route_membership",
                    "route coefficient references a compound not present in that route",
                    product=product,
                    compound=compound,
                )
            parsed = _finite(value)
            if parsed is None or parsed <= 0:
                _add(
                    errors,
                    "coefficient_value",
                    "route-stage coefficient must be positive and finite",
                    product=product,
                    compound=compound,
                    value=value,
                )

    rework_map = plant.get("line_rework_to_main", {}) or {}
    if not isinstance(rework_map, Mapping):
        _add(errors, "rework_mapping", "line_rework_to_main must be a mapping")
        rework_map = {}
    for rework, main in rework_map.items():
        if str(rework) not in compounds or str(main) not in compounds:
            _add(
                errors,
                "rework_mapping",
                "line-rework mapping references an unknown compound",
                rework=rework,
                main=main,
            )

    weights = plant.get("objective_weights", {}) or {}
    if not isinstance(weights, Mapping):
        _add(errors, "objective_weight", "objective_weights must be a mapping")
        weights = {}
    for name, weight in weights.items():
        parsed = _finite(weight)
        if parsed is None or parsed < 0:
            _add(
                errors,
                "objective_weight",
                "objective weights must be finite and non-negative",
                name=name,
                value=weight,
            )

    eligibility = rules.get("eligibility_overrides", {}) or {}
    if not isinstance(eligibility, Mapping):
        _add(
            errors,
            "eligibility_override",
            "rules.eligibility_overrides must be a mapping",
        )
    else:
        for compound, raw_machines in eligibility.items():
            if str(compound) not in compounds:
                _add(
                    errors,
                    "eligibility_override",
                    "eligibility override references an unknown compound",
                    compound=compound,
                )
            if not isinstance(raw_machines, Sequence) or isinstance(raw_machines, (str, bytes)):
                _add(
                    errors,
                    "eligibility_override",
                    "eligibility override value must be a machine list",
                    compound=compound,
                )
                continue
            for machine in raw_machines:
                if str(machine) not in machines:
                    _add(
                        errors,
                        "eligibility_override",
                        "eligibility override references an unknown machine",
                        compound=compound,
                        machine=machine,
                    )

    for field in (
        "b_extra_masters",
        "c_normal_compounds",
        "c_line_rework_compounds",
        "weighing_heavy_masters",
        "weighing_semi_heavy_masters",
        "c_contamination_penalty_compounds",
        "special_final_120min_compounds",
        "avoid_consecutive_on_A",
    ):
        _validate_rule_compound_list(errors, rules, field, compounds)

    if "weighing_policy_machines" in rules:
        raw = rules.get("weighing_policy_machines") or []
        if not isinstance(raw, Sequence) or isinstance(raw, (str, bytes)):
            _add(
                errors,
                "rule_machine",
                "rules.weighing_policy_machines must be a list",
            )
        else:
            for machine in raw:
                if str(machine) not in machines:
                    _add(
                        errors,
                        "rule_machine",
                        "weighing_policy_machines references an unknown machine",
                        machine=machine,
                    )

    limits = rules.get("max_batches_per_priority", {}) or {}
    if not isinstance(limits, Mapping):
        _add(
            errors,
            "priority_limit",
            "rules.max_batches_per_priority must be a mapping",
        )
    else:
        for compound, value in limits.items():
            if str(compound) not in compounds:
                _add(
                    errors,
                    "priority_limit",
                    "max_batches_per_priority references an unknown compound",
                    compound=compound,
                )
            parsed = _integer_like(value)
            if parsed is None or parsed <= 0:
                _add(
                    errors,
                    "priority_limit",
                    "priority batch limit must be a positive integer",
                    compound=compound,
                    value=value,
                )

    for field in (
        "default_max_batches_per_priority",
        "final_default_max_batches_per_priority",
        "line_rework_max_batches_per_priority",
    ):
        if field in rules:
            parsed = _integer_like(rules[field])
            if parsed is None or parsed <= 0:
                _add(
                    errors,
                    "priority_limit",
                    f"rules.{field} must be a positive integer",
                    field=field,
                    value=rules[field],
                )

    setup_map = rules.get("between_priority_sec", {}) or {}
    if not isinstance(setup_map, Mapping):
        _add(errors, "setup_time", "rules.between_priority_sec must be a mapping")
    else:
        for machine, value in setup_map.items():
            if str(machine) not in machines:
                _add(
                    errors,
                    "setup_time",
                    "between_priority_sec references an unknown machine",
                    machine=machine,
                )
            _nonnegative_number(
                errors,
                rule="setup_time",
                detail="between_priority_sec cannot be negative",
                value=value,
                machine=machine,
            )

    if "special_final_min_separation_sec" in rules:
        _nonnegative_number(
            errors,
            rule="special_separation",
            detail="special_final_min_separation_sec cannot be negative",
            value=rules.get("special_final_min_separation_sec"),
        )

    if "line_rework_daily_fraction" in rules:
        fraction = _finite(rules.get("line_rework_daily_fraction"))
        if fraction is None or not (0.0 <= fraction <= 1.0):
            _add(
                errors,
                "line_rework_fraction",
                "line_rework_daily_fraction must be finite and between 0 and 1",
                value=rules.get("line_rework_daily_fraction"),
            )

    fallback = rules.get("duration_fallback_sec", {}) or {}
    if not isinstance(fallback, Mapping):
        _add(
            errors,
            "duration_fallback",
            "rules.duration_fallback_sec must be a mapping",
        )
    else:
        for compound, per_machine in fallback.items():
            if str(compound) not in compounds:
                _add(
                    errors,
                    "duration_fallback",
                    "duration fallback references an unknown compound",
                    compound=compound,
                )
            if not isinstance(per_machine, Mapping):
                _add(
                    errors,
                    "duration_fallback",
                    "duration fallback compound entry must be a mapping",
                    compound=compound,
                )
                continue
            for machine, value in per_machine.items():
                if str(machine) not in machines:
                    _add(
                        errors,
                        "duration_fallback",
                        "duration fallback references an unknown machine",
                        compound=compound,
                        machine=machine,
                    )
                parsed = _finite(value)
                if parsed is None or parsed <= 0:
                    _add(
                        errors,
                        "duration_fallback",
                        "duration fallback must be positive and finite",
                        compound=compound,
                        machine=machine,
                        value=value,
                    )

    shifts_map = scenario.get("shifts", {}) or {}
    if not isinstance(shifts_map, Mapping):
        _add(errors, "scenario_shifts", "scenario.shifts must be a mapping")
        shifts_map = {}
    for machine in shifts_map:
        if str(machine) not in machines:
            _add(
                errors,
                "scenario_machine",
                "scenario shifts reference an unknown machine",
                machine=machine,
            )

    downtime_map = scenario.get("machine_downtime", {}) or {}
    if not isinstance(downtime_map, Mapping):
        _add(
            errors,
            "downtime_structure",
            "machine_downtime must be a mapping",
        )
        downtime_map = {}
    for machine in downtime_map:
        if str(machine) not in machines:
            _add(
                errors,
                "scenario_machine",
                "machine_downtime references an unknown machine",
                machine=machine,
            )

    for machine in machines:
        raw_windows = shifts_map.get(machine, []) or []
        if not isinstance(raw_windows, list):
            _add(
                errors,
                "shift_interval",
                "machine shifts must be a list",
                machine=machine,
            )
            raw_windows = []
        parsed_windows = []
        for index, row in enumerate(raw_windows):
            pair = _interval(row)
            if pair is None:
                _add(
                    errors,
                    "shift_interval",
                    "shift must contain finite start_sec/end_sec",
                    machine=machine,
                    index=index,
                )
                continue
            start, end = pair
            parsed_windows.append((start, end, index))
            if end <= start:
                _add(
                    errors,
                    "shift_interval",
                    "shift end must be after shift start",
                    machine=machine,
                    index=index,
                    start_sec=start,
                    end_sec=end,
                )
            if start < 0 or (calendar_horizon > 0 and end > calendar_horizon):
                _add(
                    errors,
                    "shift_horizon",
                    "shift must lie inside the planning horizon",
                    machine=machine,
                    index=index,
                    start_sec=start,
                    end_sec=end,
                    horizon_sec=calendar_horizon,
                )
        previous_end = None
        for start, end, index in sorted(parsed_windows):
            if previous_end is not None and start < previous_end - 1e-9:
                _add(
                    errors,
                    "overlapping_shifts",
                    "nominal shifts on one machine may not overlap",
                    machine=machine,
                    index=index,
                )
            previous_end = end if previous_end is None else max(previous_end, end)

        raw_blocks = downtime_map.get(machine, []) or []
        if not isinstance(raw_blocks, list):
            _add(
                errors,
                "downtime_interval",
                "machine downtime must be a list",
                machine=machine,
            )
            raw_blocks = []
        for index, block in enumerate(raw_blocks):
            pair = _interval(block)
            if pair is None:
                _add(
                    errors,
                    "downtime_interval",
                    "downtime must be finite {start_sec,end_sec} or [start,end]",
                    machine=machine,
                    index=index,
                )
                continue
            start, end = pair
            if end <= start:
                _add(
                    errors,
                    "downtime_interval",
                    "downtime end must be after start",
                    machine=machine,
                    index=index,
                    start_sec=start,
                    end_sec=end,
                )
            if start < 0 or (calendar_horizon > 0 and end > calendar_horizon):
                _add(
                    errors,
                    "downtime_horizon",
                    "downtime must lie inside the planning horizon",
                    machine=machine,
                    index=index,
                    start_sec=start,
                    end_sec=end,
                    horizon_sec=calendar_horizon,
                )

    demand_map = scenario.get("demand_by_product", {}) or {}
    if not isinstance(demand_map, Mapping):
        _add(errors, "demand", "demand_by_product must be a mapping")
        demand_map = {}
    for product, quantity in demand_map.items():
        if product not in routes:
            _add(
                errors,
                "demand_product",
                "demand references an unknown product route",
                product=product,
            )
        _quantity(
            errors,
            rule="negative_demand",
            detail="demand cannot be negative",
            value=quantity,
            product=product,
        )

    if "_service_demand_by_product" in scenario:
        service_map = scenario.get("_service_demand_by_product") or {}
        if not isinstance(service_map, Mapping):
            _add(
                errors,
                "service_demand",
                "_service_demand_by_product must be a mapping",
            )
        else:
            for product, quantity in service_map.items():
                if product not in routes:
                    _add(
                        errors,
                        "service_demand",
                        "service demand references an unknown route",
                        product=product,
                    )
                _quantity(
                    errors,
                    rule="service_demand",
                    detail="service demand cannot be negative",
                    value=quantity,
                    product=product,
                )

    quantity_maps = {
        "usable_inventory": scenario.get("usable_inventory", {}) or {},
        "direct_requirements": scenario.get("direct_requirements", {}) or {},
        "line_rework_requested": scenario.get("line_rework_requested", {}) or {},
        "main_compound_planned_batches": scenario.get(
            "main_compound_planned_batches", {}
        ) or {},
    }
    for field, mapping in quantity_maps.items():
        if not isinstance(mapping, Mapping):
            _add(errors, "scenario_compound", f"{field} must be a mapping", field=field)
            continue
        for compound, value in mapping.items():
            if compound not in compounds:
                _add(
                    errors,
                    "scenario_compound",
                    f"{field} references an unknown compound",
                    field=field,
                    compound=compound,
                )
            _quantity(
                errors,
                rule="negative_value",
                detail=f"{field} cannot contain negative values",
                value=value,
                field=field,
                compound=compound,
            )

    release_map = scenario.get("release_by_compound_sec", {}) or {}
    if not isinstance(release_map, Mapping):
        _add(
            errors,
            "release_time",
            "release_by_compound_sec must be a mapping",
        )
    else:
        for compound, value in release_map.items():
            if compound not in compounds:
                _add(
                    errors,
                    "scenario_compound",
                    "release_by_compound_sec references an unknown compound",
                    field="release_by_compound_sec",
                    compound=compound,
                )
            release = _nonnegative_number(
                errors,
                rule="release_time",
                detail="release time cannot be negative",
                value=value,
                compound=compound,
            )
            if release is not None and calendar_horizon > 0 and release > calendar_horizon:
                warnings.append(
                    {
                        "rule": "release_after_horizon",
                        "detail": "release time lies after the planning horizon",
                        "compound": compound,
                        "value": release,
                    }
                )

    blocked = scenario.get("blocked_compounds", []) or []
    if not isinstance(blocked, Sequence) or isinstance(blocked, (str, bytes)):
        _add(errors, "blocked_compound", "blocked_compounds must be a list")
    else:
        for compound in blocked:
            if compound not in compounds:
                _add(
                    errors,
                    "blocked_compound",
                    "blocked_compounds contains an unknown compound",
                    compound=compound,
                )

    due_map = scenario.get("due_by_product_sec", {}) or {}
    if not isinstance(due_map, Mapping):
        _add(errors, "due_product", "due_by_product_sec must be a mapping")
    else:
        for product, due in due_map.items():
            if product not in routes:
                _add(
                    errors,
                    "due_product",
                    "due_by_product_sec references an unknown route",
                    product=product,
                )
            _nonnegative_number(
                errors,
                rule="due_time",
                detail="due time cannot be negative",
                value=due,
                product=product,
            )

    priority_map = scenario.get("product_priority", {}) or {}
    if not isinstance(priority_map, Mapping):
        _add(errors, "product_priority", "product_priority must be a mapping")
    else:
        for product, value in priority_map.items():
            if product not in routes:
                _add(
                    errors,
                    "product_priority",
                    "product_priority references an unknown route",
                    product=product,
                )
            if _finite(value) is None:
                _add(
                    errors,
                    "product_priority",
                    "product priority must be finite numeric",
                    product=product,
                    value=value,
                )

    fixed_jobs = scenario.get("fixed_jobs", {}) or {}
    if not isinstance(fixed_jobs, Mapping):
        _add(errors, "fixed_jobs", "fixed_jobs must be a mapping")
    else:
        for job_id, spec in fixed_jobs.items():
            if not isinstance(spec, Mapping):
                _add(
                    errors,
                    "fixed_jobs",
                    "fixed job specification must be a mapping",
                    job_id=job_id,
                )
                continue
            if "machine" in spec and str(spec["machine"]) not in machines:
                _add(
                    errors,
                    "fixed_jobs",
                    "fixed job references an unknown machine",
                    job_id=job_id,
                    machine=spec.get("machine"),
                )
            if "start_sec" in spec:
                _nonnegative_number(
                    errors,
                    rule="fixed_jobs",
                    detail="fixed start_sec cannot be negative",
                    value=spec.get("start_sec"),
                    job_id=job_id,
                )

    baseline = scenario.get("baseline_schedule", scenario.get("baseline_jobs", {}))
    if baseline:
        rows = []
        if isinstance(baseline, Mapping):
            rows = [(str(job_id), spec) for job_id, spec in baseline.items()]
        elif isinstance(baseline, list):
            rows = [
                (str(spec.get("job_id", "")), spec)
                for spec in baseline
                if isinstance(spec, Mapping)
            ]
            if len(rows) != len(baseline):
                _add(
                    errors,
                    "baseline_schedule",
                    "baseline_schedule list must contain only row mappings",
                )
        else:
            _add(
                errors,
                "baseline_schedule",
                "baseline_schedule must be a mapping or list",
            )
        for job_id, spec in rows:
            if not job_id:
                _add(
                    errors,
                    "baseline_schedule",
                    "baseline row is missing job_id",
                )
                continue
            if not isinstance(spec, Mapping):
                _add(
                    errors,
                    "baseline_schedule",
                    "baseline job specification must be a mapping",
                    job_id=job_id,
                )
                continue
            if "machine" in spec and str(spec["machine"]) not in machines:
                _add(
                    errors,
                    "baseline_schedule",
                    "baseline row references an unknown machine",
                    job_id=job_id,
                    machine=spec.get("machine"),
                )
            if "start_sec" in spec:
                _nonnegative_number(
                    errors,
                    rule="baseline_schedule",
                    detail="baseline start_sec cannot be negative",
                    value=spec.get("start_sec"),
                    job_id=job_id,
                )

    if bool((scenario.get("production_utility_policy", {}) or {}).get("enabled", False)):
        service = {
            str(product): int(quantity)
            for product, quantity in scenario.get(
                "_service_demand_by_product",
                scenario.get("demand_by_product", {}),
            ).items()
            if _integer_like(quantity) is not None
        }
        production_target = {
            str(product): int(quantity)
            for product, quantity in scenario.get("demand_by_product", {}).items()
            if _integer_like(quantity) is not None
        }
        surplus_products = {
            product
            for product, demand in service.items()
            if production_target.get(product, demand) > demand
        }
        usable = scenario.get("usable_inventory", {}) or {}
        if surplus_products and isinstance(usable, Mapping):
            demanded_products = {
                product
                for product, demand in service.items()
                if demand > 0 and product in routes
            }
            for compound, raw_quantity in usable.items():
                quantity = _finite(raw_quantity)
                if quantity is None or quantity <= 0:
                    continue
                consumers = sorted(
                    product
                    for product in demanded_products
                    if compound in routes.get(product, [])
                )
                if len(consumers) < 2:
                    continue
                if not any(product in surplus_products for product in consumers):
                    continue
                _add(
                    errors,
                    "surplus_shared_inventory",
                    "route-safe surplus with positive shared usable intermediate "
                    "inventory is not yet safe: shared allocation is preprocessing, "
                    "so optional surplus could reserve stock needed for service",
                    compound=compound,
                    usable_quantity=quantity,
                    consumers=consumers,
                    surplus_products=sorted(set(consumers) & surplus_products),
                )

    return {
        "valid": not errors,
        "error_count": len(errors),
        "errors": errors,
        "warning_count": len(warnings),
        "warnings": warnings,
        "parameter_provenance": parameter_provenance_summary(plant, scenario),
    }


def parameter_provenance_summary(
    plant: Dict[str, Any], scenario: Dict[str, Any]
) -> Dict[str, Any]:
    """Count declared parameters by provenance so a run can report its own gaps."""
    rows = _provisional_report(plant, scenario)
    summary: Dict[str, Any] = {"unset": 0, "provisional": 0, "configured": 0}
    for row in rows:
        state = str(row.get("state", ""))
        if state in summary:
            summary[state] += 1
        if row.get("configured"):
            summary["configured"] += 1
    return summary


def assert_valid_inputs(plant: Dict[str, Any], scenario: Dict[str, Any]) -> None:
    report = validate_inputs(plant, scenario)
    if report["valid"]:
        return
    preview = "; ".join(
        f"{item['rule']}: {item['detail']}" for item in report["errors"][:5]
    )
    if report["error_count"] > 5:
        preview += f"; +{report['error_count'] - 5} more"
    raise ValueError(
        f"Invalid Banbury APS input ({report['error_count']} error(s)): {preview}"
    )

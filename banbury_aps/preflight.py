from __future__ import annotations

from typing import Any, Dict, List, Tuple


def _add(
    errors: List[Dict[str, Any]],
    rule: str,
    detail: str,
    **context: Any,
) -> None:
    errors.append({"rule": rule, "detail": detail, **context})


def validate_inputs(
    plant: Dict[str, Any], scenario: Dict[str, Any]
) -> Dict[str, Any]:
    """Validate structural planning inputs before model construction.

    This intentionally checks deterministic data integrity, not optimization
    feasibility. Capacity/precedence feasibility remains the solver's job.
    """
    errors: List[Dict[str, Any]] = []
    warnings: List[Dict[str, Any]] = []

    machines = set(plant.get("machines", {}))
    compounds = set(plant.get("compounds", {}))
    routes = plant.get("routes", {})
    horizon = int(scenario.get("horizon_sec", 0) or 0)

    if horizon <= 0:
        _add(errors, "horizon", "horizon_sec must be positive", value=horizon)

    # Basic temporal/solver controls. Soft due dates may lie beyond the horizon,
    # but negative clock values are not meaningful in the scenario time axis.
    for field in ("default_due_sec", "direct_due_sec"):
        if field in scenario and scenario[field] is not None:
            value = float(scenario[field])
            if value < 0:
                _add(
                    errors,
                    "due_time",
                    f"{field} cannot be negative",
                    field=field,
                    value=value,
                )

    if scenario.get("solver_time_limit_sec") is not None:
        value = float(scenario["solver_time_limit_sec"])
        if value <= 0:
            _add(
                errors,
                "solver_time_limit",
                "solver_time_limit_sec must be positive",
                value=value,
            )

    if scenario.get("mip_rel_gap") is not None:
        value = float(scenario["mip_rel_gap"])
        if value < 0:
            _add(
                errors,
                "mip_rel_gap",
                "mip_rel_gap cannot be negative",
                value=value,
            )

    for field in ("exact_job_threshold", "exact_arc_threshold"):
        if scenario.get(field) is not None:
            value = int(scenario[field])
            if value < 0:
                _add(
                    errors,
                    "solver_threshold",
                    f"{field} cannot be negative",
                    field=field,
                    value=value,
                )

    freeze = scenario.get("freeze_until_sec")
    if freeze is not None and float(freeze) < 0:
        _add(
            errors,
            "freeze_boundary",
            "freeze_until_sec cannot be negative",
            value=freeze,
        )

    # Plant master-data integrity.
    if not machines:
        _add(errors, "machines", "plant.machines is empty")
    if not compounds:
        _add(errors, "compounds", "plant.compounds is empty")

    for compound, spec in plant.get("compounds", {}).items():
        mix = spec.get("mix_sec", {})
        for machine in mix:
            if machine not in machines:
                _add(
                    errors,
                    "unknown_machine",
                    "compound mix_sec references an unknown machine",
                    compound=compound,
                    machine=machine,
                )
        for machine, value in mix.items():
            if value is not None and float(value) <= 0:
                _add(
                    errors,
                    "mix_time",
                    "processing time must be positive or null",
                    compound=compound,
                    machine=machine,
                    value=value,
                )
        age = spec.get("age_after_sec", 0)
        if age is not None and float(age) < 0:
            _add(
                errors,
                "aging_time",
                "age_after_sec cannot be negative",
                compound=compound,
                value=age,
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
            if compound not in compounds:
                _add(
                    errors,
                    "route_compound",
                    "route references an unknown compound",
                    product=product,
                    compound=compound,
                )

    for product, coeffs in plant.get("route_stage_coefficients", {}).items():
        if product not in routes:
            _add(
                errors,
                "coefficient_product",
                "route_stage_coefficients references an unknown route",
                product=product,
            )
        for compound, value in coeffs.items():
            if compound not in compounds:
                _add(
                    errors,
                    "coefficient_compound",
                    "route coefficient references an unknown compound",
                    product=product,
                    compound=compound,
                )
            if float(value) <= 0:
                _add(
                    errors,
                    "coefficient_value",
                    "route-stage coefficient must be positive",
                    product=product,
                    compound=compound,
                    value=value,
                )

    for rework, main in plant.get("line_rework_to_main", {}).items():
        if rework not in compounds or main not in compounds:
            _add(
                errors,
                "rework_mapping",
                "line-rework mapping references an unknown compound",
                rework=rework,
                main=main,
            )

    for name, weight in plant.get("objective_weights", {}).items():
        if float(weight) < 0:
            _add(
                errors,
                "objective_weight",
                "objective weights must be non-negative",
                name=name,
                value=weight,
            )

    # Scenario calendar integrity.
    for machine in scenario.get("shifts", {}):
        if machine not in machines:
            _add(
                errors,
                "scenario_machine",
                "scenario shifts reference an unknown machine",
                machine=machine,
            )

    for machine in machines:
        windows = sorted(
            scenario.get("shifts", {}).get(machine, []),
            key=lambda row: (
                float(row.get("start_sec", 0)),
                float(row.get("end_sec", 0)),
            ),
        )
        previous_end = None
        for index, row in enumerate(windows):
            start = float(row.get("start_sec", 0))
            end = float(row.get("end_sec", 0))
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
            if start < 0 or (horizon > 0 and end > horizon):
                _add(
                    errors,
                    "shift_horizon",
                    "shift must lie inside the planning horizon",
                    machine=machine,
                    index=index,
                    start_sec=start,
                    end_sec=end,
                    horizon_sec=horizon,
                )
            if previous_end is not None and start < previous_end:
                _add(
                    errors,
                    "overlapping_shifts",
                    "nominal shifts on one machine may not overlap",
                    machine=machine,
                    index=index,
                )
            previous_end = max(previous_end or end, end)

        for index, block in enumerate(
            scenario.get("machine_downtime", {}).get(machine, [])
        ):
            if isinstance(block, dict):
                start = float(block.get("start_sec", 0))
                end = float(block.get("end_sec", 0))
            elif isinstance(block, (list, tuple)) and len(block) == 2:
                start, end = map(float, block)
            else:
                _add(
                    errors,
                    "downtime_interval",
                    "downtime must be {start_sec,end_sec} or [start,end]",
                    machine=machine,
                    index=index,
                )
                continue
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
            if start < 0 or (horizon > 0 and end > horizon):
                _add(
                    errors,
                    "downtime_horizon",
                    "downtime must lie inside the planning horizon",
                    machine=machine,
                    index=index,
                    start_sec=start,
                    end_sec=end,
                    horizon_sec=horizon,
                )

    # Scenario master-data references and quantities.
    for product, quantity in scenario.get("demand_by_product", {}).items():
        if product not in routes:
            _add(
                errors,
                "demand_product",
                "demand references an unknown product route",
                product=product,
            )
        if float(quantity) < 0:
            _add(
                errors,
                "negative_demand",
                "demand cannot be negative",
                product=product,
                value=quantity,
            )

    compound_maps = {
        "usable_inventory": scenario.get("usable_inventory", {}),
        "direct_requirements": scenario.get("direct_requirements", {}),
        "release_by_compound_sec": scenario.get("release_by_compound_sec", {}),
        "line_rework_requested": scenario.get("line_rework_requested", {}),
        "main_compound_planned_batches": scenario.get(
            "main_compound_planned_batches", {}
        ),
    }
    for field, mapping in compound_maps.items():
        for compound, value in mapping.items():
            if compound not in compounds:
                _add(
                    errors,
                    "scenario_compound",
                    f"{field} references an unknown compound",
                    field=field,
                    compound=compound,
                )
            if float(value) < 0:
                _add(
                    errors,
                    "negative_value",
                    f"{field} cannot contain negative values",
                    field=field,
                    compound=compound,
                    value=value,
                )

    for compound in scenario.get("blocked_compounds", []):
        if compound not in compounds:
            _add(
                errors,
                "blocked_compound",
                "blocked_compounds contains an unknown compound",
                compound=compound,
            )

    for product, due in scenario.get("due_by_product_sec", {}).items():
        if product not in routes:
            _add(
                errors,
                "due_product",
                "due_by_product_sec references an unknown route",
                product=product,
            )
        if float(due) < 0:
            _add(
                errors,
                "due_time",
                "due time cannot be negative",
                product=product,
                value=due,
            )

    # Surplus expansion currently happens before route generation. Shared usable
    # intermediate inventory is consumed deterministically during route generation,
    # not jointly allocated inside the optimizer. If a surplus-expanded product and
    # another service product share positive usable stock, optional surplus could
    # otherwise reserve stock that should remain available to customer service.
    # Until shared-stock allocation becomes an endogenous exact decision, reject
    # that unsafe combination rather than silently violating service-first policy.
    if bool(scenario.get("production_utility_policy", {}).get("enabled", False)):
        service = {
            str(product): int(quantity)
            for product, quantity in scenario.get(
                "_service_demand_by_product",
                scenario.get("demand_by_product", {}),
            ).items()
        }
        production_target = {
            str(product): int(quantity)
            for product, quantity in scenario.get("demand_by_product", {}).items()
        }
        surplus_products = {
            product
            for product, demand in service.items()
            if production_target.get(product, demand) > demand
        }
        usable = scenario.get("usable_inventory", {})
        if surplus_products:
            demanded_products = {
                product
                for product, demand in service.items()
                if demand > 0 and product in routes
            }
            for compound, raw_quantity in usable.items():
                quantity = float(raw_quantity)
                if quantity <= 0:
                    continue
                consumers = sorted(
                    product
                    for product in demanded_products
                    if compound in routes.get(product, [])
                )
                if len(consumers) < 2:
                    continue
                if not any(
                    product in surplus_products for product in consumers
                ):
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
                    surplus_products=sorted(
                        set(consumers) & surplus_products
                    ),
                )

    return {
        "valid": not errors,
        "error_count": len(errors),
        "errors": errors,
        "warning_count": len(warnings),
        "warnings": warnings,
    }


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

from __future__ import annotations

from copy import deepcopy
from math import ceil, isfinite
from typing import Any, Dict, Mapping

from .capacity_policy import expand_shift_tiers


def _finite_float(value: Any, field: str) -> float:
    try:
        parsed = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field} must be numeric, got {value!r}") from exc
    if not isfinite(parsed):
        raise ValueError(f"{field} must be finite, got {value!r}")
    return parsed


def _batch_int(value: Any, field: str) -> int:
    parsed = _finite_float(value, field)
    rounded = round(parsed)
    if abs(parsed - rounded) > 1e-9:
        raise ValueError(f"{field} must be an integer batch quantity, got {value!r}")
    return int(rounded)


def _strict_bool(value: Any, field: str) -> bool:
    if not isinstance(value, bool):
        raise ValueError(f"{field} must be a boolean")
    return value


def _mapping_field(container: Mapping[str, Any], field: str) -> Mapping[str, Any]:
    value = container.get(field, {})
    if not isinstance(value, Mapping):
        raise ValueError(f"{field} must be a mapping")
    return value


def _validate_early_boolean_contract(scenario: Mapping[str, Any]) -> None:
    """Reject truthy non-booleans before preparation can mutate semantics.

    Public preflight runs after scenario preparation in several entry points. These
    particular flags are interpreted during preparation/normalization itself, so
    waiting for later validation would be too late: for example ``"false"`` is a
    truthy Python string and could expand surplus or merge capacity first.
    """
    for field, default in (
        ("allow_unmet", True),
        ("continuous_capacity_windows", True),
    ):
        if field in scenario:
            _strict_bool(scenario.get(field, default), field)

    production = _mapping_field(scenario, "production_utility_policy")
    if "enabled" in production:
        _strict_bool(
            production.get("enabled"),
            "production_utility_policy.enabled",
        )

    # Shift extension is also interpreted during preparation. The capacity-policy
    # layer independently enforces this same rule; checking it here keeps the whole
    # preparation contract explicit before any transformation is attempted.
    extension = _mapping_field(scenario, "shift_extension_policy")
    if "enabled" in extension:
        _strict_bool(
            extension.get("enabled"),
            "shift_extension_policy.enabled",
        )


def order_shared_inventory_consumers(scenario: Mapping[str, Any]) -> Dict[str, Any]:
    """Make shared-inventory allocation deterministic by priority/due date."""
    out = deepcopy(dict(scenario))
    demand_source = out.get("demand_by_product", {})
    if not isinstance(demand_source, Mapping):
        raise ValueError("demand_by_product must be a mapping")
    demand = dict(demand_source)
    if not demand:
        return out

    priority_source = out.get("product_priority", {})
    if not isinstance(priority_source, Mapping):
        raise ValueError("product_priority must be a mapping")
    due_source = out.get("due_by_product_sec", {})
    if not isinstance(due_source, Mapping):
        raise ValueError("due_by_product_sec must be a mapping")

    priority = {
        str(key): _finite_float(value, f"product_priority[{key!r}]")
        for key, value in priority_source.items()
    }
    dues = {
        str(key): _finite_float(value, f"due_by_product_sec[{key!r}]")
        for key, value in due_source.items()
    }
    default_due = _finite_float(
        out.get("default_due_sec", out.get("horizon_sec", 0)),
        "default_due_sec",
    )
    original_index = {
        str(product): idx for idx, product in enumerate(demand)
    }
    ordered = sorted(
        demand,
        key=lambda product: (
            -priority.get(str(product), 0.0),
            dues.get(str(product), default_due),
            original_index[str(product)],
        ),
    )
    out["demand_by_product"] = {
        product: demand[product] for product in ordered
    }
    return out


def _add_route_safe_surplus_lots(scenario: Mapping[str, Any]) -> Dict[str, Any]:
    """Expand service demand to a finite, route-safe optional production target.

    Original customer demand is retained in ``_service_demand_by_product``. The
    core route generator receives a larger production target, so optional Final
    output is accompanied by its required upstream route, aging and precedence.

    The function is intentionally idempotent. A scenario carrying the internal
    ``_service_demand_by_product`` marker is treated as already prepared and its
    public production target must still agree with the active policy.
    """
    out = deepcopy(dict(scenario))
    raw_policy = _mapping_field(out, "production_utility_policy")
    policy = dict(raw_policy)
    enabled = _strict_bool(
        policy.get("enabled", False),
        "production_utility_policy.enabled",
    )
    policy["enabled"] = enabled
    already_prepared = "_service_demand_by_product" in out

    service_source = out.get(
        "_service_demand_by_product", out.get("demand_by_product", {})
    )
    if not isinstance(service_source, Mapping):
        raise ValueError("demand_by_product must be a mapping")
    service = {
        str(product): _batch_int(qty, f"demand_by_product[{product!r}]")
        for product, qty in service_source.items()
    }
    out["_service_demand_by_product"] = service

    if not enabled:
        if already_prepared:
            current_target_source = out.get("demand_by_product", {})
            if not isinstance(current_target_source, Mapping):
                raise ValueError("demand_by_product must be a mapping")
            current_target = {
                str(product): _batch_int(
                    qty, f"demand_by_product[{product!r}]"
                )
                for product, qty in current_target_source.items()
            }
            if current_target != service:
                raise ValueError(
                    "Prepared scenario is inconsistent: production utility is "
                    "disabled but demand_by_product differs from the stored "
                    "_service_demand_by_product. Re-prepare from the raw scenario "
                    "instead of mutating internal prepared fields."
                )

        # Both exact and audit layers read the same prepared scenario. Explicitly
        # zero marginal utility so disabled production utility cannot value usable
        # Final stock or accidental surplus.
        policy["enabled"] = False
        policy["surplus_to_target_value"] = 0.0
        policy["surplus_beyond_target_value"] = 0.0
        out["production_utility_policy"] = policy
        out["demand_by_product"] = dict(service)
        return out

    allow_unmet = _strict_bool(out.get("allow_unmet", True), "allow_unmet")
    if not allow_unmet:
        raise ValueError(
            "production_utility_policy currently requires allow_unmet=true: "
            "otherwise expanded surplus route lots would be interpreted as hard "
            "mandatory demand. Use allow_unmet=true with hierarchical_v3, whose "
            "first stages protect customer service before surplus utility."
        )

    multiplier = _finite_float(
        policy.get("max_production_multiplier", 1.0),
        "production_utility_policy.max_production_multiplier",
    )
    if multiplier < 1.0:
        raise ValueError(
            "production_utility_policy.max_production_multiplier must be >= 1"
        )

    explicit_raw = policy.get("max_production_by_product", {})
    target_raw = policy.get("target_surplus_by_product", {})
    if not isinstance(explicit_raw, Mapping):
        raise ValueError(
            "production_utility_policy.max_production_by_product must be a mapping"
        )
    if not isinstance(target_raw, Mapping):
        raise ValueError(
            "production_utility_policy.target_surplus_by_product must be a mapping"
        )

    explicit = {
        str(product): _batch_int(
            qty,
            f"production_utility_policy.max_production_by_product[{product!r}]",
        )
        for product, qty in explicit_raw.items()
    }
    target_surplus = {
        str(product): _batch_int(
            qty,
            f"production_utility_policy.target_surplus_by_product[{product!r}]",
        )
        for product, qty in target_raw.items()
    }

    if any(quantity < 0 for quantity in explicit.values()):
        raise ValueError(
            "production_utility_policy.max_production_by_product cannot be negative"
        )
    if any(quantity < 0 for quantity in target_surplus.values()):
        raise ValueError(
            "production_utility_policy.target_surplus_by_product cannot be negative"
        )

    unknown = (set(explicit) | set(target_surplus)) - set(service)
    if unknown:
        raise ValueError(
            "production_utility_policy references product(s) absent from "
            f"demand_by_product: {', '.join(sorted(unknown))}"
        )

    unsupported_zero_demand = sorted(
        product
        for product in (set(explicit) | set(target_surplus))
        if service.get(product, 0) <= 0
        and (
            explicit.get(product, 0) > 0
            or target_surplus.get(product, 0) > 0
        )
    )
    if unsupported_zero_demand:
        raise ValueError(
            "production_utility_policy positive surplus/cap currently requires "
            "positive customer demand; zero-demand stock-building is not modeled "
            "for: "
            + ", ".join(unsupported_zero_demand)
        )

    alpha = _finite_float(
        policy.get("surplus_to_target_value", 0.25),
        "production_utility_policy.surplus_to_target_value",
    )
    beta = _finite_float(
        policy.get("surplus_beyond_target_value", 0.05),
        "production_utility_policy.surplus_beyond_target_value",
    )
    if beta < 0 or alpha < beta:
        raise ValueError(
            "production_utility_policy requires "
            "surplus_to_target_value >= surplus_beyond_target_value >= 0"
        )
    policy["surplus_to_target_value"] = alpha
    policy["surplus_beyond_target_value"] = beta
    policy["max_production_multiplier"] = multiplier

    expanded: Dict[str, int] = {}
    for product, demand in service.items():
        default_cap = int(ceil(demand * multiplier))
        cap = int(explicit.get(product, default_cap))
        if cap < demand:
            raise ValueError(
                "production_utility_policy maximum production cannot be below "
                f"service demand for {product}: cap={cap}, demand={demand}"
            )

        target = int(target_surplus.get(product, 0))
        available_surplus = cap - demand
        if target > available_surplus:
            raise ValueError(
                "production_utility_policy.target_surplus_by_product exceeds the "
                f"configured production cap for {product}: target_surplus={target}, "
                f"maximum_surplus={available_surplus}"
            )
        expanded[product] = cap

    if already_prepared:
        current_target_source = out.get("demand_by_product", {})
        if not isinstance(current_target_source, Mapping):
            raise ValueError("demand_by_product must be a mapping")
        current_target = {
            str(product): _batch_int(
                qty, f"demand_by_product[{product!r}]"
            )
            for product, qty in current_target_source.items()
        }
        if current_target != expanded:
            raise ValueError(
                "Prepared scenario production target is inconsistent with "
                "production_utility_policy/service demand; prepare from the raw "
                "scenario again instead of mutating _service_demand_by_product or "
                "demand_by_product independently."
            )
        out["production_utility_policy"] = policy
        return out

    out["production_utility_policy"] = policy
    out["demand_by_product"] = expanded
    return out


def prepare_operational_scenario(scenario: Mapping[str, Any]) -> Dict[str, Any]:
    """One shared state-preparation path for initial solves and replanning.

    Replanning is not a separate model: send the current baseline, freeze boundary,
    downtime/material state and remaining demand through this function, then run the
    ordinary solver and validator.
    """
    if not isinstance(scenario, Mapping):
        raise ValueError("scenario must be a mapping")
    _validate_early_boolean_contract(scenario)
    out = _add_route_safe_surplus_lots(scenario)
    out = order_shared_inventory_consumers(out)
    return expand_shift_tiers(out)

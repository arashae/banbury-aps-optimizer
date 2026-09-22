from __future__ import annotations

from copy import deepcopy
from math import ceil
from typing import Any, Dict, Mapping

from .capacity_policy import expand_shift_tiers


def order_shared_inventory_consumers(scenario: Mapping[str, Any]) -> Dict[str, Any]:
    """Make shared-inventory allocation deterministic by priority/due date."""
    out = deepcopy(dict(scenario))
    demand = dict(out.get("demand_by_product", {}))
    if not demand:
        return out
    priority = {
        str(key): float(value)
        for key, value in out.get("product_priority", {}).items()
    }
    dues = {
        str(key): float(value)
        for key, value in out.get("due_by_product_sec", {}).items()
    }
    default_due = float(
        out.get("default_due_sec", out.get("horizon_sec", 0))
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
    core route generator receives a larger *production target*, so every optional
    Final lot is accompanied by its required upstream route, aging and precedence.

    ``max_production_multiplier`` and ``max_production_by_product`` are genuine
    upper bounds. ``target_surplus_by_product`` controls the high-value utility
    band inside that bound; it must never silently enlarge the configured cap.

    Current generator contract: optional surplus requires ``allow_unmet: true``.
    With ``allow_unmet: false`` every expanded lot would become mandatory, turning
    capacity-filling output into hard customer demand. Fail fast instead.

    Current objective contract also defines surplus utility only for products with
    positive customer demand. Positive stock-building targets for a zero-demand
    product are rejected until a separate inventory-building utility is modeled.

    The function is intentionally idempotent. Already-prepared scenarios are still
    fully revalidated, including the stored expanded target, before being returned.
    """
    out = deepcopy(dict(scenario))
    policy = dict(out.get("production_utility_policy", {}))
    enabled = bool(policy.get("enabled", False))
    already_prepared = "_service_demand_by_product" in out
    service_source = out.get(
        "_service_demand_by_product", out.get("demand_by_product", {})
    )
    service = {
        str(product): int(qty) for product, qty in service_source.items()
    }
    out["_service_demand_by_product"] = service

    if not enabled:
        # Both the exact model and the independent policy audit read the same
        # prepared scenario. Zero the marginal utility explicitly so a disabled
        # policy cannot report/optimize utility merely because usable Final stock
        # already exceeds service demand.
        policy["enabled"] = False
        policy["surplus_to_target_value"] = 0.0
        policy["surplus_beyond_target_value"] = 0.0
        out["production_utility_policy"] = policy
        return out

    if not bool(out.get("allow_unmet", True)):
        raise ValueError(
            "production_utility_policy currently requires allow_unmet=true: "
            "otherwise expanded surplus route lots would be interpreted as hard "
            "mandatory demand. Use allow_unmet=true with hierarchical_v3, whose "
            "first stages protect customer service before surplus utility."
        )

    multiplier = float(policy.get("max_production_multiplier", 1.0))
    if multiplier < 1.0:
        raise ValueError(
            "production_utility_policy.max_production_multiplier must be >= 1"
        )

    explicit = {
        str(product): int(qty)
        for product, qty in policy.get(
            "max_production_by_product", {}
        ).items()
    }
    target_surplus = {
        str(product): int(qty)
        for product, qty in policy.get(
            "target_surplus_by_product", {}
        ).items()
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

    alpha = float(policy.get("surplus_to_target_value", 0.25))
    beta = float(policy.get("surplus_beyond_target_value", 0.05))
    if beta < 0 or alpha < beta:
        raise ValueError(
            "production_utility_policy requires "
            "surplus_to_target_value >= surplus_beyond_target_value >= 0"
        )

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
        current_target = {
            str(product): int(qty)
            for product, qty in out.get("demand_by_product", {}).items()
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
    out = _add_route_safe_surplus_lots(scenario)
    out = order_shared_inventory_consumers(out)
    return expand_shift_tiers(out)

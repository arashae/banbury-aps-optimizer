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
    """Expand demand into complete routes for optional capacity-filling output.

    Original demand is kept in ``_service_demand_by_product``. The core route
    generator sees a larger production target and therefore creates every upstream
    Master and aging flow; surplus Final jobs are never added in isolation.

    Important current contract: route-safe surplus uses optional generated lots,
    which relies on ``allow_unmet: true``. With ``allow_unmet: false`` the current
    core generator marks every expanded route lot mandatory, including surplus.
    Failing fast here is safer than silently converting a soft production target
    into a hard requirement. A future job-generator revision may distinguish hard
    service lots from optional surplus lots directly.
    """
    out = deepcopy(dict(scenario))
    policy = out.get("production_utility_policy", {})
    already_prepared = "_service_demand_by_product" in out
    service_source = out.get(
        "_service_demand_by_product", out.get("demand_by_product", {})
    )
    service = {
        str(product): int(qty) for product, qty in service_source.items()
    }
    out["_service_demand_by_product"] = service

    if not bool(policy.get("enabled", False)) or already_prepared:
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

    alpha = float(policy.get("surplus_to_target_value", 0.25))
    beta = float(policy.get("surplus_beyond_target_value", 0.05))
    if beta < 0 or alpha < beta:
        raise ValueError(
            "production_utility_policy requires "
            "surplus_to_target_value >= surplus_beyond_target_value >= 0"
        )

    expanded: Dict[str, int] = {}
    for product, demand in service.items():
        cap = explicit.get(product, ceil(demand * multiplier))
        cap = max(
            int(demand),
            int(cap),
            int(demand) + max(0, target_surplus.get(product, 0)),
        )
        expanded[product] = cap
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

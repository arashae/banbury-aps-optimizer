from __future__ import annotations

from copy import deepcopy
from typing import Any, Dict, Mapping

from .capacity_policy import expand_shift_tiers


def order_shared_inventory_consumers(scenario: Mapping[str, Any]) -> Dict[str, Any]:
    """Make shared-inventory allocation deterministic by priority/due date.

    The route generator consumes usable shared intermediates in demand mapping order.
    Reordering the mapping here makes the intended policy explicit without duplicating
    the route-generation logic.
    """
    out = deepcopy(dict(scenario))
    demand = dict(out.get("demand_by_product", {}))
    if not demand:
        return out

    priority = {
        str(k): float(v) for k, v in out.get("product_priority", {}).items()
    }
    dues = {str(k): float(v) for k, v in out.get("due_by_product_sec", {}).items()}
    default_due = float(out.get("default_due_sec", out.get("horizon_sec", 0)))
    original_index = {str(product): idx for idx, product in enumerate(demand)}
    ordered = sorted(
        demand,
        key=lambda product: (
            -priority.get(str(product), 0.0),
            dues.get(str(product), default_due),
            original_index[str(product)],
        ),
    )
    out["demand_by_product"] = {product: demand[product] for product in ordered}
    return out


def prepare_operational_scenario(scenario: Mapping[str, Any]) -> Dict[str, Any]:
    """Apply shared operational policy before exact/heuristic/public API use."""
    out = order_shared_inventory_consumers(scenario)

    coverage = out.get("coverage_policy", {})
    if bool(coverage.get("enabled", False)):
        raise ValueError(
            "coverage_policy.enabled=true is not yet route-safe: surplus production "
            "must generate all upstream stages/inventory flows consistently. Keep it "
            "disabled until the route-aware coverage lot generator is implemented."
        )

    return expand_shift_tiers(out)

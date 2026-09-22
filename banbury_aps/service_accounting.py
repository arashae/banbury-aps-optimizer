from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Mapping, Sequence
from typing import Any, Dict


def service_demand(scenario: Mapping[str, Any]) -> Dict[str, int]:
    """Return positive customer demand before optional production expansion."""
    raw = scenario.get(
        "_service_demand_by_product", scenario.get("demand_by_product", {})
    )
    if not isinstance(raw, Mapping):
        return {}
    return {
        str(product): int(quantity)
        for product, quantity in raw.items()
        if int(quantity) > 0
    }


def final_stage_coefficient(
    product: str, plant: Mapping[str, Any]
) -> float:
    """Batches of the route Final compound per one final-equivalent product batch."""
    routes = plant.get("routes", {}) if isinstance(plant, Mapping) else {}
    route = routes.get(product, []) if isinstance(routes, Mapping) else []
    if not route:
        return 1.0
    final_compound = str(route[-1])
    coefficient_map = plant.get("route_stage_coefficients", {})
    value = 1.0
    if isinstance(coefficient_map, Mapping):
        per_product = coefficient_map.get(product, {})
        if isinstance(per_product, Mapping):
            value = float(per_product.get(final_compound, 1.0))
    if not math.isfinite(value) or value <= 0:
        raise ValueError(
            f"Invalid final-stage coefficient for {product}/{final_compound}: {value!r}"
        )
    return value


def assert_solver_service_accounting_supported(
    plant: Mapping[str, Any], scenario: Mapping[str, Any]
) -> None:
    """Fail fast on service cases not yet modeled identically by every solver path.

    The independent audit already supports these cases, but staged MILP v5 and the
    service-first constructive heuristic are being migrated to the same
    final-equivalent accounting. Until that migration is complete, silently solving
    an unsupported edge case would be worse than rejecting it explicitly.
    """
    demand = service_demand(scenario)
    routes = plant.get("routes", {}) if isinstance(plant, Mapping) else {}
    usable = scenario.get("usable_inventory", {})

    finals_to_products: Dict[str, list[str]] = defaultdict(list)
    for product in demand:
        route = routes.get(product, []) if isinstance(routes, Mapping) else []
        if not route:
            continue
        coefficient = final_stage_coefficient(product, plant)
        if abs(coefficient - 1.0) > 1e-12:
            raise ValueError(
                "Current exact/heuristic solver service balance requires a unit "
                "Final-stage route coefficient. The independent audit supports "
                f"final-equivalent conversion, but solver-native support is not "
                f"yet complete for {product}: coefficient={coefficient}."
            )
        finals_to_products[str(route[-1])].append(product)

    for final_compound, products in finals_to_products.items():
        if len(products) < 2:
            continue
        try:
            quantity = float(usable.get(final_compound, 0) or 0)
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError(
                f"usable_inventory[{final_compound!r}] must be numeric"
            ) from exc
        if quantity > 0:
            raise ValueError(
                "Positive usable Final inventory shared by multiple demanded "
                "products is not yet solver-native and could be double-counted by "
                "the exact/heuristic service balance. Final compound "
                f"{final_compound} is shared by: {', '.join(sorted(products))}."
            )


def _is_route_final(job: Any) -> bool:
    return (
        str(getattr(job, "source", "")) == "route"
        and int(getattr(job, "stage_index", 0))
        == int(getattr(job, "stage_count", 1)) - 1
    )


def generated_final_compound_batches_by_product(
    jobs_by_id: Mapping[str, Any],
) -> Dict[str, float]:
    """Return total generated Final-stage compound batches for each product."""
    totals: Dict[str, float] = {}
    seen = set()
    for job_id, job in jobs_by_id.items():
        canonical_id = str(getattr(job, "id", job_id))
        if canonical_id in seen or not _is_route_final(job):
            continue
        seen.add(canonical_id)
        product = str(getattr(job, "product", ""))
        totals[product] = totals.get(product, 0.0) + float(
            getattr(job, "qty", 0)
        )
    return totals


def allocated_final_inventory_equivalents(
    jobs_by_id: Mapping[str, Any],
    plant: Mapping[str, Any],
    scenario: Mapping[str, Any],
) -> Dict[str, float]:
    """Infer the Final inventory actually allocated during route generation.

    The lot generator consumes shared usable inventory sequentially and then emits
    jobs only for the remaining net requirement. Reading ``usable_inventory`` again
    in the objective would therefore double-count shared Final stock across products.

    For each product we reconstruct the gross Final-compound target and subtract the
    generated Final jobs. The difference is exactly the inventory quantity allocated
    to that product by the generator. It is converted back to final-equivalent units
    using the route's Final-stage coefficient.
    """
    demand = service_demand(scenario)
    production_target_raw = scenario.get("demand_by_product", {})
    production_target = (
        production_target_raw if isinstance(production_target_raw, Mapping) else {}
    )
    generated = generated_final_compound_batches_by_product(jobs_by_id)
    out: Dict[str, float] = {}

    for product, service_qty in demand.items():
        coefficient = final_stage_coefficient(product, plant)
        target_equivalent = float(
            production_target.get(product, service_qty)
        )
        gross_final = float(
            math.ceil(target_equivalent * coefficient - 1e-9)
        )
        generated_final = float(generated.get(product, 0.0))
        allocated_compound = max(0.0, gross_final - generated_final)
        out[product] = allocated_compound / coefficient
    return out


def scheduled_final_equivalents(
    schedule: Sequence[Mapping[str, Any]],
    jobs_by_id: Mapping[str, Any],
    plant: Mapping[str, Any],
) -> Dict[str, float]:
    """Return canonical scheduled Final output in final-equivalent product units."""
    totals: Dict[str, float] = {}
    seen = set()
    for row in schedule:
        job_id = str(row.get("job_id", ""))
        if not job_id or job_id in seen:
            continue
        job = jobs_by_id.get(job_id)
        if job is None or not _is_route_final(job):
            continue
        seen.add(job_id)
        product = str(getattr(job, "product", ""))
        coefficient = final_stage_coefficient(product, plant)
        totals[product] = totals.get(product, 0.0) + float(
            getattr(job, "qty", 0)
        ) / coefficient
    return totals


def final_job_equivalent_quantity(job: Any, plant: Mapping[str, Any]) -> float:
    """Return one generated route Final lot's customer-equivalent quantity."""
    product = str(getattr(job, "product", ""))
    return float(getattr(job, "qty", 0)) / final_stage_coefficient(
        product, plant
    )

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Any, Dict

from .core import is_route_final_job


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
    compounds = plant.get("compounds", {})
    if isinstance(compounds, Mapping) and final_compound in compounds:
        spec = compounds[final_compound]
        if not isinstance(spec, Mapping) or str(spec.get("type", "")).strip().lower() != "final":
            raise ValueError(
                f"route {product!r} ends with {final_compound!r}, "
                "which is not typed as Final"
            )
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


def _is_route_final(job: Any) -> bool:
    return is_route_final_job(job)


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

    This reconstructs the current generator's allocation without double-crediting
    shared Final stock. The next joint model will replace this preprocessing policy
    with endogenous allocation variables, but the accounting contract remains useful
    for v3/v4 compatibility and audit.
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
        target_equivalent = float(production_target.get(product, service_qty))
        gross_final = float(math.ceil(target_equivalent * coefficient - 1e-9))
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


def scheduled_final_equivalents_by_checkpoint(
    schedule: Sequence[Mapping[str, Any]],
    jobs_by_id: Mapping[str, Any],
    plant: Mapping[str, Any],
    checkpoint_sec: float,
) -> Dict[str, float]:
    """Return Final output actually usable by an explicit service checkpoint.

    Usability is measured at ``end + final aging``. If a schedule row already carries
    ``ready_after_age_sec`` that canonical value is used; otherwise it is reconstructed
    from the generated job. This is intentionally separate from the legacy all-horizon
    accounting so hierarchical_v3 reproducibility is unchanged.

    Duplicate schedule rows never create extra service credit. For consistency with
    the existing canonical accounting, the first valid route-Final row for a job id
    is authoritative; duplicates are ignored even when they carry conflicting times.
    """
    checkpoint = float(checkpoint_sec)
    if not math.isfinite(checkpoint) or checkpoint < 0:
        raise ValueError("checkpoint_sec must be finite and non-negative")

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
        try:
            ready = float(
                row.get(
                    "ready_after_age_sec",
                    float(row.get("end_sec", 0) or 0)
                    + float(getattr(job, "age_after_sec", 0) or 0),
                )
            )
        except (TypeError, ValueError, OverflowError):
            continue
        if not math.isfinite(ready) or ready > checkpoint + 1e-9:
            continue
        product = str(getattr(job, "product", ""))
        coefficient = final_stage_coefficient(product, plant)
        totals[product] = totals.get(product, 0.0) + float(
            getattr(job, "qty", 0)
        ) / coefficient
    return totals


def final_job_equivalent_quantity(job: Any, plant: Mapping[str, Any]) -> float:
    """Return one generated route Final lot's customer-equivalent quantity."""
    product = str(getattr(job, "product", ""))
    return float(getattr(job, "qty", 0)) / final_stage_coefficient(product, plant)

"""Endogenous allocation of usable Final inventory across product service streams.

The generated-job runtime historically allocates shared inventory in preprocessing.
Joint-Q must not copy one physical Final stock balance into multiple product service
constraints, so this block creates one physical allocation variable per product and a
single conservation equation per Final compound pool.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Dict, Mapping

from .model_vnext import RouteOperation


@dataclass(frozen=True)
class FinalInventoryMilpArtifacts:
    allocation_physical_var: Dict[str, int]
    allocation_equiv_expr_by_product: Dict[str, Dict[int, float]]
    allocation_equiv_ub_by_product: Dict[str, float]
    unallocated_physical_var: Dict[str, int]
    final_compound_by_product: Dict[str, str]


def _finite_nonnegative(value: Any, field: str) -> float:
    if isinstance(value, bool):
        raise ValueError(f"{field} must be finite and non-negative")
    try:
        parsed = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"{field} must be numeric") from exc
    if not math.isfinite(parsed) or parsed < 0:
        raise ValueError(f"{field} must be finite and non-negative")
    return parsed


def _positive(value: Any, field: str) -> float:
    parsed = _finite_nonnegative(value, field)
    if parsed <= 0:
        raise ValueError(f"{field} must be > 0")
    return parsed


def add_final_inventory_allocation_model(
    *,
    builder: Any,
    operations: Mapping[str, RouteOperation],
    products: Mapping[str, float],
    initial_inventory_by_compound: Mapping[str, float] | None,
) -> FinalInventoryMilpArtifacts:
    """Allocate each physical Final inventory pool at most once.

    For every product with positive modeled quantity, its unique Final route operation
    defines a Final compound and conversion coefficient ``gamma``.  A physical
    allocation variable ``A[p]`` is created and converted to customer-equivalent units
    as ``A[p] / gamma[p]``.

    Products sharing the same Final compound compete for one pool::

        sum_{p: final(p)=c} A[p] + UNALLOCATED[c] = initial_inventory[c]

    Allocations are integer physical batches because the repository's inventory and
    production quantities are batch-count based.  The returned equivalent expressions
    plug directly into checkpoint service and planning-surplus constraints.
    """
    if not isinstance(operations, Mapping):
        raise ValueError("operations must be a mapping")
    if not isinstance(products, Mapping):
        raise ValueError("products must be a mapping")
    inventory_raw = initial_inventory_by_compound or {}
    if not isinstance(inventory_raw, Mapping):
        raise ValueError("initial_inventory_by_compound must be a mapping")

    active_products = {
        str(product)
        for product, quantity in products.items()
        if _finite_nonnegative(quantity, f"products[{product!r}]") > 0
    }
    final_operation: Dict[str, RouteOperation] = {}
    for op_id, operation in operations.items():
        if not isinstance(operation, RouteOperation) or str(operation.id) != str(op_id):
            raise ValueError(f"operations[{op_id!r}] has invalid identity/type")
        if (
            operation.product in active_products
            and operation.stage_index == operation.stage_count - 1
        ):
            if operation.product in final_operation:
                raise ValueError(
                    f"product {operation.product!r} has multiple Final operations"
                )
            final_operation[operation.product] = operation

    missing = sorted(active_products - set(final_operation))
    if missing:
        raise ValueError(
            "modeled product has no Final route operation: " + ", ".join(missing)
        )

    pool_products: Dict[str, list[str]] = {}
    final_compound_by_product: Dict[str, str] = {}
    gamma_by_product: Dict[str, float] = {}
    for product, operation in final_operation.items():
        compound = str(operation.compound)
        gamma = _positive(
            operation.batches_per_final_equivalent,
            f"operations[{operation.id!r}].batches_per_final_equivalent",
        )
        final_compound_by_product[product] = compound
        gamma_by_product[product] = gamma
        pool_products.setdefault(compound, []).append(product)

    allocation_var: Dict[str, int] = {}
    allocation_equiv_expr: Dict[str, Dict[int, float]] = {}
    allocation_equiv_ub: Dict[str, float] = {}
    unallocated_var: Dict[str, int] = {}

    for compound, product_list in sorted(pool_products.items()):
        inventory = _finite_nonnegative(
            inventory_raw.get(compound, 0.0),
            f"initial_inventory_by_compound[{compound!r}]",
        )
        if abs(inventory - round(inventory)) > 1e-9:
            raise ValueError(
                f"usable Final inventory for {compound!r} must be integer batches"
            )
        physical_inventory = int(round(inventory))
        unallocated = builder.var(
            f"FINAL_INV_UNALLOCATED[{compound}]",
            0.0,
            float(physical_inventory),
            integer=True,
        )
        unallocated_var[compound] = unallocated
        conservation = {unallocated: 1.0}

        for product in sorted(product_list):
            allocation = builder.var(
                f"FINAL_INV_ALLOC[{product},{compound}]",
                0.0,
                float(physical_inventory),
                integer=True,
            )
            allocation_var[product] = allocation
            conservation[allocation] = 1.0
            gamma = gamma_by_product[product]
            allocation_equiv_expr[product] = {allocation: 1.0 / gamma}
            allocation_equiv_ub[product] = physical_inventory / gamma

        builder.eq(conservation, float(physical_inventory))

    return FinalInventoryMilpArtifacts(
        allocation_physical_var=allocation_var,
        allocation_equiv_expr_by_product=allocation_equiv_expr,
        allocation_equiv_ub_by_product=allocation_equiv_ub,
        unallocated_physical_var=unallocated_var,
        final_compound_by_product=final_compound_by_product,
    )

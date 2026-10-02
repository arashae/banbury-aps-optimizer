import numpy as np
import pytest
from scipy.optimize import milp

from banbury_aps.final_inventory_milp import add_final_inventory_allocation_model
from banbury_aps.joint_checkpoint_milp import add_joint_checkpoint_service_model
from banbury_aps.joint_quantity_milp import add_joint_quantity_model
from banbury_aps.milp_v4 import Builder
from banbury_aps.model_vnext import RouteOperation


def _solve(builder, objective=None):
    _, integrality, bounds, constraints = builder.build()
    c = np.zeros(len(builder.names), dtype=float)
    if objective:
        for variable, coefficient in objective.items():
            c[variable] = coefficient
    return milp(
        c=c,
        integrality=integrality,
        bounds=bounds,
        constraints=constraints,
        options={"mip_rel_gap": 0.0, "presolve": True},
    )


def test_one_shared_final_inventory_batch_cannot_serve_two_products_twice():
    p1 = RouteOperation("P1::F", "P1", 0, 1, "Final", "F", 1.0)
    p2 = RouteOperation("P2::F", "P2", 0, 1, "Final", "F", 1.0)
    operations = {p1.id: p1, p2.id: p2}
    builder = Builder()
    joint = add_joint_quantity_model(
        builder=builder,
        operations=operations,
        machines=["A"],
        slots_by_operation={p1.id: 1, p2.id: 1},
        eligible_machines_by_operation={p1.id: ["A"], p2.id: ["A"]},
        lot_bounds={(p1.id, "A"): (1, 1), (p2.id, "A"): (1, 1)},
        processing_sec_per_batch={(p1.id, "A"): 10, (p2.id, "A"): 10},
        inter_batch_gap_sec={},
        fixed_inside_priority_sec={},
        availability_windows_by_machine={"A": [{"start_sec": 0, "end_sec": 100}]},
        release_sec_by_operation={},
        horizon_sec=100,
    )
    # No production: service can only come from the shared initial Final stock.
    builder.eq({joint.y_var[p1.id, 0]: 1.0}, 0.0)
    builder.eq({joint.y_var[p2.id, 0]: 1.0}, 0.0)

    inventory = add_final_inventory_allocation_model(
        builder=builder,
        operations=operations,
        products={"P1": 1, "P2": 1},
        initial_inventory_by_compound={"F": 1},
    )
    checkpoint = add_joint_checkpoint_service_model(
        builder=builder,
        joint=joint,
        operations=operations,
        demand_by_product={"P1": 1, "P2": 1},
        initial_final_inventory_equiv_by_product={},
        initial_final_inventory_equiv_expr_by_product=(
            inventory.allocation_equiv_expr_by_product
        ),
        quantity_ub_by_slot={(p1.id, 0): 1, (p2.id, 0): 1},
        age_after_sec_by_operation={},
        service_horizon_sec=50,
        planning_horizon_sec=100,
        recovery_checkpoints_sec=[100],
    )

    result = _solve(builder, checkpoint.eod_shortage_expr)
    assert result.x is not None
    total_shortage = sum(
        coefficient * result.x[variable]
        for variable, coefficient in checkpoint.eod_shortage_expr.items()
    )
    assert total_shortage == pytest.approx(1.0)
    allocated = sum(
        result.x[variable]
        for variable in inventory.allocation_physical_var.values()
    )
    assert allocated == pytest.approx(1.0)
    assert result.x[inventory.unallocated_physical_var["F"]] == pytest.approx(0.0)


def test_final_inventory_allocation_respects_nonunit_final_coefficient():
    operation = RouteOperation("P::F", "P", 0, 1, "Final", "F", 2.0)
    builder = Builder()
    inventory = add_final_inventory_allocation_model(
        builder=builder,
        operations={operation.id: operation},
        products={"P": 1},
        initial_inventory_by_compound={"F": 1},
    )
    expression = inventory.allocation_equiv_expr_by_product["P"]
    variable, coefficient = next(iter(expression.items()))
    assert coefficient == pytest.approx(0.5)
    assert inventory.allocation_equiv_ub_by_product["P"] == pytest.approx(0.5)
    assert variable == inventory.allocation_physical_var["P"]

import numpy as np
import pytest
from scipy.optimize import milp

from banbury_aps.material_flow_milp import add_material_flow_model
from banbury_aps.milp_v4 import Builder
from banbury_aps.model_vnext import RouteArc, RouteOperation


def _solve(builder):
    _, integrality, bounds, constraints = builder.build()
    return milp(
        c=np.zeros(len(builder.names), dtype=float),
        integrality=integrality,
        bounds=bounds,
        constraints=constraints,
        options={"mip_rel_gap": 0.0, "presolve": True},
    )


def _build(opening_value):
    upstream = RouteOperation("P::S1::C", "P", 0, 2, "Master 1", "C", 1.0)
    downstream = RouteOperation("P::S2::D", "P", 1, 2, "Final", "D", 1.0)
    operations = {upstream.id: upstream, downstream.id: downstream}

    builder = Builder()
    q_upstream = builder.var("Q_UPSTREAM", 0, 1, integer=True)
    q_downstream = builder.var("Q_DOWNSTREAM", 0, 1, integer=True)
    opening = builder.var("OPENING_C", 0, 1, integer=True)

    builder.eq({q_upstream: 1.0}, 0.0)
    builder.eq({q_downstream: 1.0}, 1.0)
    builder.eq({opening: 1.0}, float(opening_value))

    artifacts = add_material_flow_model(
        builder=builder,
        operations=operations,
        arcs=[RouteArc(upstream.id, downstream.id, 1.0)],
        production_var={upstream.id: q_upstream, downstream.id: q_downstream},
        production_ub={upstream.id: 1.0, downstream.id: 1.0},
        initial_inventory_var_by_compound={"C": opening},
        initial_inventory_ub_by_compound={"C": 1.0},
    )
    return builder, artifacts


def test_variable_opening_inventory_can_feed_downstream_requirement():
    builder, artifacts = _build(opening_value=1)
    result = _solve(builder)

    assert result.x is not None
    flow = artifacts.flow_var[("P::S1::C", "P::S2::D")]
    assert result.x[flow] == pytest.approx(1.0)
    assert result.x[artifacts.ending_inventory_var["C"]] == pytest.approx(0.0)
    assert artifacts.pool_initial_inventory_var["C"] >= 0
    assert artifacts.pool_initial_inventory_ub["C"] == pytest.approx(1.0)


def test_downstream_is_infeasible_when_residual_opening_inventory_is_zero():
    builder, _ = _build(opening_value=0)
    result = _solve(builder)
    assert result.x is None


def test_constant_and_variable_opening_inventory_cannot_double_credit_same_pool():
    operation = RouteOperation("P::S1::C", "P", 0, 1, "Final", "C", 1.0)
    builder = Builder()
    production = builder.var("Q", 0, 1, integer=True)
    opening = builder.var("OPENING", 0, 1, integer=True)

    with pytest.raises(ValueError, match="both constant and variable"):
        add_material_flow_model(
            builder=builder,
            operations={operation.id: operation},
            arcs=[],
            production_var={operation.id: production},
            production_ub={operation.id: 1.0},
            initial_inventory_by_compound={"C": 1.0},
            initial_inventory_var_by_compound={"C": opening},
            initial_inventory_ub_by_compound={"C": 1.0},
        )

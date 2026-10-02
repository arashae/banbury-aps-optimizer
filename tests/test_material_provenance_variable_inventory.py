import numpy as np
import pytest
from scipy.optimize import milp

from banbury_aps.material_provenance_milp import (
    DownstreamMaterialLot,
    InventoryMaterialLot,
    MaterialRequirement,
    add_material_provenance_model,
)
from banbury_aps.milp_v4 import Builder


def _solve(builder):
    _, integrality, bounds, constraints = builder.build()
    return milp(
        c=np.zeros(len(builder.names), dtype=float),
        integrality=integrality,
        bounds=bounds,
        constraints=constraints,
        options={"mip_rel_gap": 0.0, "presolve": True},
    )


def _build(residual_value):
    builder = Builder()
    residual = builder.var("RESIDUAL_C", 0, 2, integer=True)
    sink_qty = builder.var("SINK_Q", 0, 2, integer=True)
    sink_start = builder.var("SINK_START", 0, 20)
    builder.eq({residual: 1.0}, float(residual_value))
    builder.eq({sink_qty: 1.0}, 2.0)

    artifacts = add_material_provenance_model(
        builder=builder,
        produced_lots={},
        inventory_lots={
            "INV::C": InventoryMaterialLot(
                id="INV::C",
                compound="C",
                quantity_var=residual,
                quantity_ub=2.0,
                ready_sec=5.0,
            )
        },
        downstream_lots={
            "SINK": DownstreamMaterialLot(
                id="SINK",
                quantity_var=sink_qty,
                quantity_ub=2.0,
                start_var=sink_start,
                earliest_start_sec=0.0,
            )
        },
        requirements=[
            MaterialRequirement(
                sink_lot_id="SINK",
                upstream_compound="C",
                upstream_batches_per_downstream_batch=1.0,
            )
        ],
    )
    return builder, residual, sink_start, artifacts


def test_variable_inventory_capacity_limits_total_provenance_flow():
    builder, residual, sink_start, artifacts = _build(residual_value=2)
    result = _solve(builder)

    assert result.x is not None
    flow = artifacts.inventory_flow_var[("INV::C", "SINK", "C")]
    assert result.x[flow] == pytest.approx(2.0)
    assert result.x[residual] == pytest.approx(2.0)
    assert result.x[sink_start] >= 5.0 - 1e-7


def test_sink_is_infeasible_when_endogenous_residual_inventory_is_too_small():
    builder, _, _, _ = _build(residual_value=1)
    result = _solve(builder)
    assert result.x is None


def test_positive_constant_and_variable_inventory_capacity_are_rejected_together():
    builder = Builder()
    residual = builder.var("RESIDUAL", 0, 2, integer=True)
    sink_qty = builder.var("SINK_Q", 0, 1, integer=True)
    sink_start = builder.var("SINK_START", 0, 10)

    with pytest.raises(ValueError, match="constant quantity together with quantity_var"):
        add_material_provenance_model(
            builder=builder,
            produced_lots={},
            inventory_lots={
                "INV::C": InventoryMaterialLot(
                    id="INV::C",
                    compound="C",
                    quantity=1.0,
                    quantity_var=residual,
                    quantity_ub=2.0,
                )
            },
            downstream_lots={
                "SINK": DownstreamMaterialLot(
                    id="SINK",
                    quantity_var=sink_qty,
                    quantity_ub=1.0,
                    start_var=sink_start,
                    earliest_start_sec=0.0,
                )
            },
            requirements=[
                MaterialRequirement("SINK", "C", 1.0)
            ],
        )

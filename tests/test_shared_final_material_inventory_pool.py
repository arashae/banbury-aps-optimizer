import numpy as np
import pytest
from scipy.optimize import milp

from banbury_aps.final_inventory_milp import add_final_inventory_allocation_model
from banbury_aps.material_flow_milp import add_material_flow_model
from banbury_aps.material_provenance_milp import (
    DownstreamMaterialLot,
    InventoryMaterialLot,
    MaterialRequirement,
    add_material_provenance_model,
)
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


def _build(*, service_allocation, downstream_quantity):
    # P1 sells C directly as its Final. P2 consumes the same physical C as upstream
    # material before producing D. There is exactly one opening batch of C.
    p1_final = RouteOperation("P1::S1::C", "P1", 0, 1, "Final", "C", 1.0)
    p2_upstream = RouteOperation("P2::S1::C", "P2", 0, 2, "Master 1", "C", 1.0)
    p2_final = RouteOperation("P2::S2::D", "P2", 1, 2, "Final", "D", 1.0)
    operations = {
        p1_final.id: p1_final,
        p2_upstream.id: p2_upstream,
        p2_final.id: p2_final,
    }

    builder = Builder()
    final_inventory = add_final_inventory_allocation_model(
        builder=builder,
        operations=operations,
        products={"P1": 1, "P2": 1},
        initial_inventory_by_compound={"C": 1, "D": 0},
    )
    builder.eq(
        {final_inventory.allocation_physical_var["P1"]: 1.0},
        float(service_allocation),
    )

    q_p1 = builder.var("Q_P1_FINAL", 0, 0, integer=True)
    q_p2_upstream = builder.var("Q_P2_UPSTREAM", 0, 0, integer=True)
    q_p2_final = builder.var("Q_P2_FINAL", 0, 1, integer=True)
    builder.eq({q_p2_final: 1.0}, float(downstream_quantity))

    material = add_material_flow_model(
        builder=builder,
        operations=operations,
        arcs=[RouteArc(p2_upstream.id, p2_final.id, 1.0)],
        production_var={
            p1_final.id: q_p1,
            p2_upstream.id: q_p2_upstream,
            p2_final.id: q_p2_final,
        },
        production_ub={p1_final.id: 0, p2_upstream.id: 0, p2_final.id: 1},
        initial_inventory_var_by_compound={
            "C": final_inventory.unallocated_physical_var["C"]
        },
        initial_inventory_ub_by_compound={"C": 1},
    )

    sink_start = builder.var("P2_FINAL_START", 0, 10)
    provenance = add_material_provenance_model(
        builder=builder,
        produced_lots={},
        inventory_lots={
            "INV::C": InventoryMaterialLot(
                id="INV::C",
                compound="C",
                quantity_var=final_inventory.unallocated_physical_var["C"],
                quantity_ub=1,
                ready_sec=0,
            )
        },
        downstream_lots={
            "P2_FINAL": DownstreamMaterialLot(
                id="P2_FINAL",
                quantity_var=q_p2_final,
                quantity_ub=1,
                start_var=sink_start,
                earliest_start_sec=0,
            )
        },
        requirements=[MaterialRequirement("P2_FINAL", "C", 1.0)],
    )
    return builder, final_inventory, material, provenance


def test_one_batch_cannot_be_used_for_service_and_material_at_the_same_time():
    builder, _, _, _ = _build(service_allocation=1, downstream_quantity=1)
    result = _solve(builder)
    assert result.x is None


def test_unallocated_final_stock_can_feed_the_other_route_as_material():
    builder, final_inventory, material, provenance = _build(
        service_allocation=0,
        downstream_quantity=1,
    )
    result = _solve(builder)

    assert result.x is not None
    residual = final_inventory.unallocated_physical_var["C"]
    assert result.x[residual] == pytest.approx(1.0)
    aggregate_flow = material.flow_var[("P2::S1::C", "P2::S2::D")]
    lot_flow = provenance.inventory_flow_var[("INV::C", "P2_FINAL", "C")]
    assert result.x[aggregate_flow] == pytest.approx(1.0)
    assert result.x[lot_flow] == pytest.approx(1.0)

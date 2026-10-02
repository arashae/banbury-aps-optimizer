import numpy as np
import pytest
from scipy.optimize import milp

from banbury_aps.material_flow_milp import add_material_flow_model
from banbury_aps.milp_v4 import Builder
from banbury_aps.model_vnext import RouteArc, build_route_graph


def _shared_master_graph():
    plant = {
        "compounds": {
            "M": {"type": "Master 1"},
            "F1": {"type": "Final"},
            "F2": {"type": "Final"},
        },
        "routes": {
            "P1": ["M", "F1"],
            "P2": ["M", "F2"],
        },
        "route_stage_coefficients": {
            "P1": {"M": 1.0, "F1": 1.0},
            "P2": {"M": 1.0, "F2": 1.0},
        },
    }
    return build_route_graph(plant)


def _solve_pool(*, initial_m: float, external_m: float = 0.0, ending_floor_m: float = 0.0):
    operations, arcs = _shared_master_graph()
    builder = Builder()

    fixed_quantity = {
        "P1::S1::M": 2.0,
        "P1::S2::F1": 4.0,
        "P2::S1::M": 5.0,
        "P2::S2::F2": 6.0,
    }
    production_var = {
        op_id: builder.var(f"Q[{op_id}]", quantity, quantity)
        for op_id, quantity in fixed_quantity.items()
    }
    artifacts = add_material_flow_model(
        builder=builder,
        operations=operations,
        arcs=arcs,
        production_var=production_var,
        production_ub=fixed_quantity,
        initial_inventory_by_compound={"M": initial_m},
        external_supply_by_compound={"M": external_m},
        minimum_ending_inventory_by_compound={"M": ending_floor_m},
    )
    _, integrality, bounds, constraints = builder.build()
    result = milp(
        c=np.zeros(len(builder.names), dtype=float),
        integrality=integrality,
        bounds=bounds,
        constraints=constraints,
        options={"mip_rel_gap": 0.0, "presolve": True},
    )
    return result, artifacts


def test_two_products_share_one_master_pool_without_double_counting_inventory():
    # P1 Final consumes 4 M, P2 Final consumes 6 M => total M consumption 10.
    # The two route-specific M operations jointly produce 2+5=7. One shared stock
    # of 3 closes the pool exactly; the same 3 batches are not copied into each route.
    result, artifacts = _solve_pool(initial_m=3.0)
    assert result.x is not None

    p1_arc = ("P1::S1::M", "P1::S2::F1")
    p2_arc = ("P2::S1::M", "P2::S2::F2")
    assert result.x[artifacts.flow_var[p1_arc]] == pytest.approx(4.0)
    assert result.x[artifacts.flow_var[p2_arc]] == pytest.approx(6.0)
    assert result.x[artifacts.ending_inventory_var["M"]] == pytest.approx(0.0)


def test_shared_pool_becomes_infeasible_when_total_supply_is_one_batch_short():
    # Aggregate M supply is 7 production + 2 initial = 9 < 10 required.
    result, _ = _solve_pool(initial_m=2.0)
    assert result.x is None
    assert int(result.status) == 2


def test_external_supply_enters_same_pool_once_and_restores_feasibility():
    result, artifacts = _solve_pool(initial_m=2.0, external_m=1.0)
    assert result.x is not None
    assert result.x[artifacts.ending_inventory_var["M"]] == pytest.approx(0.0)
    assert artifacts.pool_external_supply["M"] == pytest.approx(1.0)


def test_minimum_ending_inventory_is_true_conservation_not_a_soft_accounting_hint():
    # With initial=3 the physical ending M is exactly zero. Requiring one batch to
    # remain must make this fixed-production/fixed-demand case infeasible.
    result, _ = _solve_pool(initial_m=3.0, ending_floor_m=1.0)
    assert result.x is None
    assert int(result.status) == 2


def test_pool_balance_tracks_unused_final_output_as_ending_inventory():
    result, artifacts = _solve_pool(initial_m=3.0)
    assert result.x is not None
    assert result.x[artifacts.ending_inventory_var["F1"]] == pytest.approx(4.0)
    assert result.x[artifacts.ending_inventory_var["F2"]] == pytest.approx(6.0)


def test_material_flow_rejects_pool_data_for_unknown_compound():
    operations, arcs = _shared_master_graph()
    builder = Builder()
    production_var = {
        op_id: builder.var(f"Q[{op_id}]", 0.0, 10.0)
        for op_id in operations
    }
    production_ub = {op_id: 10.0 for op_id in operations}

    with pytest.raises(ValueError, match="absent from operations"):
        add_material_flow_model(
            builder=builder,
            operations=operations,
            arcs=arcs,
            production_var=production_var,
            production_ub=production_ub,
            initial_inventory_by_compound={"UNKNOWN": 1.0},
        )


def test_material_flow_rejects_duplicate_route_arc():
    operations, arcs = _shared_master_graph()
    builder = Builder()
    production_var = {
        op_id: builder.var(f"Q[{op_id}]", 0.0, 10.0)
        for op_id in operations
    }
    production_ub = {op_id: 10.0 for op_id in operations}
    duplicate = RouteArc(
        upstream=arcs[0].upstream,
        downstream=arcs[0].downstream,
        upstream_batches_per_downstream_batch=arcs[0].upstream_batches_per_downstream_batch,
    )

    with pytest.raises(ValueError, match="duplicate route arc"):
        add_material_flow_model(
            builder=builder,
            operations=operations,
            arcs=[*arcs, duplicate],
            production_var=production_var,
            production_ub=production_ub,
        )

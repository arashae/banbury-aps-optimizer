import numpy as np
import pytest
from scipy.optimize import milp

from banbury_aps.material_provenance_milp import (
    DownstreamMaterialLot,
    InventoryMaterialLot,
    MaterialRequirement,
    ProducedMaterialLot,
    add_material_provenance_model,
)
from banbury_aps.milp_v4 import Builder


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


def test_positive_produced_flow_activates_aging_precedence():
    builder = Builder()
    q_source = builder.var("Q_source", 1.0, 1.0)
    end_source = builder.var("E_source", 100.0, 100.0)
    q_sink = builder.var("Q_sink", 1.0, 1.0)
    start_sink = builder.var("S_sink", 0.0, 500.0)

    artifacts = add_material_provenance_model(
        builder=builder,
        produced_lots={
            "U1": ProducedMaterialLot(
                id="U1",
                compound="M",
                quantity_var=q_source,
                quantity_ub=1.0,
                end_var=end_source,
                latest_end_sec=100.0,
                age_after_sec=20.0,
            )
        },
        inventory_lots={},
        downstream_lots={
            "D1": DownstreamMaterialLot(
                id="D1",
                quantity_var=q_sink,
                quantity_ub=1.0,
                start_var=start_sink,
                earliest_start_sec=0.0,
            )
        },
        requirements=[MaterialRequirement("D1", "M", 1.0)],
    )
    result = _solve(builder, {start_sink: 1.0})
    assert result.x is not None
    key = ("U1", "D1", "M")
    assert result.x[artifacts.produced_flow_var[key]] == pytest.approx(1.0)
    assert result.x[artifacts.produced_link_var[key]] > 0.5
    assert result.x[start_sink] == pytest.approx(120.0)


def test_ready_inventory_can_feed_sink_without_waiting_for_late_production():
    builder = Builder()
    q_source = builder.var("Q_source", 1.0, 1.0)
    end_source = builder.var("E_source", 200.0, 200.0)
    q_sink = builder.var("Q_sink", 1.0, 1.0)
    start_sink = builder.var("S_sink", 0.0, 500.0)

    artifacts = add_material_provenance_model(
        builder=builder,
        produced_lots={
            "U1": ProducedMaterialLot(
                id="U1",
                compound="M",
                quantity_var=q_source,
                quantity_ub=1.0,
                end_var=end_source,
                latest_end_sec=200.0,
                age_after_sec=20.0,
            )
        },
        inventory_lots={
            "I1": InventoryMaterialLot("I1", "M", 1.0, ready_sec=50.0)
        },
        downstream_lots={
            "D1": DownstreamMaterialLot("D1", q_sink, 1.0, start_sink, 0.0)
        },
        requirements=[MaterialRequirement("D1", "M", 1.0)],
    )
    result = _solve(builder, {start_sink: 1.0})
    assert result.x is not None
    inv_key = ("I1", "D1", "M")
    prod_key = ("U1", "D1", "M")
    assert result.x[start_sink] == pytest.approx(50.0)
    assert result.x[artifacts.inventory_flow_var[inv_key]] == pytest.approx(1.0)
    assert result.x[artifacts.produced_flow_var[prod_key]] == pytest.approx(0.0)


def test_one_inventory_lot_cannot_be_double_consumed_by_two_downstream_lots():
    builder = Builder()
    q_d1 = builder.var("Q_D1", 1.0, 1.0)
    q_d2 = builder.var("Q_D2", 1.0, 1.0)
    s_d1 = builder.var("S_D1", 0.0, 100.0)
    s_d2 = builder.var("S_D2", 0.0, 100.0)

    add_material_provenance_model(
        builder=builder,
        produced_lots={},
        inventory_lots={"I1": InventoryMaterialLot("I1", "M", 1.0, 0.0)},
        downstream_lots={
            "D1": DownstreamMaterialLot("D1", q_d1, 1.0, s_d1, 0.0),
            "D2": DownstreamMaterialLot("D2", q_d2, 1.0, s_d2, 0.0),
        },
        requirements=[
            MaterialRequirement("D1", "M", 1.0),
            MaterialRequirement("D2", "M", 1.0),
        ],
    )
    result = _solve(builder)
    assert result.x is None
    assert int(result.status) == 2


def test_produced_source_capacity_is_shared_across_multiple_sinks():
    builder = Builder()
    q_source = builder.var("Q_source", 1.5, 1.5)
    e_source = builder.var("E_source", 0.0, 0.0)
    q_d1 = builder.var("Q_D1", 1.0, 1.0)
    q_d2 = builder.var("Q_D2", 1.0, 1.0)
    s_d1 = builder.var("S_D1", 0.0, 100.0)
    s_d2 = builder.var("S_D2", 0.0, 100.0)

    add_material_provenance_model(
        builder=builder,
        produced_lots={
            "U": ProducedMaterialLot("U", "M", q_source, 1.5, e_source, 0.0)
        },
        inventory_lots={},
        downstream_lots={
            "D1": DownstreamMaterialLot("D1", q_d1, 1.0, s_d1, 0.0),
            "D2": DownstreamMaterialLot("D2", q_d2, 1.0, s_d2, 0.0),
        },
        requirements=[
            MaterialRequirement("D1", "M", 1.0),
            MaterialRequirement("D2", "M", 1.0),
        ],
    )
    result = _solve(builder)
    assert result.x is None
    assert int(result.status) == 2


def test_pool_key_can_prevent_cross_route_fungibility():
    builder = Builder()
    q_source = builder.var("Q_source", 1.0, 1.0)
    e_source = builder.var("E_source", 0.0, 0.0)
    q_sink = builder.var("Q_sink", 1.0, 1.0)
    s_sink = builder.var("S_sink", 0.0, 100.0)

    with pytest.raises(ValueError, match="no positive-capacity material source"):
        add_material_provenance_model(
            builder=builder,
            produced_lots={
                "U": ProducedMaterialLot(
                    "U", "M", q_source, 1.0, e_source, 0.0, pool_key="P1"
                )
            },
            inventory_lots={},
            downstream_lots={
                "D": DownstreamMaterialLot("D", q_sink, 1.0, s_sink, 0.0)
            },
            requirements=[MaterialRequirement("D", "M", 1.0, pool_key="P2")],
        )


def test_zero_capacity_source_is_pruned_and_not_counted_as_material_supply():
    builder = Builder()
    q_source = builder.var("Q_source", 0.0, 0.0)
    e_source = builder.var("E_source", 0.0, 0.0)
    q_sink = builder.var("Q_sink", 1.0, 1.0)
    s_sink = builder.var("S_sink", 0.0, 100.0)

    with pytest.raises(ValueError, match="no positive-capacity material source"):
        add_material_provenance_model(
            builder=builder,
            produced_lots={
                "U": ProducedMaterialLot("U", "M", q_source, 0.0, e_source, 0.0)
            },
            inventory_lots={
                "I0": InventoryMaterialLot("I0", "M", 0.0, ready_sec=0.0)
            },
            downstream_lots={
                "D": DownstreamMaterialLot("D", q_sink, 1.0, s_sink, 0.0)
            },
            requirements=[MaterialRequirement("D", "M", 1.0)],
        )


def test_inventory_ready_time_is_conditional_on_actual_material_link():
    builder = Builder()
    q_sink = builder.var("Q_sink", 1.0, 1.0)
    start_sink = builder.var("S_sink", 0.0, 500.0)

    artifacts = add_material_provenance_model(
        builder=builder,
        produced_lots={},
        inventory_lots={
            "early": InventoryMaterialLot("early", "M", 1.0, ready_sec=10.0),
            "late": InventoryMaterialLot("late", "M", 1.0, ready_sec=300.0),
        },
        downstream_lots={
            "D": DownstreamMaterialLot("D", q_sink, 1.0, start_sink, 0.0)
        },
        requirements=[MaterialRequirement("D", "M", 1.0)],
    )
    result = _solve(builder, {start_sink: 1.0})
    assert result.x is not None
    assert result.x[start_sink] == pytest.approx(10.0)
    assert result.x[artifacts.inventory_flow_var[("early", "D", "M")]] == pytest.approx(1.0)
    assert result.x[artifacts.inventory_flow_var[("late", "D", "M")]] == pytest.approx(0.0)

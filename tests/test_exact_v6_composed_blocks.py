import numpy as np
import pytest
from scipy.optimize import milp

from banbury_aps.joint_checkpoint_milp import add_joint_checkpoint_service_model
from banbury_aps.joint_quantity_milp import add_joint_quantity_model
from banbury_aps.machine_sequence_milp import add_machine_sequence_model
from banbury_aps.material_flow_milp import add_material_flow_model
from banbury_aps.material_provenance_milp import (
    DownstreamMaterialLot,
    MaterialRequirement,
    ProducedMaterialLot,
    add_material_provenance_model,
)
from banbury_aps.milp_v4 import Builder
from banbury_aps.model_vnext import RouteArc, RouteOperation


def _solve(builder, objective):
    _, integrality, bounds, constraints = builder.build()
    c = np.zeros(len(builder.names), dtype=float)
    for variable, coefficient in objective.items():
        c[variable] = coefficient
    return milp(
        c=c,
        integrality=integrality,
        bounds=bounds,
        constraints=constraints,
        options={"mip_rel_gap": 0.0, "presolve": True},
    )


def test_joint_q_sequence_material_and_checkpoint_service_solve_together():
    master = RouteOperation(
        id="P::S1::M1",
        product="P",
        stage_index=0,
        stage_count=2,
        stage_name="Master1",
        compound="M1",
        batches_per_final_equivalent=1.0,
    )
    final = RouteOperation(
        id="P::S2::F",
        product="P",
        stage_index=1,
        stage_count=2,
        stage_name="Final",
        compound="F",
        batches_per_final_equivalent=1.0,
    )
    operations = {master.id: master, final.id: final}
    route_arc = RouteArc(master.id, final.id, 1.0)
    plant = {
        "compounds": {
            "M1": {"type": "Master1"},
            "F": {"type": "Final"},
        },
        "rules": {
            "between_priority_sec": {"A": 0, "B": 0},
            "weighing_heavy_masters": [],
        },
    }

    builder = Builder()
    joint = add_joint_quantity_model(
        builder=builder,
        operations=operations,
        machines=["A", "B"],
        slots_by_operation={master.id: 1, final.id: 1},
        eligible_machines_by_operation={master.id: ["A"], final.id: ["B"]},
        lot_bounds={(master.id, "A"): (1, 3), (final.id, "B"): (1, 3)},
        processing_sec_per_batch={(master.id, "A"): 10, (final.id, "B"): 10},
        inter_batch_gap_sec={},
        fixed_inside_priority_sec={},
        availability_windows_by_machine={
            "A": [{"start_sec": 0, "end_sec": 180}],
            "B": [{"start_sec": 0, "end_sec": 180}],
        },
        release_sec_by_operation={},
        horizon_sec=180,
    )

    add_machine_sequence_model(
        builder=builder,
        joint=joint,
        operations=operations,
        machines=["A", "B"],
        plant=plant,
        horizon_sec=180,
    )

    # Aggregate material conservation uses the slot quantity directly because each
    # operation has one candidate priority in this integration fixture.
    flow = add_material_flow_model(
        builder=builder,
        operations=operations,
        arcs=[route_arc],
        production_var={
            master.id: joint.q_total_var[master.id, 0],
            final.id: joint.q_total_var[final.id, 0],
        },
        production_ub={master.id: 3, final.id: 3},
        initial_inventory_by_compound={},
        minimum_ending_inventory_by_compound={},
        external_supply_by_compound={},
    )

    provenance = add_material_provenance_model(
        builder=builder,
        produced_lots={
            "M1-slot-0": ProducedMaterialLot(
                id="M1-slot-0",
                compound="M1",
                quantity_var=joint.q_total_var[master.id, 0],
                quantity_ub=3.0,
                end_var=joint.end_var[master.id, 0],
                latest_end_sec=180.0,
                age_after_sec=60.0,
            )
        },
        inventory_lots={},
        downstream_lots={
            "F-slot-0": DownstreamMaterialLot(
                id="F-slot-0",
                quantity_var=joint.q_total_var[final.id, 0],
                quantity_ub=3.0,
                start_var=joint.start_var[final.id, 0],
                earliest_start_sec=0.0,
            )
        },
        requirements=[
            MaterialRequirement(
                sink_lot_id="F-slot-0",
                upstream_compound="M1",
                upstream_batches_per_downstream_batch=1.0,
            )
        ],
    )

    service = add_joint_checkpoint_service_model(
        builder=builder,
        joint=joint,
        operations=operations,
        demand_by_product={"P": 2},
        initial_final_inventory_equiv_by_product={},
        quantity_ub_by_slot={(master.id, 0): 3, (final.id, 0): 3},
        age_after_sec_by_operation={final.id: 0.0},
        service_horizon_sec=70,
        planning_horizon_sec=180,
        recovery_checkpoints_sec=[120],
    )

    makespan = builder.var("V6_CMAX", 0.0, 180.0)
    builder.ge({makespan: 1.0, joint.end_var[master.id, 0]: -1.0}, 0.0)
    builder.ge({makespan: 1.0, joint.end_var[final.id, 0]: -1.0}, 0.0)

    objective = {}
    for variable, coefficient in service.eod_shortage_expr.items():
        objective[variable] = objective.get(variable, 0.0) + 1000.0 * coefficient
    for variable, coefficient in service.recovery_right_expr.items():
        objective[variable] = objective.get(variable, 0.0) + coefficient
    objective[makespan] = 1e-3
    objective[joint.q_total_var[master.id, 0]] = 1e-6
    objective[joint.q_total_var[final.id, 0]] = 1e-6

    result = _solve(builder, objective)

    assert result.x is not None
    assert result.x[joint.q_total_var[master.id, 0]] == pytest.approx(2.0)
    assert result.x[joint.q_total_var[final.id, 0]] == pytest.approx(2.0)
    assert result.x[joint.end_var[master.id, 0]] == pytest.approx(20.0)
    # Master1 aging is material availability: Final cannot start before 20+60.
    assert result.x[joint.start_var[final.id, 0]] == pytest.approx(80.0)
    assert result.x[joint.end_var[final.id, 0]] == pytest.approx(100.0)

    # Both feasible lot sizes miss H_service=70; recovery by 120 rewards two.
    assert result.x[service.shortage["P", 0]] == pytest.approx(2.0)
    assert result.x[service.shortage["P", 1]] == pytest.approx(0.0)

    # Both aggregate conservation and lot provenance see the same physical quantity.
    assert result.x[flow.flow_var[(master.id, final.id)]] == pytest.approx(2.0)
    assert result.x[
        provenance.produced_flow_var[("M1-slot-0", "F-slot-0", "M1")]
    ] == pytest.approx(2.0)

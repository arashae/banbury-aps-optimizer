from banbury_aps.joint_checkpoint_milp import JointCheckpointMilpArtifacts
from banbury_aps.joint_policy_milp import JointPolicyMilpArtifacts
from banbury_aps.machine_sequence_milp import MachineSequenceArtifacts
from banbury_aps.v6_stage_policy import exact_v6_stages


def test_exact_v6_stage_order_matches_reviewed_policy_contract():
    checkpoint = JointCheckpointMilpArtifacts(
        checkpoints_sec=(100, 200),
        completion_by={},
        usable_quantity_by={},
        shortage={},
        fairness_var=2,
        eod_shortage_expr={1: 1.0},
        recovery_right_expr={3: 100.0},
        recovery_left_expr={4: 100.0},
    )
    policy = JointPolicyMilpArtifacts(
        tardiness_var={},
        tardiness_expr={5: 1.0},
        emergency_expr={6: 1.0},
        contamination_expr={7: 1.0},
    )
    sequence = MachineSequenceArtifacts(
        arc_var={},
        source_var={},
        sink_var={},
        use_machine_var={},
        setup_expr={10: 5.0},
        weighing_relief_expr={8: 1.0},
        heavy_adjacency_expr={9: 1.0},
    )

    stages = exact_v6_stages(
        checkpoint=checkpoint,
        policy=policy,
        sequence=sequence,
        makespan_var=11,
        negative_production_utility_expr={12: -0.25},
        extension_cost_expr={13: 1.0},
        machine_change_expr={14: 1.0},
        start_deviation_expr={15: 1.0},
    )

    assert [name for name, _ in stages] == [
        "total_service_shortage_batches",
        "max_shortage_ratio",
        "checkpoint_recovery_right_endpoint_batch_seconds",
        "negative_production_utility",
        "total_tardiness_sec",
        "extension_cost",
        "emergency_batches",
        "c_contamination_batches",
        "weighing_relief_violations",
        "heavy_adjacencies",
        "baseline_machine_changes",
        "baseline_start_deviation_sec",
        "sequence_setup_sec",
        "makespan_sec",
    ]
    assert stages[0][1] == {1: 1.0}
    assert stages[1][1] == {2: 1.0}
    assert stages[2][1] == {3: 100.0}
    assert stages[4][1] == {5: 1.0}
    assert stages[8][1] == {8: 1.0}
    assert stages[-1][1] == {11: 1.0}


def test_unimplemented_hooks_stay_in_order_as_trivial_zero_stages():
    checkpoint = JointCheckpointMilpArtifacts(
        checkpoints_sec=(100,),
        completion_by={},
        usable_quantity_by={},
        shortage={},
        fairness_var=2,
        eod_shortage_expr={1: 1.0},
        recovery_right_expr={},
        recovery_left_expr={},
    )
    policy = JointPolicyMilpArtifacts({}, {}, {}, {})
    sequence = MachineSequenceArtifacts({}, {}, {}, {}, {}, {}, {})

    stages = exact_v6_stages(
        checkpoint=checkpoint,
        policy=policy,
        sequence=sequence,
        makespan_var=3,
    )

    by_name = dict(stages)
    assert by_name["negative_production_utility"] == {}
    assert by_name["extension_cost"] == {}
    assert by_name["baseline_machine_changes"] == {}
    assert by_name["baseline_start_deviation_sec"] == {}

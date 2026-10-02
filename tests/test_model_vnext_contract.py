import pytest

from banbury_aps.model_vnext import (
    RouteArc,
    build_route_graph,
    is_final_operation,
    cumulative_shortage_by_checkpoint,
    recovery_area,
    required_upstream_batches,
    resolve_horizon_policy,
    setup_seconds,
    shift_overlap_seconds,
    stage_specific_release_sec,
    tight_sequence_big_m,
)


def _plant():
    return {
        "rules": {
            "between_priority_sec": {"A": 120, "B": 120},
            "setup_sec_by_transition": {"A": {"C1": {"C2": 450}}},
            "weighing_heavy_masters": ["C1"],
        },
        "compounds": {
            "C1": {"type": "Master 1"},
            "C2": {"type": "Master 2"},
            "F": {"type": "Final"},
            "ZFLAP": {"type": "Cleaning", "mix_sec": {"B": 180}},
        },
        "routes": {"P": ["C1", "C2", "F"]},
        "route_stage_coefficients": {
            "P": {"C1": 0.5, "C2": 1.0, "F": 1.0}
        },
    }


def test_legacy_horizon_is_backward_compatible():
    policy = resolve_horizon_policy({"horizon_sec": 86400})
    assert policy.service_horizon_sec == 86400
    assert policy.planning_horizon_sec == 86400
    assert policy.recovery_checkpoints_sec == ()


def test_explicit_service_and_planning_horizon_with_recovery():
    policy = resolve_horizon_policy(
        {
            "horizon_sec": 115200,
            "service_horizon_sec": 86400,
            "planning_horizon_sec": 115200,
            "recovery_checkpoints_sec": [93600, 100800, 115200],
        }
    )
    assert policy.service_horizon_sec == 86400
    assert policy.planning_horizon_sec == 115200
    assert policy.recovery_checkpoints_sec == (93600, 100800, 115200)


def test_reject_checkpoint_outside_planning_horizon():
    with pytest.raises(ValueError):
        resolve_horizon_policy(
            {
                "horizon_sec": 86400,
                "service_horizon_sec": 86400,
                "planning_horizon_sec": 100000,
                "recovery_checkpoints_sec": [100001],
            }
        )


def test_route_arcs_are_explicit_and_ratio_is_unambiguous():
    operations, arcs = build_route_graph(_plant())
    assert len(operations) == 3
    assert len(arcs) == 2
    assert arcs[0].upstream_batches_per_downstream_batch == pytest.approx(0.5)
    assert required_upstream_batches(10, arcs[0]) == pytest.approx(5.0)
    assert arcs[1].upstream_batches_per_downstream_batch == pytest.approx(1.0)


def test_compound_type_identifies_stage_independently_of_route_position():
    plant = _plant()
    plant["routes"] = {"P": ["C1", "C2"]}
    plant["route_stage_coefficients"]["P"].pop("F")
    operations, _ = build_route_graph(plant)
    last = operations["P::S2::C2"]
    assert last.stage_name == "Master 2"
    assert not is_final_operation(last)

    plant["compounds"]["C2"].pop("type")
    with pytest.raises(ValueError, match="type is required"):
        build_route_graph(plant)


def test_empty_and_repeated_routes_fail_before_joint_model_build():
    empty = _plant()
    empty["routes"] = {"P": []}
    with pytest.raises(ValueError, match="must not be empty"):
        build_route_graph(empty)

    repeated = _plant()
    repeated["routes"] = {"P": ["C1", "C2", "C1", "F"]}
    with pytest.raises(ValueError, match="repeats a compound"):
        build_route_graph(repeated)


def test_route_coefficients_cannot_reference_compounds_outside_route():
    plant = _plant()
    plant["route_stage_coefficients"]["P"]["ZFLAP"] = 2.0
    with pytest.raises(ValueError, match="outside the route"):
        build_route_graph(plant)


def test_transition_setup_overrides_machine_fallback():
    plant = _plant()
    assert setup_seconds("C1", "C2", "A", plant) == 450
    assert setup_seconds("C2", "F", "A", plant) == 120


def test_transition_setup_fallback_matches_special_b_cleaning_runtime():
    plant = _plant()
    # Final -> Master on B: base 120 + two 180-second ZFLAP cleaning cycles.
    assert setup_seconds("F", "C1", "B", plant) == 480


def test_two_hour_weighing_lead_only_heavy_master1():
    plant = _plant()
    assert (
        stage_specific_release_sec(
            compound="C1",
            stage_name="Master 1",
            base_release_sec=100,
            replan_time_sec=1000,
            weighing_not_done=True,
            plant=plant,
        )
        == 8200
    )
    with pytest.raises(ValueError, match="conflicts with plant.compounds type"):
        stage_specific_release_sec(
            compound="C1",
            stage_name="Master 2",
            base_release_sec=100,
            replan_time_sec=1000,
            weighing_not_done=True,
            plant=plant,
        )
    assert (
        stage_specific_release_sec(
            compound="C2",
            stage_name="Master 2",
            base_release_sec=100,
            replan_time_sec=1000,
            weighing_not_done=True,
            plant=plant,
        )
        == 100
    )


def test_shift_reporting_can_split_one_job_across_shifts():
    shifts = [
        {"label": "A", "start_sec": 0, "end_sec": 28800},
        {"label": "B", "start_sec": 28800, "end_sec": 57600},
    ]
    assert shift_overlap_seconds(28000, 30000, shifts) == {
        "A": 800,
        "B": 1200,
    }


def test_shift_overlap_sums_repeated_reporting_labels():
    shifts = [
        {"label": "normal", "start_sec": 0, "end_sec": 100},
        {"label": "normal", "start_sec": 100, "end_sec": 200},
    ]
    assert shift_overlap_seconds(50, 150, shifts) == {"normal": 100}


def test_recovery_area_rewards_earlier_post_due_completion():
    checkpoints = [93600, 100800, 108000]
    early = cumulative_shortage_by_checkpoint(
        demand=10,
        initial_available=0,
        completions=[(93000, 10)],
        checkpoints_sec=checkpoints,
    )
    late = cumulative_shortage_by_checkpoint(
        demand=10,
        initial_available=0,
        completions=[(107000, 10)],
        checkpoints_sec=checkpoints,
    )
    assert (
        recovery_area(
            service_horizon_sec=86400,
            shortage_by_checkpoint=early,
        )
        == 0
    )
    assert recovery_area(
        service_horizon_sec=86400,
        shortage_by_checkpoint=late,
    ) > 0


def test_discrete_recovery_rejects_increasing_shortage():
    with pytest.raises(ValueError, match="non-increasing"):
        recovery_area(
            service_horizon_sec=100,
            shortage_by_checkpoint={200: 1.0, 300: 2.0},
        )


def test_pair_specific_big_m_is_tight_bound_based():
    assert (
        tight_sequence_big_m(
            predecessor_latest_end=5000,
            successor_earliest_start=2000,
            setup_sec=300,
        )
        == 3300
    )


def test_required_upstream_batches_rejects_invalid_arc_coefficient():
    with pytest.raises(ValueError, match="must be finite and > 0"):
        required_upstream_batches(
            10,
            RouteArc(
                upstream="u",
                downstream="v",
                upstream_batches_per_downstream_batch=0.0,
            ),
        )

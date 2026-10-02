import pytest

from banbury_aps import solve


def _base_plant(two_stage=False):
    compounds = {
        "F": {"type": "Final", "mix_sec": {"A": 10}, "age_after_sec": 0},
        "ZFLAP": {"type": "Cleaner", "mix_sec": {"A": 10}, "age_after_sec": 0},
    }
    routes = {"P": ["F"]}
    eligibility_overrides = {"F": ["A"]}
    if two_stage:
        compounds["M"] = {
            "type": "Master 1",
            "mix_sec": {"A": 10},
            "age_after_sec": 100,
        }
        routes = {"P": ["M", "F"]}
        eligibility_overrides["M"] = ["A"]
    return {
        "machines": {"A": {}},
        "compounds": compounds,
        "routes": routes,
        "rules": {
            "between_priority_sec": {"A": 0},
            "default_inter_batch_gap_sec": 0,
            "default_max_batches_per_priority": 20,
            "final_default_max_batches_per_priority": 20,
            "weighing_heavy_masters": [],
            "avoid_consecutive_on_A": [],
            "eligibility_overrides": eligibility_overrides,
        },
    }


def _shared_final_plant():
    return {
        "machines": {"A": {}},
        "compounds": {
            "F": {"type": "Final", "mix_sec": {"A": 10}, "age_after_sec": 0},
            "ZFLAP": {"type": "Cleaner", "mix_sec": {"A": 10}, "age_after_sec": 0},
        },
        "routes": {"P1": ["F"], "P2": ["F"]},
        "rules": {
            "between_priority_sec": {"A": 0},
            "default_inter_batch_gap_sec": 0,
            "default_max_batches_per_priority": 20,
            "final_default_max_batches_per_priority": 20,
            "weighing_heavy_masters": [],
            "avoid_consecutive_on_A": [],
            "eligibility_overrides": {"F": ["A"]},
        },
    }


def _emergency_plant():
    return {
        "machines": {"A": {}, "B": {}, "C": {}},
        "compounds": {
            "BINVX": {
                "type": "Master 1",
                "mix_sec": {"A": 10, "C": 10},
                "age_after_sec": 0,
            },
            "F": {"type": "Final", "mix_sec": {"B": 10}, "age_after_sec": 0},
            "ZFLAP": {"type": "Cleaner", "mix_sec": {"C": 10}, "age_after_sec": 0},
        },
        "routes": {"P": ["BINVX", "F"]},
        "rules": {
            "between_priority_sec": {"A": 0, "B": 0, "C": 0},
            "default_inter_batch_gap_sec": 0,
            "default_max_batches_per_priority": 20,
            "final_default_max_batches_per_priority": 20,
            "weighing_heavy_masters": [],
            "avoid_consecutive_on_A": [],
            "eligibility_overrides": {"F": ["B"]},
            "c_contamination_penalty_compounds": ["BINVX"],
        },
    }


def _scenario(*, service=100, planning=200, demand=3, checkpoints=None):
    return {
        "horizon_sec": service,
        "service_horizon_sec": service,
        "planning_horizon_sec": planning,
        "recovery_checkpoints_sec": checkpoints or [planning],
        "default_due_sec": service,
        "objective_mode": "hierarchical_v4",
        "engine": "exact_v6",
        "allow_unmet": True,
        "solver_time_limit_sec": 20,
        "shifts": {"A": [{"start_sec": 0, "end_sec": planning}]},
        "demand_by_product": {"P": demand},
        "usable_inventory": {},
        "due_by_product_sec": {},
        "direct_requirements": {},
        "line_rework_requested": {},
        "fixed_jobs": {},
        "production_utility_policy": {"enabled": False},
    }


def test_public_solve_routes_explicit_exact_v6_and_optimizes_joint_quantity():
    result = solve(_base_plant(), _scenario())

    assert result.success
    assert result.status == "OPTIMAL_CHECKPOINT_LEXICOGRAPHIC_V6"
    assert result.kpis["engine"] == "highs_checkpoint_joint_q_v6"
    assert result.kpis["contract_policy"]["aging_reference"] == "priority_end"
    assert result.kpis["checkpoint_exact"] is True
    assert result.kpis["continuous_recovery_exact"] is False
    assert result.kpis["eod_shortage_by_product"]["P"] == pytest.approx(0.0)
    assert sum(row["qty_batches"] for row in result.schedule if row["compound"] == "F") == 3
    final_row = next(row for row in result.schedule if row["compound"] == "F")
    assert final_row["start_sec"] == pytest.approx(0.0)
    assert final_row["end_sec"] == pytest.approx(30.0)
    assert final_row["tardiness_sec"] == pytest.approx(0.0)

    stage_names = [row["name"] for row in result.kpis["lexicographic_stages"]]
    assert stage_names == [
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
    assert result.kpis["total_tardiness_sec"] == pytest.approx(0.0)


def test_exact_v6_records_eod_shortage_then_recovers_after_master_aging():
    result = solve(
        _base_plant(two_stage=True),
        _scenario(service=50, planning=200, demand=1, checkpoints=[150, 200]),
    )

    assert result.success
    shortages = result.kpis["service_shortage_by_checkpoint"]
    assert shortages[50]["P"] == pytest.approx(1.0)
    assert shortages[150]["P"] == pytest.approx(0.0)
    assert shortages[200]["P"] == pytest.approx(0.0)

    master = next(row for row in result.schedule if row["compound"] == "M")
    final = next(row for row in result.schedule if row["compound"] == "F")
    assert final["start_sec"] >= master["end_sec"] + 100 - 1e-7
    assert final["ready_after_age_sec"] <= 150 + 1e-7
    assert final["tardiness_sec"] == pytest.approx(70.0)
    assert result.kpis["total_tardiness_sec"] == pytest.approx(70.0)


def test_exact_v6_production_utility_uses_service_demand_separate_from_production_cap():
    scenario = _scenario(service=100, planning=200, demand=2)
    scenario["production_utility_policy"] = {
        "enabled": True,
        "max_production_by_product": {"P": 3},
        "target_surplus_by_product": {"P": 1},
        "surplus_to_target_value": 0.25,
        "surplus_beyond_target_value": 0.05,
    }

    result = solve(_base_plant(), scenario)

    assert result.success
    assert result.kpis["service_demand_by_product"] == {"P": 2.0}
    assert result.kpis["production_target_by_product"] == {"P": 3.0}
    assert result.kpis["eod_shortage_by_product"]["P"] == pytest.approx(0.0)
    assert result.kpis["planning_horizon_surplus_by_product"]["P"] == pytest.approx(1.0)
    assert result.kpis["surplus_to_target_batches"] == pytest.approx(1.0)
    assert result.kpis["surplus_beyond_target_batches"] == pytest.approx(0.0)
    assert result.kpis["production_utility"] == pytest.approx(0.25)
    assert sum(row["qty_batches"] for row in result.schedule if row["compound"] == "F") == 3

    utility_stage = next(
        row
        for row in result.kpis["lexicographic_stages"]
        if row["name"] == "negative_production_utility"
    )
    assert utility_stage["status"] != "TRIVIAL_ZERO"
    assert utility_stage["objective_value"] == pytest.approx(-0.25)


def test_exact_v6_shared_final_inventory_is_allocated_once_and_reduces_production_cap():
    scenario = _scenario(service=100, planning=200, demand=1)
    scenario["demand_by_product"] = {"P1": 1, "P2": 1}
    scenario["usable_inventory"] = {"F": 1}

    result = solve(_shared_final_plant(), scenario)

    assert result.success
    assert result.kpis["eod_shortage_by_product"]["P1"] == pytest.approx(0.0)
    assert result.kpis["eod_shortage_by_product"]["P2"] == pytest.approx(0.0)
    assert sum(
        result.kpis["allocated_final_inventory_physical_by_product"].values()
    ) == pytest.approx(1.0)
    assert result.kpis["unallocated_final_inventory_physical_by_compound"]["F"] == pytest.approx(0.0)
    assert sum(row["qty_batches"] for row in result.schedule if row["compound"] == "F") == 1


def test_exact_v6_extension_tier_is_chosen_and_charged_end_to_end():
    plant = _base_plant()
    plant["compounds"]["F"]["mix_sec"]["A"] = 15
    scenario = _scenario(service=19, planning=20, demand=1, checkpoints=[20])
    scenario["shifts"] = {"A": [{"start_sec": 0, "end_sec": 10}]}
    scenario["shift_extension_policy"] = {
        "enabled": True,
        "tiers": [
            {"extra_sec": 0, "cost": 0.0, "label": "regular"},
            {"extra_sec": 10, "cost": 5.0, "label": "extended"},
        ],
    }

    result = solve(plant, scenario)

    assert result.success
    assert result.kpis["eod_shortage_by_product"]["P"] == pytest.approx(0.0)
    assert result.kpis["extension_cost"] == pytest.approx(5.0)
    used = result.kpis["shift_extension"]["selected_used_tiers"]
    assert len(used) == 1
    assert used[0]["label"] == "extended"
    extension_stage = next(
        row for row in result.kpis["lexicographic_stages"] if row["name"] == "extension_cost"
    )
    assert extension_stage["status"] != "TRIVIAL_ZERO"
    assert extension_stage["objective_value"] == pytest.approx(5.0)


def test_exact_v6_applies_machine_downtime_before_extension_tier_choice():
    plant = _base_plant()
    plant["compounds"]["F"]["mix_sec"]["A"] = 6
    scenario = _scenario(service=19, planning=20, demand=1, checkpoints=[20])
    scenario["shifts"] = {"A": [{"start_sec": 0, "end_sec": 10}]}
    scenario["machine_downtime"] = {"A": [{"start_sec": 5, "end_sec": 8}]}
    scenario["shift_extension_policy"] = {
        "enabled": True,
        "tiers": [
            {"extra_sec": 0, "cost": 0.0, "label": "regular"},
            {"extra_sec": 10, "cost": 5.0, "label": "extended"},
        ],
    }

    result = solve(plant, scenario)

    assert result.success
    final = next(row for row in result.schedule if row["compound"] == "F")
    assert final["start_sec"] >= 8 - 1e-7
    assert result.kpis["extension_cost"] == pytest.approx(5.0)


def test_exact_v6_baseline_stability_uses_public_v6_slot_identity():
    scenario = _scenario(service=100, planning=200, demand=1)
    scenario["baseline_schedule"] = {
        "V6__P::S1::F__K1": {"machine": "A", "start_sec": 40}
    }

    result = solve(_base_plant(), scenario)

    assert result.success
    final = next(row for row in result.schedule if row["compound"] == "F")
    assert final["start_sec"] == pytest.approx(40.0)
    assert result.kpis["baseline_machine_changes"] == pytest.approx(0.0)
    assert result.kpis["baseline_start_deviation_sec"] == pytest.approx(0.0)
    stability_stage = next(
        row
        for row in result.kpis["lexicographic_stages"]
        if row["name"] == "baseline_start_deviation_sec"
    )
    assert stability_stage["status"] != "TRIVIAL_ZERO"


def test_exact_v6_fixed_slot_is_hard_and_reported_fixed():
    scenario = _scenario(service=100, planning=200, demand=2)
    scenario["fixed_jobs"] = {
        "V6__P::S1::F__K1": {
            "machine": "A",
            "start_sec": 30,
            "qty_batches": 2,
        }
    }

    result = solve(_base_plant(), scenario)

    assert result.success
    final = next(row for row in result.schedule if row["compound"] == "F")
    assert final["fixed"] is True
    assert final["start_sec"] == pytest.approx(30.0)
    assert final["qty_batches"] == 2
    assert result.kpis["fixed_priority_slots"] == 1


def test_exact_v6_emergency_binvx_on_c_is_allowed_and_penalized():
    scenario = _scenario(service=100, planning=200, demand=1)
    scenario["shifts"] = {
        "B": [{"start_sec": 0, "end_sec": 200}],
        "C": [{"start_sec": 0, "end_sec": 200}],
    }
    scenario["allow_emergency_binvx_on_c"] = True

    result = solve(_emergency_plant(), scenario)

    assert result.success
    binvx = next(row for row in result.schedule if row["compound"] == "BINVX")
    assert binvx["machine"] == "C"
    assert result.kpis["emergency_batches"] == pytest.approx(1.0)
    assert result.kpis["c_contamination_batches"] == pytest.approx(1.0)
    emergency_stage = next(
        row
        for row in result.kpis["lexicographic_stages"]
        if row["name"] == "emergency_batches"
    )
    assert emergency_stage["objective_value"] == pytest.approx(1.0)


def test_exact_v6_rejects_unimplemented_direct_service_instead_of_silently_ignoring_it():
    scenario = _scenario()
    scenario["direct_requirements"] = {"F": 1}
    with pytest.raises(ValueError, match="direct_requirements"):
        solve(_base_plant(), scenario)


def test_v4_without_exact_v6_opt_in_still_preserves_old_exact_boundary():
    scenario = _scenario()
    scenario.pop("engine")
    with pytest.raises(ValueError, match="intentionally not routed"):
        solve(_base_plant(), scenario)


def _shared_final_inventory_plant():
    return {
        "machines": {"A": {}},
        "compounds": {
            "B": {"type": "Master 1", "mix_sec": {"A": 10}, "age_after_sec": 0},
            "C": {"type": "Final", "mix_sec": {"A": 10}, "age_after_sec": 0},
            "F": {"type": "Final", "mix_sec": {"A": 10}, "age_after_sec": 0},
            "ZFLAP": {"type": "Cleaner", "mix_sec": {"A": 10}, "age_after_sec": 0},
        },
        # P1 and P2 both sell the same physical Final compound C, so they compete
        # for one opening inventory pool. The B predecessor prevents either route
        # from creating C for free when the pool runs out.
        "routes": {"P1": ["B", "C"], "P2": ["B", "C"]},
        "route_stage_coefficients": {"P1": {"B": 1, "C": 1}, "P2": {"B": 1, "C": 1}},
        "rules": {
            "between_priority_sec": {"A": 0},
            "default_inter_batch_gap_sec": 0,
            "default_max_batches_per_priority": 20,
            "final_default_max_batches_per_priority": 20,
            "weighing_heavy_masters": [],
            "avoid_consecutive_on_A": [],
            "eligibility_overrides": {"B": ["A"], "C": ["A"], "F": ["A"]},
        },
    }


def _shared_final_inventory_scenario(opening_c):
    scenario = _scenario(service=10, planning=20, demand=1, checkpoints=[20])
    scenario["demand_by_product"] = {"P1": 1, "P2": 1}
    scenario["usable_inventory"] = {"C": opening_c}
    scenario["horizon_sec"] = 20
    scenario["shifts"] = {"A": [{"start_sec": 0, "end_sec": 20}]}
    return scenario

def test_public_v6_does_not_double_use_one_initial_final_batch():
    """One opening Final batch may satisfy only one product's service demand."""
    result = solve(
        _shared_final_inventory_plant(),
        _shared_final_inventory_scenario(opening_c=1),
    )

    assert result.success
    shortages = result.kpis["eod_shortage_by_product"]
    assert sum(shortages.values()) == pytest.approx(1.0)
    assert sorted(shortages.values()) == pytest.approx([0.0, 1.0])


def test_public_v6_splits_two_initial_batches_between_two_products():
    result = solve(
        _shared_final_inventory_plant(),
        _shared_final_inventory_scenario(opening_c=2),
    )

    assert result.success
    assert sum(result.kpis["eod_shortage_by_product"].values()) == pytest.approx(0.0)
    assert result.schedule == []


def test_public_v6_rejects_a_compound_that_is_final_typed_but_used_as_intermediate():
    """A Final-typed compound may not sit at a non-terminal route position.

    Stage identity comes from the registered compound type, not the route
    position, so this model would otherwise give P2 two Final operations.
    """
    plant = _shared_final_inventory_plant()
    plant["routes"] = {"P1": ["B", "C"], "P2": ["B", "C", "F"]}
    plant["route_stage_coefficients"] = {
        "P1": {"B": 1, "C": 1},
        "P2": {"B": 1, "C": 1, "F": 1},
    }

    with pytest.raises(ValueError, match="multiple Final operations"):
        solve(plant, _shared_final_inventory_scenario(opening_c=1))


def test_exact_v6_preserves_eod_shortage_and_recovers_three_stage_route_after_eod():
    """Manual acceptance case C01: no opening Master1 must not drop the route."""
    plant = {
        "machines": {"A": {}},
        "compounds": {
            "M1": {"type": "Master 1", "mix_sec": {"A": 235}, "age_after_sec": 28800},
            "M2": {"type": "Master 2", "mix_sec": {"A": 165}, "age_after_sec": 28800},
            "F": {"type": "Final", "mix_sec": {"A": 188}, "age_after_sec": 28800},
        },
        "routes": {"P": ["M1", "M2", "F"]},
        "rules": {
            "between_priority_sec": {"A": 0},
            "default_inter_batch_gap_sec": 0,
            "default_max_batches_per_priority": 20,
            "final_default_max_batches_per_priority": 20,
            "weighing_heavy_masters": [],
            "avoid_consecutive_on_A": [],
            "eligibility_overrides": {"M1": ["A"], "M2": ["A"], "F": ["A"]},
        },
    }
    scenario = _scenario(
        service=86400,
        planning=115200,
        demand=1,
        checkpoints=[93600, 115200],
    )
    scenario["shifts"] = {"A": [{"start_sec": 0, "end_sec": 115200}]}

    result = solve(plant, scenario)

    assert result.success
    shortages = result.kpis["service_shortage_by_checkpoint"]
    assert shortages[86400]["P"] == pytest.approx(1.0)
    assert shortages[93600]["P"] == pytest.approx(0.0)

    m1 = next(row for row in result.schedule if row["compound"] == "M1")
    m2 = next(row for row in result.schedule if row["compound"] == "M2")
    final = next(row for row in result.schedule if row["compound"] == "F")
    assert m2["start_sec"] >= m1["ready_after_age_sec"] - 1e-7
    assert final["start_sec"] >= m2["ready_after_age_sec"] - 1e-7
    assert final["ready_after_age_sec"] == pytest.approx(86988.0)
    assert final["tardiness_sec"] == pytest.approx(588.0)


def test_v6_special_final_120m_separation():
    """exact v6 enforces the 8-batch cap and the 7200s separation between consecutive lots."""
    from scripts.verify_model_constraints import tiny_plant, tiny_scenario

    plant = tiny_plant()
    scenario = tiny_scenario(demand_by_product={"IKU": 12})
    scenario["engine"] = "exact_v6"
    scenario["objective_mode"] = "hierarchical_v4"

    result = solve(plant, scenario)
    assert result.success
    gikuw = [r for r in result.schedule if r["compound"] == "GIKUW"]
    assert len(gikuw) == 2
    assert all(r["qty_batches"] <= 8 for r in gikuw)
    gap = gikuw[1]["start_sec"] - gikuw[0]["end_sec"]
    assert gap >= 7200 - 1e-6


def test_v6_max_aging_constraint():
    """exact v6 enforces upper bound on aging (material expiry delay)."""
    from scripts.verify_model_constraints import tiny_plant, tiny_scenario

    plant = tiny_plant()
    plant["compounds"]["CIKUX"]["age_after_sec"] = 100
    plant["compounds"]["CIKUX"]["max_age_after_sec"] = 500

    scenario = tiny_scenario(demand_by_product={"IKU": 5})
    scenario["engine"] = "exact_v6"
    scenario["objective_mode"] = "hierarchical_v4"
    scenario["fixed_jobs"] = {
        "fixed_dikux": {
            "compound": "DIKUX",
            "operation_id": "IKU::S2::DIKUX",
            "slot_index": 0,
            "start_sec": 1000,
        }
    }

    result = solve(plant, scenario)
    assert result.success
    cikux = next(r for r in result.schedule if r["compound"] == "CIKUX")
    dikux = next(r for r in result.schedule if r["compound"] == "DIKUX")

    wait_time = dikux["start_sec"] - cikux["end_sec"]
    assert wait_time >= 100 - 1e-6
    assert wait_time <= 500 + 1e-6
    assert cikux["end_sec"] >= 500 - 1e-6

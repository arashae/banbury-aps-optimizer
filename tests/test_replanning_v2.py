from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import optimizer as o


def base_scenario(engine="heuristic", horizon=10000):
    return {
        "horizon_sec": horizon,
        "default_due_sec": horizon,
        "direct_due_sec": horizon,
        "allow_unmet": False,
        "engine": engine,
        "heuristic_restarts": 6,
        "shifts": {
            "A": [{"start_sec": 0, "end_sec": horizon}],
            "B": [{"start_sec": 0, "end_sec": horizon}],
            "C": [{"start_sec": 0, "end_sec": horizon}],
        },
        "demand_by_product": {},
        "usable_inventory": {},
        "direct_requirements": {},
        "line_rework_requested": {},
        "main_compound_planned_batches": {},
        "fixed_jobs": {},
    }


def plant():
    return o.load_yaml(ROOT / "plant.yaml")


def test_gap_insertion_schedules_around_fixed_anchor():
    p = plant()
    s = base_scenario()
    s["direct_requirements"] = {"BHLVX": 4, "CHSUX": 1}
    s["fixed_jobs"] = {
        "DIRECT__CHSUX__L1": {"machine": "A", "start_sec": 4000}
    }
    result = o.solve_auto(p, s)
    validation = o.validate_result(result, p, s)
    assert validation["valid"], validation["errors"]
    rows = {r["job_id"]: r for r in result.schedule}
    assert rows["DIRECT__CHSUX__L1"]["start_sec"] == 4000
    assert rows["DIRECT__BHLVX__L1"]["end_sec"] <= 4000


def test_planned_downtime_is_removed_from_calendar_in_heuristic():
    p = plant()
    s = base_scenario()
    s["direct_requirements"] = {"BHLVX": 3}
    s["machine_downtime"] = {"A": [{"start_sec": 0, "end_sec": 3000}]}
    result = o.solve_auto(p, s)
    validation = o.validate_result(result, p, s)
    assert validation["valid"], validation["errors"]
    assert min(r["start_sec"] for r in result.schedule) >= 3000


def test_baseline_freeze_becomes_hard_fixed_job():
    p = plant()
    s = base_scenario()
    s["direct_requirements"] = {"CHSUX": 1, "BHLVX": 2}
    s["baseline_schedule"] = {
        "DIRECT__CHSUX__L1": {"machine": "A", "start_sec": 3500}
    }
    s["freeze_until_sec"] = 4000
    result = o.solve_auto(p, s)
    validation = o.validate_result(result, p, s)
    assert validation["valid"], validation["errors"]
    row = next(r for r in result.schedule if r["job_id"] == "DIRECT__CHSUX__L1")
    assert row["machine"] == "A"
    assert row["start_sec"] == 3500


def test_exact_engine_also_honors_downtime_after_normalization():
    p = plant()
    s = base_scenario(engine="milp", horizon=8000)
    s["solver_time_limit_sec"] = 10
    s["mip_rel_gap"] = 0.01
    # ZHRVW has no aging lag, so this test isolates calendar normalization.
    s["direct_requirements"] = {"ZHRVW": 1}
    s["machine_downtime"] = {"A": [{"start_sec": 0, "end_sec": 2500}]}
    result = o.solve_auto(p, s)
    validation = o.validate_result(result, p, s)
    assert result.success
    assert validation["valid"], validation["errors"]
    assert result.schedule[0]["start_sec"] >= 2500


def test_exact_aging_can_create_tardiness_beyond_production_horizon():
    p = plant()
    s = base_scenario(engine="milp", horizon=8000)
    s["solver_time_limit_sec"] = 10
    s["mip_rel_gap"] = 0.01
    # BHLVX ages for 8h. It is physically producible inside the 8000s shift,
    # but its ready time is after the due horizon; this must be represented as
    # tardiness rather than artificial MILP infeasibility.
    s["direct_requirements"] = {"BHLVX": 1}
    result = o.solve_auto(p, s)
    validation = o.validate_result(result, p, s)
    assert result.success
    assert validation["valid"], validation["errors"]
    assert result.schedule[0]["tardiness_sec"] > 8000


def test_mandatory_capacity_shortage_is_not_reported_as_success():
    p = plant()
    s = base_scenario(horizon=500)
    s["direct_requirements"] = {"BHLVX": 11}
    result = o.solve_auto(p, s)
    validation = o.validate_result(result, p, s)
    assert not result.success
    assert result.status == "HEURISTIC_INFEASIBLE"
    assert result.kpis["mandatory_unscheduled_batches"] > 0
    assert not validation["valid"]
    assert any(e["rule"] == "mandatory_unscheduled" for e in validation["errors"])

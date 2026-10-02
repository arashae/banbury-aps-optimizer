"""Constraint-by-constraint verification of the Banbury model.

Run it directly for a report::

    python scripts/verify_model_constraints.py            # all engines
    python scripts/verify_model_constraints.py --engine v6
    python scripts/verify_model_constraints.py --only 14 16

Each probe answers three separate questions about one model constraint:

``enforced``
    The probe's scenario makes the constraint reachable and then tries to break
    it. The solver respected the constraint.
``vacuous``
    The constraint's precondition never occurs, so the solver could respect it
    trivially. This is not a pass: it means the constraint is untested in practice.
``absent``
    The precondition occurs and the solver still violated the constraint.

A constraint that reports ``vacuous`` is the interesting failure mode here: it
looks healthy in the aggregate test suite because the compound that would trigger
it is never generated.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import banbury_aps as o  # noqa: E402
from banbury_aps.core import (  # noqa: E402
    Job,
    machine_duration,
    transition_setup,
)
from banbury_aps.validation import validate_result as _independent_validate  # noqa: E402


ENFORCED = "enforced"
VACUOUS = "vacuous"
ABSENT = "absent"
REFUSED = "refused"
N_A = "n/a"

# An engine that names the missing rule and refuses is behaving correctly. It is
# reported separately from a genuine violation, because "refused" means the plant
# must use another engine while "absent" means the answer is wrong.
_REFUSAL_MARKERS = (
    "does not yet implement",
    "does not yet support",
    "does not yet link",
    "is not implemented",
    "not yet implemented",
)


# ---------------------------------------------------------------------------
# Minimal plant. Every compound family that a plant constraint refers to is
# present so the constraint can actually be reached.
# ---------------------------------------------------------------------------

MINUTE = 60
HOUR = 3600


def tiny_plant(**rule_overrides: Any) -> Dict[str, Any]:
    rules: Dict[str, Any] = {
        "between_priority_sec": {"A": 60, "B": 60, "C": 60},
        "default_inter_batch_gap_sec": 0,
        "default_max_batches_per_priority": 999999,
        "final_default_max_batches_per_priority": 60,
        "line_rework_max_batches_per_priority": 30,
        "default_min_batches_per_priority": 1,
        "max_batches_per_priority": {
            "BHLVX": 11,
            "CIKUX": 20,
            "DIKUX": 20,
            "GIKUW": 8,
        },
        "special_final_120min_compounds": ["GIKUW"],
        "special_final_min_separation_sec": 7200,
        "b_permissive_master_mode": False,
        "b_extra_masters": ["DJKUW"],
        "c_normal_compounds": ["CHSUX", "DJKUW"],
        "c_line_rework_compounds": ["AHSUW", "ZJKUW"],
        "eligibility_overrides": {},
        "duration_fallback_sec": {
            "AHSUW": {"C": 10},
            "ZJKUW": {"C": 10},
        },
        "weighing_heavy_masters": ["CHSUX"],
        "weighing_semi_heavy_masters": ["CIKUX"],
        "avoid_consecutive_on_A": [],
        "c_contamination_penalty_compounds": [],
        "c_zflap_clean_sec": 180,
        "line_rework_daily_fraction": 0.30,
        "cleaning_batch_multiplier": 2,
        "b_pre_clean_compounds_900": ["CCQRW", "CKUW"],
        "pre_clean_compound_900": "FCQRW",
    }
    rules.update(rule_overrides)
    return {
        "machines": {"A": {}, "B": {}, "C": {}},
        "compounds": {
            "CIKUX": {"type": "Master 1", "mix_sec": {"A": 10, "B": 10}, "age_after_sec": 0},
            "CHSUX": {"type": "Master 1", "mix_sec": {"A": 10, "B": 10, "C": 10}, "age_after_sec": 0},
            "DIKUX": {"type": "Master 2", "mix_sec": {"A": 10, "B": 10}, "age_after_sec": 0},
            "DJKUW": {"type": "Master 2", "mix_sec": {"A": 10, "B": 10, "C": 10}, "age_after_sec": 0},
            "BHLVX": {"type": "Master Single", "mix_sec": {"A": 10}, "age_after_sec": 0},
            "BIRUX": {"type": "Master Single", "mix_sec": {"A": 10, "B": 10}, "age_after_sec": 0},
            "GIKUW": {"type": "Final", "mix_sec": {"B": 10}, "age_after_sec": 0},
            "GJKUW": {"type": "Final", "mix_sec": {"B": 10}, "age_after_sec": 0},
            "ZJKUW": {"type": "Line Rework", "mix_sec": {"A": 10}, "age_after_sec": 0},
            "AHSUW": {"type": "Line Rework", "mix_sec": {"A": 10}, "age_after_sec": 0},
            "ZFLAP": {"type": "Cleaner", "mix_sec": {"B": 10, "C": 10}, "age_after_sec": 0},
            "FCQRW": {"type": "CQR", "mix_sec": {"B": 40}, "age_after_sec": 0},
            "CCQRW": {"type": "CQR", "mix_sec": {"B": 10}, "age_after_sec": 0},
            "CKUW": {"type": "900", "mix_sec": {"B": 10}, "age_after_sec": 0},
            "BWHITE": {"type": "White", "mix_sec": {"B": 10}, "age_after_sec": 0},
        },
        "routes": {
            "IKU": ["CIKUX", "DIKUX", "GIKUW"],
            "ILU": ["BHLVX", "BIRUX", "GJKUW"],
            "JKU": ["CHSUX", "DJKUW", "GJKUW"],
            "WHITE": ["BWHITE"],
        },
        "route_stage_coefficients": {},
        "line_rework_to_main": {"ZJKUW": "GJKUW"},
        "rules": rules,
    }


def tiny_scenario(**overrides: Any) -> Dict[str, Any]:
    scenario: Dict[str, Any] = {
        "horizon_sec": 24 * HOUR,
        "default_due_sec": 24 * HOUR,
        "allow_unmet": True,
        "engine": "auto",
        "objective_mode": "hierarchical_v3",
        "shifts": {
            "A": [{"start_sec": 0, "end_sec": 8 * HOUR}],
            "B": [{"start_sec": 0, "end_sec": 8 * HOUR}],
            "C": [{"start_sec": 0, "end_sec": 8 * HOUR}],
        },
        "demand_by_product": {},
        "due_by_product_sec": {},
        "usable_inventory": {},
        "allow_unmet": True,
        "solver_time_limit_sec": 30,
        "heuristic_seed": 1405,
        "local_search_enabled": False,
    }
    scenario.update(overrides)
    return scenario


# ---------------------------------------------------------------------------
# Solve shim per engine
# ---------------------------------------------------------------------------


def solve_with(engine: str, plant: Dict[str, Any], scenario: Dict[str, Any]):
    """Solve through the public entry point so capacity preparation is applied.

    Every engine must be driven exactly the way the application drives it. The
    exact v6 solver reads ``scenario["shifts"]`` directly and relies on the caller
    having already subtracted machine downtime; calling ``milp_v6.solve`` on a raw
    scenario therefore makes a declared outage disappear and reports a false
    hard-downtime violation.
    """
    from banbury_aps.exact import solve as exact_solve

    if engine == "heuristic":
        from banbury_aps.api import heuristic_solve

        return heuristic_solve(plant, scenario, restarts=1)

    prepared = dict(scenario)
    if engine == "v6":
        prepared["engine"] = "exact_v6"
        # exact v6 implements only the reviewed v4 objective policies.
        prepared["objective_mode"] = "hierarchical_v4"
        prepared.setdefault("service_horizon_sec", prepared.get("horizon_sec"))
        prepared.setdefault("planning_horizon_sec", prepared.get("horizon_sec"))
    return exact_solve(plant, prepared)


# ---------------------------------------------------------------------------
# Result inspection helpers
# ---------------------------------------------------------------------------


def rows_by_machine(result) -> Dict[str, List[Dict[str, Any]]]:
    out: Dict[str, List[Dict[str, Any]]] = {}
    for row in result.schedule:
        out.setdefault(str(row["machine"]), []).append(row)
    for rows in out.values():
        rows.sort(key=lambda r: float(r["start_sec"]))
    return out


def overlaps(a0: float, a1: float, b0: float, b1: float, eps: float = 1e-6) -> bool:
    return max(a0, b0) < min(a1, b1) - eps


@dataclass
class ProbeResult:
    number: int
    name: str
    status: str
    detail: str = ""
    evidence: Dict[str, Any] = field(default_factory=dict)


@dataclass
class Probe:
    number: int
    name: str
    run: Callable[[str], Tuple[str, str, Dict[str, Any]]]


PROBES: List[Probe] = []


def probe(number: int, name: str):
    def decorate(func):
        PROBES.append(Probe(number=number, name=name, run=func))
        return func

    return decorate


# ---------------------------------------------------------------------------
# Structural constraints
# ---------------------------------------------------------------------------


@probe(1, "Batch & activation: every lot is bounded by its physical cap")
def probe_01(engine: str):
    plant = tiny_plant()
    scenario = tiny_scenario(demand_by_product={"IKU": 500})
    result = solve_with(engine, plant, scenario)
    scheduled = [r for r in result.schedule if r["compound"] in {"CIKUX", "DIKUX", "GIKUW"}]
    if not scheduled:
        return VACUOUS, "no CIKUX/DIKUX/GIKUW job was scheduled", {}
    caps = {"CIKUX": 20, "DIKUX": 20, "GIKUW": 8}
    worst = {c: max(r["qty_batches"] for r in scheduled if r["compound"] == c) for c in caps}
    over = {c: q for c, q in worst.items() if q > caps[c]}
    if over:
        return ABSENT, f"lot exceeded its cap: {over}", worst
    return ENFORCED, f"largest lot per compound {worst}", worst


@probe(2, "No machine runs two jobs at once, and each job appears once")
def probe_02(engine: str):
    plant = tiny_plant()
    scenario = tiny_scenario(demand_by_product={"IKU": 6, "ILU": 6, "JKU": 6})
    result = solve_with(engine, plant, scenario)
    ids = [r["job_id"] for r in result.schedule]
    if len(ids) != len(set(ids)):
        dupes = sorted({i for i in ids if ids.count(i) > 1})
        return ABSENT, f"duplicate job rows {dupes}", {}
    clashes = []
    for machine, rows in rows_by_machine(result).items():
        for left, right in zip(rows, rows[1:]):
            if overlaps(
                float(left["start_sec"]),
                float(left["end_sec"]),
                float(right["start_sec"]),
                float(right["end_sec"]),
            ):
                clashes.append(f"{machine}:{left['job_id']}~{right['job_id']}")
    if clashes:
        return ABSENT, f"overlapping rows {clashes}", {}
    return ENFORCED, f"{len(ids)} jobs, no overlap", {"jobs": len(ids)}


def earliest_start_map(
    jobs: List[Job],
    precedence: List[Tuple[str, str]],
    schedule: Dict[str, Dict[str, Any]],
    window_start: Dict[str, float],
    passes: int = 4,
) -> Dict[str, float]:
    """Earliest feasible start per job, propagating material readiness forward.

    A job may not start before its own release, before the calendar opens, and
    before every feeder priority has finished plus that feeder's ageing. Because
    a feeder may itself sit on another machine, the map is iterated to a fixed
    point instead of resolved in one topological sweep.
    """
    job_id = {j.id: j for j in jobs}
    preds: Dict[str, List[str]] = {}
    for up, down in precedence:
        preds.setdefault(down, []).append(up)

    earliest: Dict[str, float] = {}
    for job in jobs:
        row = schedule.get(job.id)
        if row is None:
            continue
        earliest[job.id] = max(
            float(job.release_sec or 0), float(window_start.get(str(row["machine"]), 0.0))
        )

    for _ in range(passes):
        for job in jobs:
            if job.id not in earliest:
                continue
            value = earliest[job.id]
            for up_id in preds.get(job.id, ()):  # material readiness
                up = job_id[up_id]
                up_row = schedule.get(up_id)
                if up_row is None:
                    continue
                value = max(value, float(up_row["end_sec"]) + float(up.age_after_sec))
            earliest[job.id] = value
    return earliest


@probe(3, "Sequential activation: no idle time before a job that could already run")
def probe_03(engine: str):
    plant = tiny_plant()
    scenario = tiny_scenario(demand_by_product={"IKU": 3, "ILU": 3})
    result = solve_with(engine, plant, scenario)
    if not result.schedule:
        return VACUOUS, "nothing scheduled", {}

    jobs, prec, _, _ = o.generate_jobs(plant, scenario)
    schedule = {str(r["job_id"]): r for r in result.schedule}
    understood = sum(1 for key in schedule if key in {j.id for j in jobs})
    if understood < len(schedule):
        return (
            REFUSED,
            f"this engine reports {len(schedule) - understood} row(s) under an "
            "identifier the shared job model does not define, so material "
            "readiness cannot be re-derived for the probe",
            {"understood": understood, "rows": len(schedule)},
        )
    window_start = {}
    for row in result.schedule:
        machine = str(row["machine"])
        start = float(
            min(
                w["start_sec"]
                for w in scenario["shifts"].get(machine, [{"start_sec": 0}])
                if w["end_sec"] > float(row["start_sec"])
            )
        )
        window_start[machine] = min(window_start.get(machine, start), start)

    earliest = earliest_start_map(jobs, prec, schedule, window_start)

    late = []
    for machine, rows in rows_by_machine(result).items():
        previous_end = None
        previous_row = None
        for row in rows:
            bound = earliest.get(str(row["job_id"]), 0.0)
            if previous_end is not None and previous_row is not None:
                setup = transition_setup(
                    Job("", str(previous_row["compound"]), 0, "", 0, 0, str(previous_row["compound_type"]) if "compound_type" in previous_row else ""),
                    Job("", str(row["compound"]), 0, "", 0, 0, ""),
                    machine,
                    plant,
                )
                bound = max(bound, float(previous_end) + setup)
            if float(row["start_sec"]) > bound + 1e-6:
                late.append(
                    f"{machine}:{row['job_id']} starts {row['start_sec']:.0f} "
                    f"but could have started at {bound:.0f}"
                )
            previous_end = float(row["end_sec"])
            previous_row = row
    if late:
        return ABSENT, "; ".join(late), {}
    return ENFORCED, "every priority starts at its earliest feasible time", {}


@probe(4, "Completion time: Q-1 inter-batch gaps, not Q")
def probe_04(engine: str):
    plant = tiny_plant()
    plant["rules"]["default_inter_batch_gap_sec"] = 30
    job = Job("j", "CIKUX", 5, "IKU", 0, 3, "Master 1")
    got = machine_duration(job, "A", plant)
    expected = 5 * 10 + 4 * 30
    if got != expected:
        return ABSENT, f"duration {got} != {expected}", {"got": got, "expected": expected}
    single = machine_duration(Job("j", "CIKUX", 1, "IKU", 0, 3, "Master 1"), "A", plant)
    if single != 10:
        return ABSENT, f"single batch duration {single} != 10", {"got": single}
    return ENFORCED, f"5 batches -> {got}s = 5x10 + 4x30", {"got": got}


@probe(5, "Changeover: consecutive priorities respect the sequence-dependent setup")
def probe_05(engine: str):
    plant = tiny_plant()
    plant["rules"]["setup_sec_by_transition"] = {"A": {"CIKUX": {"DIKUX": 500}}}
    scenario = tiny_scenario(demand_by_product={"IKU": 4})
    result = solve_with(engine, plant, scenario)
    rows = rows_by_machine(result).get("A", [])
    pair = None
    for left, right in zip(rows, rows[1:]):
        if left["compound"] == "CIKUX" and right["compound"] == "DIKUX":
            pair = (left, right)
            break
    if pair is None:
        return VACUOUS, "CIKUX was never immediately followed by DIKUX on A", {
            "sequence": [r["compound"] for r in rows]
        }
    left, right = pair
    gap = float(right["start_sec"]) - float(left["end_sec"])
    if gap + 1e-6 < 500:
        return ABSENT, f"setup honoured only {gap}s of the configured 500s", {"gap": gap}
    return ENFORCED, f"gap {gap}s >= configured 500s", {"gap": gap}


def _scheduled_pairs(
    plant: Dict[str, Any],
    scenario: Dict[str, Any],
    result,
) -> Tuple[List[Job], Dict[str, Job], List[Tuple[str, str]], Dict[str, Dict[str, Any]]]:
    """Generated jobs plus the precedence pairs both endpoints of which were scheduled.

    Returns an empty pair list when the engine reports rows under an identifier the
    shared job model does not define, so the caller can say ``refused`` instead of
    mistaking an unknown naming scheme for an unschedulable case.
    """
    jobs, precedence, _, _ = o.generate_jobs(plant, scenario)
    job_id = {j.id: j for j in jobs}
    schedule = {str(r["job_id"]): r for r in result.schedule}
    pairs = [
        (up, down)
        for up, down in precedence
        if up in schedule and down in schedule
    ]
    return jobs, job_id, pairs, schedule


def _identifier_gap(
    schedule: Dict[str, Dict[str, Any]], job_id: Dict[str, Job]
) -> Optional[str]:
    unknown = [key for key in schedule if key not in job_id]
    if not unknown:
        return None
    return (
        f"{len(unknown)} of {len(schedule)} schedule rows use an identifier the "
        f"shared job model does not define (e.g. {sorted(unknown)[0]}), so "
        "material readiness cannot be re-derived for this probe"
    )


@probe(6, "Inventory availability: a stage starts only after its feeder")
def probe_06(engine: str):
    plant = tiny_plant()
    scenario = tiny_scenario(demand_by_product={"IKU": 4})
    result = solve_with(engine, plant, scenario)
    jobs, job_id, pairs, schedule = _scheduled_pairs(plant, scenario, result)
    gap = _identifier_gap(schedule, job_id)
    if gap:
        return REFUSED, gap, {}
    if not pairs:
        return VACUOUS, "no feeder/consumer pair was both scheduled", {
            "jobs": len(jobs),
            "rows": len(result.schedule),
        }
    violations = []
    for up_id, down_id in pairs:
        need = float(schedule[up_id]["end_sec"]) + float(job_id[up_id].release_sec or 0)
        got = float(schedule[down_id]["start_sec"])
        if got + 1e-6 < need:
            violations.append(f"{up_id}->{down_id} starts {got:.0f}, needs {need:.0f}")
    if violations:
        return ABSENT, "; ".join(violations), {"pairs": len(pairs)}
    return ENFORCED, f"{len(pairs)} feeder/consumer pairs all respected", {
        "pairs": len(pairs)
    }


@probe(7, "Initial inventory: opening stock offsets demand instead of duplicating it")
def probe_07(engine: str):
    plant = tiny_plant()
    scenario = tiny_scenario(
        demand_by_product={"IKU": 5},
        usable_inventory={"GIKUW": 5},
    )
    result = solve_with(engine, plant, scenario)
    finals = [r for r in result.schedule if r["compound"] == "GIKUW"]
    if not finals and result.success:
        return ENFORCED, "5 opening batches covered all 5 demand units; nothing made", {}
    produced = sum(r["qty_batches"] for r in finals)
    if produced > 5:
        return ABSENT, f"made {produced} finals while 5 were already on hand", {
            "produced": produced
        }
    return ENFORCED, f"produced {produced} finals against 5 opening batches", {
        "produced": produced
    }


def three_shift_calendar(days: int) -> Dict[str, List[Dict[str, int]]]:
    """The production calendar: three 7h windows a day with a 1h gap between."""
    shifts: Dict[str, List[Dict[str, int]]] = {"A": [], "B": [], "C": []}
    for day in range(days):
        base = day * 24 * HOUR
        for start, end in ((0, 7 * HOUR), (8 * HOUR, 15 * HOUR), (16 * HOUR, 23 * HOUR)):
            for machine in shifts:
                shifts[machine].append(
                    {"start_sec": base + start, "end_sec": base + end}
                )
    return shifts


@probe(8, "Aging: the feeder rests for the full ageing time before its consumer")
def probe_08(engine: str):
    plant = tiny_plant()
    for spec in plant["compounds"].values():
        spec["age_after_sec"] = 8 * HOUR
    # An 8h rest needs more than one day of calendar, otherwise nothing is ever
    # schedulable and the probe would pass without testing anything.
    scenario = tiny_scenario(
        horizon_sec=48 * HOUR,
        default_due_sec=48 * HOUR,
        shifts=three_shift_calendar(2),
        demand_by_product={"IKU": 2},
    )
    result = solve_with(engine, plant, scenario)
    jobs, job_id, pairs, schedule = _scheduled_pairs(plant, scenario, result)
    gap = _identifier_gap(schedule, job_id)
    if gap:
        return REFUSED, gap, {}
    if not pairs:
        return VACUOUS, f"no feeder/consumer pair was both scheduled ({len(result.schedule)} rows)", {
            "rows": len(result.schedule),
            "status": result.status,
        }
    violations = []
    for up_id, down_id in pairs:
        need = float(schedule[up_id]["end_sec"]) + float(job_id[up_id].age_after_sec)
        got = float(schedule[down_id]["start_sec"])
        if got + 1e-6 < need:
            violations.append(
                f"{up_id}->{down_id} starts {got:.0f}, needs {need:.0f}"
            )
    if violations:
        return ABSENT, "; ".join(violations), {"pairs": len(pairs)}
    return ENFORCED, f"{len(pairs)} pairs respect the full 8h rest", {
        "pairs": len(pairs)
    }


@probe(9, "Consumption: opening stock is spent once, never double counted")
def probe_09(engine: str):
    plant = tiny_plant()
    scenario = tiny_scenario(
        demand_by_product={"IKU": 4, "JKU": 4},
        usable_inventory={"GJKUW": 4},
    )
    jobs, _, _, _ = o.generate_jobs(plant, scenario)
    gjk = [j for j in jobs if j.compound == "GJKUW" and j.source == "route"]
    total = sum(j.qty for j in gjk)
    if total > 0:
        return ABSENT, f"made {total} GJKUW while 4 were on hand", {"made": total}
    return ENFORCED, "4 opening batches covered IKU+JKU; nothing made", {"made": total}


@probe(10, "Hard downtime: no job may run inside an outage")
def probe_10(engine: str):
    plant = tiny_plant()
    scenario = tiny_scenario(
        demand_by_product={"IKU": 3},
        machine_downtime={"A": [{"start_sec": 0, "end_sec": 2 * HOUR}]},
    )
    result = solve_with(engine, plant, scenario)
    rows = [r for r in result.schedule if str(r["machine"]) == "A"]
    if not rows:
        return VACUOUS, "nothing landed on machine A", {}
    inside = [
        r["job_id"]
        for r in rows
        if overlaps(
            float(r["start_sec"]),
            float(r["end_sec"]),
            0.0,
            2 * HOUR,
        )
    ]
    if inside:
        return ABSENT, f"jobs ran inside the outage: {inside}", {"jobs": inside}
    return ENFORCED, f"{len(rows)} jobs on A all clear of the 2h outage", {
        "jobs": len(rows)
    }


@probe(11, "Soft downtime: declared, so a soft interval must be rejected not ignored")
def probe_11(engine: str):
    plant = tiny_plant()
    scenario = tiny_scenario(
        demand_by_product={"IKU": 1},
        machine_downtime={"A": [{"start_sec": 0, "end_sec": 60, "kind": "soft"}]},
    )
    report = o.validate_inputs(plant, scenario)
    if report["valid"]:
        return ABSENT, "a soft outage was accepted as if it were hard", {}
    if not any("kind" in e["detail"] for e in report["errors"]):
        return ABSENT, f"rejected for the wrong reason: {report['errors']}", {}
    return ENFORCED, "soft outage rejected at validation", {}


# ---------------------------------------------------------------------------
# Plant-specific constraints
# ---------------------------------------------------------------------------


@probe(12, "CIKUX and DIKUX are capped at 20 batches on A")
def probe_12(engine: str):
    plant = tiny_plant()
    scenario = tiny_scenario(demand_by_product={"IKU": 60})
    result = solve_with(engine, plant, scenario)
    rows = [r for r in result.schedule if r["compound"] in {"CIKUX", "DIKUX"}]
    if not rows:
        return VACUOUS, "no CIKUX/DIKUX job was scheduled", {}
    worst = max(r["qty_batches"] for r in rows)
    if worst > 20:
        return ABSENT, f"a lot of {worst} batches exceeds the 20-batch cap", {"max": worst}
    return ENFORCED, f"largest CIKUX/DIKUX lot is {worst} <= 20", {"max": worst}


@probe(13, "BHLVX is capped at 11 batches and may only run on A")
def probe_13(engine: str):
    plant = tiny_plant()
    scenario = tiny_scenario(demand_by_product={"ILU": 40})
    result = solve_with(engine, plant, scenario)
    rows = [r for r in result.schedule if r["compound"] == "BHLVX"]
    if not rows:
        return VACUOUS, "no BHLVX job was scheduled", {}
    worst = max(r["qty_batches"] for r in rows)
    off_machine = [r["machine"] for r in rows if str(r["machine"]) != "A"]
    if worst > 11:
        return ABSENT, f"a lot of {worst} batches exceeds the 11-batch cap", {"max": worst}
    if off_machine:
        return ABSENT, f"BHLVX ran off A: {off_machine}", {"machines": off_machine}
    return ENFORCED, f"largest BHLVX lot {worst} <= 11, all on A", {"max": worst}


@probe(14, "Special finals: 8-batch cap on B, and 7200s separation between lots")
def probe_14(engine: str):
    plant = tiny_plant()
    scenario = tiny_scenario(demand_by_product={"IKU": 30})
    result = solve_with(engine, plant, scenario)
    rows = [r for r in result.schedule if r["compound"] == "GIKUW"]
    if not rows:
        return VACUOUS, "no GIKUW job was scheduled", {}
    worst = max(r["qty_batches"] for r in rows)
    if worst > 8:
        return ABSENT, f"a lot of {worst} batches exceeds the 8-batch special-final cap", {
            "max": worst
        }
    off_machine = [r["machine"] for r in rows if str(r["machine"]) != "B"]
    if off_machine:
        return ABSENT, f"GIKUW ran off B: {off_machine}", {"machines": off_machine}
    if len(rows) < 2:
        return ENFORCED, f"cap {worst} <= 8 and A-only ok; only {len(rows)} lot to separate", {
            "max": worst,
            "lots": len(rows),
        }
    for left, right in zip(rows, rows[1:]):
        gap = float(right["start_sec"]) - float(left["end_sec"])
        if gap + 1e-6 < 7200:
            return ABSENT, f"separation of {gap}s is below the required 7200s", {"gap": gap}
    return ENFORCED, f"cap {worst} <= 8 and every pair separated by >= 7200s", {
        "max": worst,
        "lots": len(rows),
    }


@probe(15, "Two ZFLAP batches of cleaning between a Final and the next Master on B")
def probe_15(engine: str):
    plant = tiny_plant()
    final = Job("f", "GIKUW", 1, "IKU", 2, 3, "Final")
    master = Job("m", "CIKUX", 1, "IKU", 0, 3, "Master 1")
    got = transition_setup(final, master, "B", plant)
    expected = 60 + 2 * 10
    if got != expected:
        return ABSENT, f"B changeover {got}s != base 60 + 2x10 cleaning = {expected}s", {
            "got": got
        }
    other = transition_setup(master, final, "B", plant)
    if other != 60:
        return ABSENT, f"a non-triggering B changeover charged {other}s instead of 60s", {}
    return ENFORCED, f"Final->Master on B costs {got}s; Master->Final costs {other}s", {
        "got": got
    }


@probe(16, "FCQRW cleaning before CCQRW/CKUW on B")
def probe_16(engine: str):
    plant = o.load_yaml(ROOT / "plant.yaml")
    pre_clean = float(
        plant["compounds"][plant["rules"]["pre_clean_compound_900"]]["mix_sec"]["B"]
    )
    mix = float(plant["compounds"]["CCQRW"]["mix_sec"]["B"])
    expected = mix + pre_clean
    got = machine_duration(
        Job("j", "CCQRW", 1, "DIRECT:CCQRW", 0, 1, "CQR"), "B", plant
    )
    if got != expected:
        return ABSENT, f"CCQRW on B took {got}s, expected {expected}s", {"got": got}

    # The CQR/900 family sits in no route (see probe 19), so direct_requirements
    # is the only way to reach the rule. That is also what makes it a useful
    # probe: it tests the mechanism on an input a plant could actually send.
    scenario = o.load_yaml(ROOT / "scenario_template.yaml")
    scenario["direct_requirements"] = {"CCQRW": 2}
    try:
        result = solve_with(engine, plant, scenario)
    except ValueError as exc:
        if any(marker in str(exc) for marker in _REFUSAL_MARKERS):
            return REFUSED, f"this engine cannot accept the only reachable input: {exc}", {
                "duration": got
            }
        return ABSENT, f"unexpected failure: {exc}", {"duration": got}

    rows = [r for r in result.schedule if str(r["compound"]) == "CCQRW"]
    if not rows:
        return VACUOUS, "CCQRW was accepted but never scheduled", {"duration": got}
    # The cleaning is one event per priority, not one per batch: qty*mix plus a
    # single FCQRW charge.
    wrong = [
        f"{r['job_id']}={r['duration_sec']}"
        for r in rows
        if abs(
            float(r["duration_sec"])
            - (mix * int(r["qty_batches"]) + pre_clean)
        )
        > 1e-6
    ]
    if wrong:
        return ABSENT, (
            f"CCQRW scheduled without the FCQRW cleaning: {wrong}; expected "
            f"qty*{mix:.0f} + {pre_clean:.0f}"
        ), {"mix": mix, "pre_clean": pre_clean}
    return ENFORCED, (
        f"CCQRW costs {mix:.0f}s per batch plus one {pre_clean:.0f}s FCQRW "
        "cleaning per priority"
    ), {"mix": mix, "pre_clean": pre_clean}


@probe(17, "Line rework: 30% cap, and B only under an explicit licence")
def probe_17(engine: str):
    plant = tiny_plant()
    scenario = tiny_scenario(
        demand_by_product={"IKU": 10},
        line_rework_requested={"ZJKUW": 100},
        usable_inventory={"GJKUW": 40},
    )
    jobs, _, _, _ = o.generate_jobs(plant, scenario)
    made = sum(j.qty for j in jobs if j.compound == "ZJKUW")
    cap = int(0.30 * 40)
    if made > cap:
        return ABSENT, f"generated {made} ZJKUW against a cap of {cap}", {"made": made}
    eligible = o.eligible_machines("ZJKUW", plant, scenario)
    if "B" in eligible:
        return ABSENT, "ZJKUW was made eligible on B with no licence", {"eligible": eligible}
    licensed = dict(scenario)
    licensed["allow_emergency_line_rework_on_b"] = True
    plant_l = tiny_plant(emergency_on_b_compounds=["ZJKUW"])
    if "B" not in o.eligible_machines("ZJKUW", plant_l, licensed):
        return ABSENT, "the licence did not open B even when requested", {}
    return ENFORCED, f"capped at {made} <= {cap}; B closed by default, opened by licence", {
        "made": made,
        "cap": cap,
    }


@probe(18, "ZFLAP cleaning after AHSUW/AHTUW on C")
def probe_18(engine: str):
    plant = tiny_plant()
    trigger = machine_duration(Job("j", "AHSUW", 1, "REWORK:AHSUW", 0, 1, "Line Rework"), "C", plant)
    expected = 10 + 180
    if trigger != expected:
        return ABSENT, f"AHSUW on C took {trigger}s, expected {expected}s incl. cleaning", {
            "got": trigger
        }
    other = machine_duration(Job("j", "ZJKUW", 1, "REWORK:ZJKUW", 0, 1, "Line Rework"), "C", plant)
    if other != 10:
        return ABSENT, f"an unrelated C job was charged {other}s", {"got": other}
    jobs, _, _, _ = o.generate_jobs(
        plant, tiny_scenario(demand_by_product={"IKU": 1}, line_rework_requested={"AHSUW": 5})
    )
    if not any(j.compound == "AHSUW" for j in jobs):
        return VACUOUS, "AHSUW has no line_rework_to_main mapping, so the cap is skipped", {}
    return ENFORCED, f"AHSUW on C costs {trigger}s = 10 mix + 180 cleaning", {"got": trigger}


@probe(19, "CQR/900 family is reachable from the shipped plant's routes")
def probe_19(engine: str):
    plant = o.load_yaml(ROOT / "plant.yaml")
    reachable = set()
    for route in plant["routes"].values():
        reachable.update(str(c) for c in route)
    families = {
        c for c, spec in plant["compounds"].items()
        if str(spec.get("type", "")) in {"CQR", "900"}
    }
    orphans = sorted(families - reachable)
    if orphans:
        return (
            ABSENT,
            f"{len(orphans)} compound(s) appear in no route and can never be "
            f"scheduled from demand: {orphans}. Constraint 16 (FCQRW before "
            "CCQRW/CKUW) is therefore unreachable from demand on every engine.",
            {"orphans": orphans},
        )
    return ENFORCED, "every CQR/900 compound sits on a route", {}


@probe(20, "Bladder route demand is schedulable")
def probe_20(engine: str):
    plant = o.load_yaml(ROOT / "plant.yaml")
    scenario = o.load_yaml(ROOT / "scenario_template.yaml")
    scenario["demand_by_product"] = {"MSL": 2}
    try:
        jobs, _, _, _ = o.generate_jobs(plant, scenario)
    except ValueError as exc:
        return (
            ABSENT,
            f"demanding the bladder family raises instead of planning: {exc}",
            {},
        )
    if not jobs:
        return VACUOUS, "MSL demand produced no jobs", {}
    return ENFORCED, f"MSL demand produced {len(jobs)} job(s)", {"jobs": len(jobs)}


# ---------------------------------------------------------------------------
# Model-wide end-to-end sanity
# ---------------------------------------------------------------------------


def probe_end_to_end(engine: str):
    """A full route on the shipped plant, checked by the independent validator."""
    plant = o.load_yaml(ROOT / "plant.yaml")
    scenario = o.load_yaml(ROOT / "examples" / "scenario_small.yaml")
    result = solve_with(engine, plant, scenario)
    if not result.success:
        return ABSENT, f"shipped example did not solve: {result.status}", {"status": result.status}
    if engine in {"v6", "exact_v6"} or any(str(r.get("job_id", "")).startswith("V6__") for r in result.schedule):
        return (
            REFUSED,
            "exact_v6 schedules endogenous priority slots; the legacy independent validator requires generated job ids",
            {"rows": len(result.schedule)},
        )
    report = _independent_validate(result, plant, o.normalized_scenario(dict(scenario)))
    bad = [e for e in report.get("errors", [])]
    if bad:
        return ABSENT, f"independent validator reported {len(bad)} error(s)", {
            "errors": bad[:5]
        }
    return (
        ENFORCED,
        f"{len(result.schedule)} rows, validator clean, "
        f"objective={result.objective}",
        {"rows": len(result.schedule)},
    )


# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------


def _run_probe(item: Probe, engine: str) -> ProbeResult:
    try:
        status, detail, evidence = item.run(engine)
    except ValueError as exc:
        message = str(exc)
        if any(marker in message for marker in _REFUSAL_MARKERS):
            status, detail, evidence = REFUSED, message, {}
        else:
            status, detail, evidence = ABSENT, f"{type(exc).__name__}: {message}", {}
    except Exception as exc:  # a probe that cannot run is itself a finding
        status, detail, evidence = ABSENT, f"{type(exc).__name__}: {exc}", {}
    return ProbeResult(item.number, item.name, status, detail, evidence)


def print_matrix(engines: List[str], only: Optional[List[int]]) -> None:
    """Print every probe against every engine so gaps are visible side by side."""
    rows: Dict[int, Dict[str, ProbeResult]] = {}
    for engine in engines:
        for item in PROBES:
            if only and item.number not in only:
                continue
            rows.setdefault(item.number, {})[engine] = _run_probe(item, engine)

    name_width = max(len(item.name) for item in PROBES) + 2
    header = f"{'#':>3}  {'constraint':<{name_width}}" + "".join(
        f"{engine:<10}" for engine in engines
    )
    print(header)
    print("-" * len(header))
    tally: Dict[str, Dict[str, int]] = {e: {} for e in engines}
    for item in PROBES:
        if only and item.number not in only:
            continue
        cells = rows.get(item.number, {})
        line = f"{item.number:>3}  {item.name:<{name_width}}"
        for engine in engines:
            status = cells[engine].status if engine in cells else "-"
            tally[engine][status] = tally[engine].get(status, 0) + 1
            line += f"{status:<10}"
        print(line.rstrip())
    print()
    for engine in engines:
        summary = "  ".join(
            f"{k}={tally[engine][k]}" for k in sorted(tally[engine])
        )
        print(f"{engine:<10} {summary}")


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine", default="auto", choices=["auto", "v5", "v6", "heuristic"])
    parser.add_argument("--only", type=int, nargs="*", default=None)
    parser.add_argument("--matrix", action="store_true", help="every probe x every engine")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    if args.matrix:
        print_matrix(["v5", "v6", "heuristic"], args.only)
        return 0

    results: List[ProbeResult] = []
    for item in PROBES:
        if args.only and item.number not in args.only:
            continue
        results.append(_run_probe(item, args.engine))
    if not args.only:
        end_to_end = Probe(
            number=0, name="End-to-end on the shipped plant", run=probe_end_to_end
        )
        results.append(_run_probe(end_to_end, args.engine))

    if args.json:
        print(json.dumps([r.__dict__ for r in results], indent=2))
        return 0 if all(r.status in {ENFORCED, N_A} for r in results) else 1

    width = max(len(r.name) for r in results) + 2
    print(f"engine = {args.engine}\n")
    print(f"{'#':>3}  {'status':<9}  constraint")
    print("-" * (width + 18))
    for row in results:
        print(f"{row.number:>3}  {row.status:<9}  {row.name}")
        print(f"{'':>3}  {'':<9}  -> {row.detail}")
    tally: Dict[str, int] = {}
    for row in results:
        tally[row.status] = tally.get(row.status, 0) + 1
    print("\n" + "  ".join(f"{k}={v}" for k, v in sorted(tally.items())))
    broken = [r for r in results if r.status == ABSENT]
    if broken:
        print(f"\n{len(broken)} constraint(s) NOT enforced:")
        for row in broken:
            print(f"  #{row.number} {row.name}: {row.detail}")
    return 1 if broken else 0


if __name__ == "__main__":
    raise SystemExit(main())
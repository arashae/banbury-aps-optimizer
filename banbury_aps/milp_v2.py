from __future__ import annotations

import time
from typing import Any, Dict, List, Tuple

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import coo_matrix

from .core import Job, SolveResult, generate_jobs, machine_duration, transition_setup
from .plant_rules import resolved_plant_rules
from .preprocess import feasible_machines


class MILPBuilder:
    def __init__(self):
        self.names: List[str] = []
        self.lb: List[float] = []
        self.ub: List[float] = []
        self.integrality: List[int] = []
        self.c: List[float] = []
        self.rows: List[int] = []
        self.cols: List[int] = []
        self.vals: List[float] = []
        self.clb: List[float] = []
        self.cub: List[float] = []

    def var(
        self,
        name: str,
        lb: float = 0,
        ub: float = np.inf,
        integer: bool = False,
        obj: float = 0,
    ) -> int:
        idx = len(self.names)
        self.names.append(name)
        self.lb.append(lb)
        self.ub.append(ub)
        self.integrality.append(1 if integer else 0)
        self.c.append(obj)
        return idx

    def add(
        self,
        coefs: Dict[int, float],
        lb: float = -np.inf,
        ub: float = np.inf,
    ):
        row = len(self.clb)
        for col, value in coefs.items():
            if abs(value) > 0:
                self.rows.append(row)
                self.cols.append(col)
                self.vals.append(float(value))
        self.clb.append(lb)
        self.cub.append(ub)

    def eq(self, coefs: Dict[int, float], rhs: float):
        self.add(coefs, rhs, rhs)

    def le(self, coefs: Dict[int, float], rhs: float):
        self.add(coefs, -np.inf, rhs)

    def ge(self, coefs: Dict[int, float], rhs: float):
        self.add(coefs, rhs, np.inf)

    def matrices(self):
        matrix = coo_matrix(
            (self.vals, (self.rows, self.cols)),
            shape=(len(self.clb), len(self.names)),
        ).tocsr()
        return (
            np.array(self.c, dtype=float),
            np.array(self.integrality, dtype=np.int8),
            Bounds(np.array(self.lb, dtype=float), np.array(self.ub, dtype=float)),
            LinearConstraint(
                matrix,
                np.array(self.clb, dtype=float),
                np.array(self.cub, dtype=float),
            ),
        )


def _precedence_reachability(
    precedence: List[Tuple[str, str]], job_id_to_index: Dict[str, int], n_jobs: int
) -> Dict[int, set[int]]:
    """Return transitive descendants for safe reverse-arc pruning."""
    successors: Dict[int, List[int]] = {i: [] for i in range(n_jobs)}
    for up_id, down_id in precedence:
        if up_id in job_id_to_index and down_id in job_id_to_index:
            successors[job_id_to_index[up_id]].append(job_id_to_index[down_id])

    cache: Dict[int, set[int]] = {}

    def descendants(index: int) -> set[int]:
        if index in cache:
            return cache[index]
        result: set[int] = set()
        for down in successors[index]:
            result.add(down)
            result.update(descendants(down))
        cache[index] = result
        return result

    for index in range(n_jobs):
        descendants(index)
    return cache


def solve(plant: Dict[str, Any], scenario: Dict[str, Any]) -> SolveResult:
    started = time.time()
    jobs, precedence, _, generation_warnings = generate_jobs(plant, scenario)
    if not jobs:
        return SolveResult(
            "NO_JOBS",
            True,
            0.0,
            0.0,
            0.0,
            "No production jobs requested",
            [],
            [],
            {"warnings": generation_warnings},
        )

    horizon = int(scenario["horizon_sec"])
    rules = plant["rules"]
    objective_weights = plant.get("objective_weights", {})
    builder = MILPBuilder()

    job_id_to_index = {job.id: index for index, job in enumerate(jobs)}
    machines = list(plant["machines"].keys())
    shifts = scenario["shifts"]
    fixed = scenario.get("fixed_jobs", {})
    reach = _precedence_reachability(
        precedence, job_id_to_index, len(jobs)
    )

    presence: Dict[int, int] = {}
    start: Dict[int, int] = {}
    end: Dict[int, int] = {}
    tardiness: Dict[int, int] = {}
    assignment: Dict[Tuple[int, str], int] = {}
    shift_choice: Dict[Tuple[int, str, int], int] = {}
    eligible: Dict[int, List[str]] = {}
    duration: Dict[Tuple[int, str], int] = {}

    for job_index, job in enumerate(jobs):
        unmet_penalty = (
            float(objective_weights.get("unmet_batch", 10_000_000)) * job.qty
        )
        presence[job_index] = builder.var(
            f"present[{job.id}]",
            1 if job.mandatory else 0,
            1,
            integer=True,
        )
        missed = builder.var(
            f"miss[{job.id}]",
            0,
            0 if job.mandatory else 1,
            integer=True,
            obj=unmet_penalty,
        )
        builder.eq({presence[job_index]: 1, missed: 1}, 1)
        start[job_index] = builder.var(f"start[{job.id}]", 0, horizon)
        end[job_index] = builder.var(f"end[{job.id}]", 0, horizon)
        tardiness[job_index] = builder.var(
            f"tard[{job.id}]",
            0,
            horizon,
            obj=float(objective_weights.get("tardiness_sec", 20.0)),
        )

        eligible[job_index] = feasible_machines(job, plant, scenario)
        fixed_spec = fixed.get(job.id, {})
        if "machine" in fixed_spec:
            fixed_machine = str(fixed_spec["machine"])
            eligible[job_index] = [
                machine
                for machine in eligible[job_index]
                if machine == fixed_machine
            ]

        if not eligible[job_index]:
            if job.mandatory:
                raise ValueError(
                    f"Mandatory job {job.id}/{job.compound} has no feasible machine"
                )
            builder.eq({presence[job_index]: 1}, 0)
            continue

        builder.le(
            {start[job_index]: 1, presence[job_index]: -horizon}, 0
        )
        builder.le({end[job_index]: 1, presence[job_index]: -horizon}, 0)
        if job.release_sec > 0:
            builder.ge(
                {
                    start[job_index]: 1,
                    presence[job_index]: -job.release_sec,
                },
                0,
            )

        assignment_sum: Dict[int, float] = {presence[job_index]: -1}
        for machine in eligible[job_index]:
            assignment_penalty = 0.0
            if job.compound == "BINVX" and machine == "C":
                assignment_penalty += float(
                    objective_weights.get("emergency_assignment", 200_000)
                ) * job.qty
            if job.compound_type == "Line Rework" and machine == "B":
                assignment_penalty += float(
                    objective_weights.get("emergency_assignment", 200_000)
                ) * job.qty

            assignment[(job_index, machine)] = builder.var(
                f"assign[{job.id},{machine}]",
                0,
                1,
                integer=True,
                obj=assignment_penalty,
            )
            assignment_sum[assignment[(job_index, machine)]] = 1
            duration[(job_index, machine)] = machine_duration(
                job, machine, plant
            )

            shift_sum: Dict[int, float] = {
                assignment[(job_index, machine)]: -1
            }
            for shift_index, shift in enumerate(shifts.get(machine, [])):
                shift_start = int(shift["start_sec"])
                shift_end = int(shift["end_sec"])
                earliest = max(shift_start, int(job.release_sec))
                if earliest + duration[(job_index, machine)] > shift_end:
                    continue

                choice = builder.var(
                    f"shift[{job.id},{machine},{shift_index}]",
                    0,
                    1,
                    integer=True,
                )
                shift_choice[(job_index, machine, shift_index)] = choice
                shift_sum[choice] = 1

                # H is sufficient because start/end are already bounded in [0, H].
                builder.ge(
                    {start[job_index]: 1, choice: -horizon},
                    shift_start - horizon,
                )
                builder.le(
                    {end[job_index]: 1, choice: horizon},
                    shift_end + horizon,
                )
            builder.eq(shift_sum, 0)
        builder.eq(assignment_sum, 0)

        duration_equation = {
            end[job_index]: 1,
            start[job_index]: -1,
        }
        for machine in eligible[job_index]:
            duration_equation[assignment[(job_index, machine)]] = -duration[
                (job_index, machine)
            ]
        builder.eq(duration_equation, 0)

        if job.due_sec is not None:
            due = int(job.due_sec)
            ready_age = int(job.age_after_sec)
            big_m = horizon + ready_age + 1
            builder.ge(
                {
                    tardiness[job_index]: 1,
                    end[job_index]: -1,
                    presence[job_index]: -big_m,
                },
                ready_age - due - big_m,
            )
        else:
            builder.eq({tardiness[job_index]: 1}, 0)

    makespan = builder.var(
        "makespan",
        0,
        horizon,
        obj=float(objective_weights.get("makespan_sec", 1.0)),
    )
    for job_index in range(len(jobs)):
        builder.ge({makespan: 1, end[job_index]: -1}, 0)

    source: Dict[Tuple[str, int], int] = {}
    sink: Dict[Tuple[str, int], int] = {}
    use_machine: Dict[str, int] = {}
    avoid = set(rules.get("avoid_consecutive_on_A", []))
    created_arcs = 0
    pruned_precedence_arcs = 0
    pruned_fixed_arcs = 0

    for machine in machines:
        candidates = [
            job_index
            for job_index in range(len(jobs))
            if (job_index, machine) in assignment
        ]
        if not candidates:
            continue

        use_machine[machine] = builder.var(
            f"use[{machine}]", 0, 1, integer=True
        )
        source_sum = {use_machine[machine]: -1}
        sink_sum = {use_machine[machine]: -1}
        for job_index in candidates:
            source[(machine, job_index)] = builder.var(
                f"src[{machine},{jobs[job_index].id}]", 0, 1, integer=True
            )
            sink[(machine, job_index)] = builder.var(
                f"snk[{machine},{jobs[job_index].id}]", 0, 1, integer=True
            )
            source_sum[source[(machine, job_index)]] = 1
            sink_sum[sink[(machine, job_index)]] = 1
        builder.eq(source_sum, 0)
        builder.eq(sink_sum, 0)

        builder.le(
            {
                use_machine[machine]: 1,
                **{
                    assignment[(job_index, machine)]: -1
                    for job_index in candidates
                },
            },
            0,
        )
        builder.le(
            {
                **{
                    assignment[(job_index, machine)]: 1
                    for job_index in candidates
                },
                use_machine[machine]: -len(candidates),
            },
            0,
        )

        incoming: Dict[int, Dict[int, float]] = {
            job_index: {
                source[(machine, job_index)]: 1,
                assignment[(job_index, machine)]: -1,
            }
            for job_index in candidates
        }
        outgoing: Dict[int, Dict[int, float]] = {
            job_index: {
                sink[(machine, job_index)]: 1,
                assignment[(job_index, machine)]: -1,
            }
            for job_index in candidates
        }

        for left in candidates:
            for right in candidates:
                if left == right:
                    continue

                # right -> ... -> left in the technology DAG means left -> right
                # can never be a valid machine-sequence arc.
                if left in reach.get(right, set()):
                    pruned_precedence_arcs += 1
                    continue

                left_fixed = fixed.get(jobs[left].id, {})
                right_fixed = fixed.get(jobs[right].id, {})
                if (
                    left_fixed.get("machine") == machine
                    and right_fixed.get("machine") == machine
                    and "start_sec" in left_fixed
                    and "start_sec" in right_fixed
                    and float(left_fixed["start_sec"])
                    >= float(right_fixed["start_sec"])
                ):
                    pruned_fixed_arcs += 1
                    continue

                setup = transition_setup(
                    jobs[left], jobs[right], machine, plant
                )
                arc_objective = (
                    float(objective_weights.get("setup_sec", 0.05)) * setup
                )
                if (
                    machine == "A"
                    and jobs[left].compound in avoid
                    and jobs[right].compound in avoid
                ):
                    arc_objective += float(
                        objective_weights.get("heavy_adjacency", 50_000)
                    )

                arc = builder.var(
                    f"arc[{machine},{jobs[left].id}->{jobs[right].id}]",
                    0,
                    1,
                    integer=True,
                    obj=arc_objective,
                )
                created_arcs += 1
                incoming[right][arc] = 1
                outgoing[left][arc] = 1
                builder.le(
                    {arc: 1, assignment[(left, machine)]: -1}, 0
                )
                builder.le(
                    {arc: 1, assignment[(right, machine)]: -1}, 0
                )

                big_m = horizon + setup
                builder.ge(
                    {
                        start[right]: 1,
                        end[left]: -1,
                        arc: -big_m,
                    },
                    setup - big_m,
                )

        for job_index in candidates:
            builder.eq(incoming[job_index], 0)
            builder.eq(outgoing[job_index], 0)

    resolved_rules = resolved_plant_rules(plant)
    special_spacing = set(resolved_rules.special_final_compounds)
    spacing_sec = resolved_rules.special_final_separation_sec
    seen_precedence = set()
    for up_id, down_id in precedence:
        if up_id not in job_id_to_index or down_id not in job_id_to_index:
            continue
        up = job_id_to_index[up_id]
        down = job_id_to_index[down_id]
        if (up, down) in seen_precedence:
            continue
        seen_precedence.add((up, down))

        up_job = jobs[up]
        down_job = jobs[down]
        builder.le({presence[down]: 1, presence[up]: -1}, 0)

        if (
            up_job.compound == down_job.compound
            and up_job.compound in special_spacing
        ):
            age = 0
            extra = spacing_sec
        else:
            age = int(up_job.age_after_sec)
            extra = 0

        big_m = horizon + age + extra + 1
        builder.ge(
            {
                start[down]: 1,
                end[up]: -1,
                presence[down]: -big_m,
            },
            age + extra - big_m,
        )

    for job_id, spec in fixed.items():
        if job_id not in job_id_to_index:
            generation_warnings.append(
                f"fixed_jobs refers to unknown generated job id {job_id}"
            )
            continue
        job_index = job_id_to_index[job_id]
        builder.eq({presence[job_index]: 1}, 1)
        if "start_sec" in spec:
            builder.eq({start[job_index]: 1}, int(spec["start_sec"]))
        if "machine" in spec:
            machine = spec["machine"]
            if (job_index, machine) not in assignment:
                raise ValueError(
                    f"Fixed job {job_id} requests infeasible machine {machine}"
                )
            builder.eq({assignment[(job_index, machine)]: 1}, 1)

    c, integrality, bounds, constraints = builder.matrices()
    options = {
        "time_limit": float(scenario.get("solver_time_limit_sec", 120)),
        "mip_rel_gap": float(scenario.get("mip_rel_gap", 0.02)),
        "presolve": True,
        "disp": bool(scenario.get("solver_log", False)),
    }
    result = milp(
        c=c,
        integrality=integrality,
        bounds=bounds,
        constraints=constraints,
        options=options,
    )
    elapsed = time.time() - started

    model_size = {
        "variables": len(builder.names),
        "constraints": len(builder.clb),
        "nonzeros": len(builder.vals),
        "sequence_arcs": created_arcs,
        "pruned_precedence_arcs": pruned_precedence_arcs,
        "pruned_fixed_arcs": pruned_fixed_arcs,
    }

    if result.x is None:
        return SolveResult(
            status=f"STATUS_{result.status}",
            success=False,
            objective=None,
            mip_gap=None,
            solve_seconds=elapsed,
            message=str(result.message),
            schedule=[],
            unscheduled=[],
            kpis={
                "warnings": generation_warnings,
                "n_jobs": len(jobs),
                "model_size": model_size,
            },
        )

    solution = result.x
    schedule: List[Dict[str, Any]] = []
    unscheduled: List[Dict[str, Any]] = []
    for job_index, job in enumerate(jobs):
        if solution[presence[job_index]] <= 0.5:
            unscheduled.append(
                {
                    "job_id": job.id,
                    "compound": job.compound,
                    "qty": job.qty,
                    "product": job.product,
                    "reason": "capacity/objective",
                }
            )
            continue

        selected_machine = next(
            (
                machine
                for machine in eligible[job_index]
                if solution[assignment[(job_index, machine)]] > 0.5
            ),
            None,
        )
        start_value = float(solution[start[job_index]])
        end_value = float(solution[end[job_index]])
        selected_shift = None
        if selected_machine is not None:
            for shift_index, _ in enumerate(shifts.get(selected_machine, [])):
                key = (job_index, selected_machine, shift_index)
                if key in shift_choice and solution[shift_choice[key]] > 0.5:
                    selected_shift = shift_index
                    break

        schedule.append(
            {
                "job_id": job.id,
                "product": job.product,
                "stage": job.stage_index + 1,
                "compound": job.compound,
                "type": job.compound_type,
                "qty_batches": job.qty,
                "machine": selected_machine,
                "shift_index": selected_shift,
                "start_sec": round(start_value, 3),
                "end_sec": round(end_value, 3),
                "duration_sec": round(end_value - start_value, 3),
                "ready_after_age_sec": round(
                    end_value + job.age_after_sec, 3
                ),
                "due_sec": job.due_sec,
                "tardiness_sec": round(
                    float(solution[tardiness[job_index]]), 3
                ),
                "source": job.source,
                "fixed": job.id in fixed,
            }
        )

    schedule.sort(
        key=lambda row: (
            row["machine"] or "Z",
            row["start_sec"],
            row["compound"],
        )
    )

    by_machine: Dict[str, Dict[str, float]] = {}
    for machine in machines:
        rows = [row for row in schedule if row["machine"] == machine]
        processing = sum(row["duration_sec"] for row in rows)
        available = sum(
            max(0, int(shift["end_sec"]) - int(shift["start_sec"]))
            for shift in shifts.get(machine, [])
        )
        by_machine[machine] = {
            "jobs": len(rows),
            "processing_sec": round(processing, 3),
            "available_sec": available,
            "processing_utilization": round(processing / available, 4)
            if available
            else 0,
        }

    requested_batches = sum(job.qty for job in jobs)
    unscheduled_batches = sum(row["qty"] for row in unscheduled)
    total_tardiness = sum(row["tardiness_sec"] for row in schedule)
    max_end = max((row["end_sec"] for row in schedule), default=0)
    mip_gap = getattr(result, "mip_gap", None)
    if mip_gap is not None and np.isfinite(mip_gap):
        mip_gap = float(mip_gap)
    else:
        mip_gap = None

    status_map = {
        0: "OPTIMAL",
        1: "LIMIT_REACHED",
        2: "INFEASIBLE",
        3: "UNBOUNDED",
        4: "ERROR",
    }
    status = status_map.get(int(result.status), f"STATUS_{result.status}")
    kpis = {
        "engine": "highs_milp_v2",
        "n_jobs": len(jobs),
        "scheduled_jobs": len(schedule),
        "unscheduled_jobs": len(unscheduled),
        "requested_batches": requested_batches,
        "unscheduled_batches": unscheduled_batches,
        "service_level_batches": round(
            (requested_batches - unscheduled_batches) / requested_batches, 5
        )
        if requested_batches
        else 1.0,
        "total_tardiness_sec": round(total_tardiness, 3),
        "makespan_sec": round(max_end, 3),
        "by_machine": by_machine,
        "warnings": generation_warnings,
        "model_size": model_size,
    }

    return SolveResult(
        status=status,
        success=result.x is not None,
        objective=float(result.fun) if result.fun is not None else None,
        mip_gap=mip_gap,
        solve_seconds=elapsed,
        message=str(result.message),
        schedule=schedule,
        unscheduled=unscheduled,
        kpis=kpis,
    )

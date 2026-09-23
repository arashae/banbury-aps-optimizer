from __future__ import annotations

import random
import time
from typing import Any, Dict, List, Optional, Set, Tuple

from .core import Job, SolveResult, generate_jobs, machine_duration, transition_setup
from .preprocess import (
    baseline_job_map,
    effective_shifts,
    feasible_machines,
    frozen_job_specs,
)
from .service_accounting import (
    allocated_final_inventory_equivalents,
    final_stage_coefficient,
)
from .search_budget import budget_snapshot, deadline_reached, resolve_search_deadline


def _edge_lag_sec(up: Job, dn: Job, plant: Dict[str, Any]) -> int:
    rules = plant["rules"]
    special = set(
        rules.get("special_final_120min_compounds", ["GIKUW", "GILUW", "GJKVW"])
    )
    if up.compound == dn.compound and up.compound in special:
        return int(rules.get("special_final_min_separation_sec", 7200))
    return int(up.age_after_sec)


def _rows_in_shift(
    rows: List[Dict[str, Any]], shift: Dict[str, int]
) -> List[Dict[str, Any]]:
    start, end = float(shift["start_sec"]), float(shift["end_sec"])
    return sorted(
        [
            row
            for row in rows
            if float(row["start_sec"]) >= start - 1e-9
            and float(row["end_sec"]) <= end + 1e-9
        ],
        key=lambda row: float(row["start_sec"]),
    )


def _find_insertion_slot(
    machine: str,
    job_idx: int,
    jobs: List[Job],
    machine_rows: List[Dict[str, Any]],
    shifts: List[Dict[str, int]],
    earliest_start: float,
    latest_finish: float,
    duration: int,
    plant: Dict[str, Any],
) -> Optional[Tuple[Tuple[float, float, int], int, float, float, float]]:
    """Find the earliest feasible hole, including holes before/between frozen jobs."""
    best = None
    job = jobs[job_idx]
    # Machine sequence is global across availability windows. In particular, a
    # job at the start of a later shift still needs setup after the last job of
    # the previous shift. Looking only at rows contained in the current window
    # silently dropped that transition.
    rows = sorted(machine_rows, key=lambda row: float(row["start_sec"]))
    for position in range(len(rows) + 1):
        previous = rows[position - 1] if position > 0 else None
        following = rows[position] if position < len(rows) else None

        lower = float(earliest_start)
        setup_before = 0
        if previous is not None:
            previous_idx = int(previous["_idx"])
            setup_before = transition_setup(
                jobs[previous_idx], job, machine, plant
            )
            lower = max(lower, float(previous["end_sec"]) + setup_before)

        setup_after = 0
        upper = float(latest_finish)
        if following is not None:
            following_idx = int(following["_idx"])
            setup_after = transition_setup(
                job, jobs[following_idx], machine, plant
            )
            upper = min(upper, float(following["start_sec"]) - setup_after)

        for shift_index, shift in enumerate(shifts):
            shift_start = float(shift["start_sec"])
            shift_end = float(shift["end_sec"])
            start = max(shift_start, lower)
            end = start + duration
            if end > shift_end + 1e-9 or end > upper + 1e-9:
                continue

            incremental_setup = setup_before + setup_after
            if previous is not None and following is not None:
                incremental_setup -= transition_setup(
                    jobs[int(previous["_idx"])],
                    jobs[int(following["_idx"])],
                    machine,
                    plant,
                )

            key = (end, float(max(0, incremental_setup)), position)
            candidate = (
                key,
                shift_index,
                start,
                end,
                float(incremental_setup),
            )
            if best is None or candidate[0] < best[0]:
                best = candidate
    return best


def _sequence_metrics(
    machine_rows: Dict[str, List[Dict[str, Any]]],
    jobs: List[Job],
    plant: Dict[str, Any],
) -> Tuple[float, int]:
    setup_total = 0.0
    heavy_adjacencies = 0
    avoid = set(plant["rules"].get("avoid_consecutive_on_A", []))

    for machine, rows in machine_rows.items():
        ordered = sorted(rows, key=lambda row: float(row["start_sec"]))
        for left, right in zip(ordered, ordered[1:]):
            left_job = jobs[int(left["_idx"])]
            right_job = jobs[int(right["_idx"])]
            setup_total += transition_setup(left_job, right_job, machine, plant)
            if (
                machine == "A"
                and left_job.compound in avoid
                and right_job.compound in avoid
            ):
                heavy_adjacencies += 1
    return setup_total, heavy_adjacencies


def _service_critical_indices(
    jobs: List[Job],
    predecessors: Dict[int, List[int]],
    plant: Dict[str, Any],
    scenario: Dict[str, Any],
) -> Set[int]:
    """Identify the generated job subset required to protect customer service.

    ``production_utility_policy`` expands the route-generation target so the same
    generated job list can contain both customer-demand work and optional capacity-
    filling surplus. The constructive heuristic must not let the latter consume a
    slot before a feasible demand route merely because the surplus job can start
    earlier.

    Routed service is defined at Final level, exactly like objective_policy.py. We
    mark enough generated Final lots to cover demand net of the Final inventory
    actually allocated by canonical route generation, expressed in final-equivalent
    product units, then recursively mark every generated predecessor needed by
    those Final lots. Direct and line-rework requirements are service-facing by
    construction. A lot that straddles the service/surplus boundary is conservatively
    service-critical as a whole; lot splitting remains the generator's responsibility.
    """
    critical: Set[int] = {
        i
        for i, job in enumerate(jobs)
        if bool(job.mandatory)
        or job.source in {"direct", "line_rework"}
    }

    service_raw = scenario.get(
        "_service_demand_by_product",
        scenario.get("demand_by_product", {}),
    )
    service_demand = {
        str(product): max(0, int(quantity))
        for product, quantity in service_raw.items()
    }
    jobs_by_id = {job.id: job for job in jobs}
    allocated_inventory = allocated_final_inventory_equivalents(
        jobs_by_id, plant, scenario
    )

    finals_by_product: Dict[str, List[int]] = {}
    for i, job in enumerate(jobs):
        if (
            job.source == "route"
            and int(job.stage_index) == int(job.stage_count) - 1
        ):
            finals_by_product.setdefault(str(job.product), []).append(i)

    for product, demand in service_demand.items():
        if demand <= 0:
            continue
        coefficient = final_stage_coefficient(product, plant)
        production_needed = max(
            0.0,
            float(demand) - float(allocated_inventory.get(product, 0.0)),
        )
        covered = 0.0
        for i in finals_by_product.get(product, []):
            if covered + 1e-12 >= production_needed:
                break
            critical.add(i)
            covered += float(jobs[i].qty) / float(coefficient)

    # Close the set upstream through the actual overlap-aware precedence graph.
    stack = list(critical)
    while stack:
        downstream = stack.pop()
        for upstream in predecessors.get(downstream, []):
            if upstream not in critical:
                critical.add(upstream)
                stack.append(upstream)
    return critical


def _drop_priority(
    index: int,
    jobs: List[Job],
    service_critical: Set[int],
    critical_tail,
) -> Tuple[bool, bool, int, float]:
    """Prefer dropping optional capacity-fill before customer-service work."""
    return (
        index in service_critical,
        bool(jobs[index].mandatory),
        int(jobs[index].qty),
        float(critical_tail(index)),
    )


def _choose_constructive_candidate(
    candidates: List[Tuple[Any, int, Any]],
    service_critical: Set[int],
    lookahead: float,
):
    """Choose one placement without allowing surplus to jump ahead of service.

    If at least one feasible ready service-critical job exists, compare only those
    jobs in this construction step. Gap insertion can still place optional surplus
    before them later if a genuine earlier hole remains, so the rule protects
    service without wasting capacity.
    """
    service_candidates = [
        candidate
        for candidate in candidates
        if int(candidate[1]) in service_critical
    ]
    pool = service_candidates or candidates
    minimum_start = min(candidate[2][3] for candidate in pool)
    near = [
        candidate
        for candidate in pool
        if candidate[2][3] <= minimum_start + lookahead
    ]
    near.sort(key=lambda candidate: candidate[0])
    return near[0]


def heuristic_solve(
    plant: Dict[str, Any], scenario: Dict[str, Any], restarts: int = 80
) -> SolveResult:
    """Fast multi-start gap-insertion scheduler for operational replanning.

    The engine inserts work into holes around frozen jobs, subtracts downtime,
    preserves a freeze window and penalizes unnecessary baseline movement. When
    route-safe surplus is enabled, construction is explicitly service-first: the
    customer-demand route subset is protected before optional capacity-fill jobs.
    """
    started = time.time()
    started_perf = time.perf_counter()
    deadline = resolve_search_deadline(scenario, started_perf=started_perf)
    jobs, precedence, _, generation_warnings = generate_jobs(plant, scenario)
    warnings = list(generation_warnings)
    if not jobs:
        return SolveResult(
            "NO_JOBS",
            True,
            0.0,
            None,
            0.0,
            "No production jobs requested",
            [],
            [],
            {"warnings": warnings},
        )

    job_index = {job.id: index for index, job in enumerate(jobs)}
    predecessors: Dict[int, List[int]] = {i: [] for i in range(len(jobs))}
    successors: Dict[int, List[int]] = {i: [] for i in range(len(jobs))}
    for up_id, down_id in precedence:
        if up_id not in job_index or down_id not in job_index:
            continue
        up, down = job_index[up_id], job_index[down_id]
        if up not in predecessors[down]:
            predecessors[down].append(up)
            successors[up].append(down)

    service_critical = _service_critical_indices(
        jobs, predecessors, plant, scenario
    )

    machines = list(plant["machines"].keys())
    shifts = {
        machine: effective_shifts(scenario, machine) for machine in machines
    }
    eligible = {
        i: feasible_machines(job, plant, scenario)
        for i, job in enumerate(jobs)
    }
    durations = {
        (i, machine): machine_duration(jobs[i], machine, plant)
        for i in range(len(jobs))
        for machine in eligible[i]
    }
    min_processing = {
        i: min(
            (durations[(i, machine)] for machine in eligible[i]),
            default=10**12,
        )
        for i in range(len(jobs))
    }

    tail_cache: Dict[int, float] = {}

    def critical_tail(index: int) -> float:
        if index in tail_cache:
            return tail_cache[index]
        if not successors[index]:
            tail_cache[index] = float(
                jobs[index].age_after_sec
                if jobs[index].due_sec is not None
                else 0
            )
            return tail_cache[index]
        tail_cache[index] = max(
            _edge_lag_sec(jobs[index], jobs[down], plant)
            + min_processing[down]
            + critical_tail(down)
            for down in successors[index]
        )
        return tail_cache[index]

    for i in range(len(jobs)):
        critical_tail(i)

    default_due = int(
        scenario.get("default_due_sec", scenario["horizon_sec"])
    )
    product_due = {
        key: int(value)
        for key, value in scenario.get("due_by_product_sec", {}).items()
    }
    due_for = {
        i: int(
            jobs[i].due_sec
            if jobs[i].due_sec is not None
            else product_due.get(jobs[i].product, default_due)
        )
        for i in range(len(jobs))
    }

    product_indices: Dict[str, List[int]] = {}
    for i, job in enumerate(jobs):
        product_indices.setdefault(job.product, []).append(i)

    product_slack: Dict[str, float] = {}
    for product, indices in product_indices.items():
        # Surplus route work must not make the customer-demand route appear more
        # urgent than it really is. If the product has service-critical generated
        # jobs, compute its route slack on that subset only.
        service_indices = [i for i in indices if i in service_critical]
        slack_indices = service_indices or indices
        work = sum(
            min_processing[i]
            for i in slack_indices
            if min_processing[i] < 10**11
        )
        stages = {jobs[i].stage_index for i in slack_indices}
        aging = sum(
            max(
                (
                    jobs[i].age_after_sec
                    for i in slack_indices
                    if jobs[i].stage_index == stage
                ),
                default=0,
            )
            for stage in stages
        )
        product_slack[product] = float(
            min(due_for[i] for i in slack_indices) - work - aging
        )

    fixed = frozen_job_specs(scenario)
    baseline = baseline_job_map(scenario)
    objective_weights = plant.get("objective_weights", {})
    rng = random.Random(int(scenario.get("heuristic_seed", 1405)))
    restarts = int(scenario.get("heuristic_restarts", restarts))
    lookahead = float(scenario.get("heuristic_lookahead_sec", 3600))

    unknown_fixed = [job_id for job_id in fixed if job_id not in job_index]
    for job_id in unknown_fixed:
        warnings.append(f"fixed/frozen job id not generated: {job_id}")

    best = None
    best_score = float("inf")
    restarts_started = 0
    budget_exhausted = False

    for restart in range(max(1, restarts)):
        # A full constructive restart is one atomic candidate; once it starts,
        # it is allowed to finish, but a later restart is never admitted late.
        if deadline_reached(deadline):
            budget_exhausted = True
            break
        restarts_started += 1
        scheduled: Dict[int, Dict[str, Any]] = {}
        machine_rows: Dict[str, List[Dict[str, Any]]] = {
            machine: [] for machine in machines
        }
        dropped = set()
        remaining = set(range(len(jobs)))
        fixed_error = bool(unknown_fixed)

        for job_id, spec in fixed.items():
            if job_id not in job_index:
                continue
            i = job_index[job_id]
            if "machine" not in spec or "start_sec" not in spec:
                # Partial manual fixing remains an exact-MILP feature. Freeze-window
                # rows generated from a baseline always carry both fields.
                fixed_error = True
                continue
            machine = str(spec["machine"])
            if machine not in eligible[i]:
                fixed_error = True
                continue
            start = float(spec["start_sec"])
            end = start + durations[(i, machine)]
            shift_index = next(
                (
                    k
                    for k, shift in enumerate(shifts[machine])
                    if start >= float(shift["start_sec"]) - 1e-9
                    and end <= float(shift["end_sec"]) + 1e-9
                ),
                None,
            )
            if shift_index is None:
                fixed_error = True
                continue
            record = {
                "machine": machine,
                "shift_index": shift_index,
                "start_sec": start,
                "end_sec": end,
                "_idx": i,
                "fixed": True,
            }
            scheduled[i] = record
            machine_rows[machine].append(record)
            remaining.discard(i)

        for machine in machines:
            machine_rows[machine].sort(key=lambda row: row["start_sec"])
            ordered = machine_rows[machine]
            for left, right in zip(ordered, ordered[1:]):
                left_job = jobs[int(left["_idx"])]
                right_job = jobs[int(right["_idx"])]
                required = float(left["end_sec"]) + transition_setup(
                    left_job, right_job, machine, plant
                )
                if float(right["start_sec"]) + 1e-9 < required:
                    fixed_error = True

        while remaining:
            invalid = [
                i
                for i in remaining
                if any(pred in dropped for pred in predecessors[i])
            ]
            for i in invalid:
                dropped.add(i)
                remaining.remove(i)
            if not remaining:
                break

            ready = [
                i
                for i in remaining
                if all(pred in scheduled for pred in predecessors[i])
            ]
            if not ready:
                i = min(
                    remaining,
                    key=lambda q: _drop_priority(
                        q, jobs, service_critical, critical_tail
                    ),
                )
                dropped.add(i)
                remaining.remove(i)
                continue

            candidates = []
            infeasible_ready = []
            for i in ready:
                job = jobs[i]
                release = float(job.release_sec)
                for pred in predecessors[i]:
                    release = max(
                        release,
                        float(scheduled[pred]["end_sec"])
                        + _edge_lag_sec(jobs[pred], job, plant),
                    )

                latest_finish = float("inf")
                for successor in successors[i]:
                    if successor in scheduled:
                        latest_finish = min(
                            latest_finish,
                            float(scheduled[successor]["start_sec"])
                            - _edge_lag_sec(job, jobs[successor], plant),
                        )

                best_place = None
                for machine in eligible[i]:
                    slot = _find_insertion_slot(
                        machine,
                        i,
                        jobs,
                        machine_rows[machine],
                        shifts[machine],
                        release,
                        latest_finish,
                        durations[(i, machine)],
                        plant,
                    )
                    if slot is None:
                        continue

                    _, shift_index, start, end, incremental_setup = slot
                    emergency_penalty = 0.0
                    if job.compound == "BINVX" and machine == "C":
                        emergency_penalty += float(
                            objective_weights.get(
                                "emergency_assignment", 200_000
                            )
                        ) * job.qty
                    if job.compound_type == "Line Rework" and machine == "B":
                        emergency_penalty += float(
                            objective_weights.get(
                                "emergency_assignment", 200_000
                            )
                        ) * job.qty

                    baseline_spec = baseline.get(job.id, {})
                    machine_change = int(
                        bool(baseline_spec.get("machine"))
                        and baseline_spec.get("machine") != machine
                    )
                    start_deviation = (
                        abs(start - float(baseline_spec["start_sec"]))
                        if "start_sec" in baseline_spec
                        else 0.0
                    )
                    stability_penalty = (
                        float(
                            objective_weights.get(
                                "reschedule_machine", 0.0
                            )
                        )
                        * machine_change
                        + float(
                            objective_weights.get(
                                "reschedule_start_sec", 0.0
                            )
                        )
                        * start_deviation
                    )
                    dynamic_slack = due_for[i] - (end + critical_tail(i))
                    jitter = rng.random() * (
                        120 + 10 * restart / max(1, restarts)
                    )
                    placement_cost = (
                        emergency_penalty
                        + stability_penalty
                        + max(0.0, incremental_setup)
                        * float(objective_weights.get("setup_sec", 0.05))
                    )
                    key = (
                        product_slack.get(job.product, dynamic_slack) + jitter,
                        dynamic_slack,
                        placement_cost,
                        end,
                        machine,
                    )
                    if best_place is None or key < best_place[0]:
                        best_place = (
                            key,
                            machine,
                            shift_index,
                            start,
                            end,
                        )

                if best_place is None:
                    infeasible_ready.append(i)
                else:
                    candidates.append((best_place[0], i, best_place))

            # If a ready service-critical job has no feasible insertion slot now,
            # adding surplus cannot create one. Record that loss immediately rather
            # than filling more capacity with optional work first.
            infeasible_service = [
                i for i in infeasible_ready if i in service_critical
            ]
            if infeasible_service:
                i = min(
                    infeasible_service,
                    key=lambda q: _drop_priority(
                        q, jobs, service_critical, critical_tail
                    ),
                )
                dropped.add(i)
                remaining.remove(i)
                continue

            if not candidates:
                i = min(
                    infeasible_ready or ready,
                    key=lambda q: _drop_priority(
                        q, jobs, service_critical, critical_tail
                    ),
                )
                dropped.add(i)
                remaining.remove(i)
                continue

            _, i, place = _choose_constructive_candidate(
                candidates, service_critical, lookahead
            )
            _, machine, shift_index, start, end = place
            record = {
                "machine": machine,
                "shift_index": shift_index,
                "start_sec": start,
                "end_sec": end,
                "_idx": i,
                "fixed": False,
            }
            scheduled[i] = record
            machine_rows[machine].append(record)
            machine_rows[machine].sort(key=lambda row: row["start_sec"])
            remaining.remove(i)

        rows = []
        total_tardiness = 0.0
        baseline_start_deviation = 0.0
        baseline_machine_changes = 0
        for i, record in scheduled.items():
            job = jobs[i]
            tardiness = (
                max(
                    0.0,
                    record["end_sec"]
                    + job.age_after_sec
                    - (job.due_sec if job.due_sec is not None else due_for[i]),
                )
                if job.due_sec is not None
                else 0.0
            )
            total_tardiness += tardiness

            baseline_spec = baseline.get(job.id, {})
            if "start_sec" in baseline_spec:
                baseline_start_deviation += abs(
                    float(record["start_sec"])
                    - float(baseline_spec["start_sec"])
                )
            if (
                baseline_spec.get("machine")
                and baseline_spec.get("machine") != record["machine"]
            ):
                baseline_machine_changes += 1

            rows.append(
                {
                    "job_id": job.id,
                    "product": job.product,
                    "stage": job.stage_index + 1,
                    "compound": job.compound,
                    "type": job.compound_type,
                    "qty_batches": job.qty,
                    "machine": record["machine"],
                    "shift_index": record["shift_index"],
                    "start_sec": round(record["start_sec"], 3),
                    "end_sec": round(record["end_sec"], 3),
                    "duration_sec": round(
                        record["end_sec"] - record["start_sec"], 3
                    ),
                    "ready_after_age_sec": round(
                        record["end_sec"] + job.age_after_sec, 3
                    ),
                    "due_sec": job.due_sec,
                    "tardiness_sec": round(tardiness, 3),
                    "source": job.source,
                    "fixed": bool(record.get("fixed", False)),
                }
            )

        rows.sort(
            key=lambda row: (
                row["machine"],
                row["start_sec"],
                row["compound"],
            )
        )
        unscheduled = [
            {
                "job_id": jobs[i].id,
                "compound": jobs[i].compound,
                "qty": jobs[i].qty,
                "product": jobs[i].product,
                "reason": "capacity/precedence",
            }
            for i in sorted(dropped)
        ]
        missing_batches = sum(jobs[i].qty for i in dropped)
        mandatory_missing = sum(
            jobs[i].qty for i in dropped if jobs[i].mandatory
        )
        makespan = max(
            (record["end_sec"] for record in scheduled.values()),
            default=0.0,
        )
        setup_total, heavy_adjacencies = _sequence_metrics(
            machine_rows, jobs, plant
        )

        score = (
            float(objective_weights.get("unmet_batch", 10_000_000))
            * missing_batches
            + float(objective_weights.get("tardiness_sec", 20))
            * total_tardiness
            + float(objective_weights.get("makespan_sec", 1)) * makespan
            + float(objective_weights.get("setup_sec", 0.05)) * setup_total
            + float(objective_weights.get("heavy_adjacency", 50_000))
            * heavy_adjacencies
            + float(objective_weights.get("reschedule_start_sec", 0.0))
            * baseline_start_deviation
            + float(objective_weights.get("reschedule_machine", 0.0))
            * baseline_machine_changes
            + (10**15 if fixed_error else 0)
        )
        if score < best_score:
            best_score = score
            best = (
                rows,
                unscheduled,
                missing_batches,
                mandatory_missing,
                total_tardiness,
                makespan,
                setup_total,
                heavy_adjacencies,
                baseline_start_deviation,
                baseline_machine_changes,
                fixed_error,
                sum(1 for i in dropped if i in service_critical),
            )

    if best is None:
        snapshot = budget_snapshot(deadline, started_perf=started_perf)
        snapshot["budget_exhausted"] = budget_exhausted or bool(
            snapshot["deadline_reached"]
        )
        return SolveResult(
            "TIME_LIMIT_NO_INCUMBENT",
            False,
            None,
            None,
            time.time() - started,
            "Search deadline expired before any atomic constructive restart started",
            [],
            [],
            {
                "engine": "hybrid_gap_insertion_v2",
                "restarts": restarts,
                "restarts_started": restarts_started,
                "search_budget": snapshot,
                "warnings": warnings,
            },
        )

    (
        rows,
        unscheduled,
        missing_batches,
        mandatory_missing,
        total_tardiness,
        makespan,
        setup_total,
        heavy_adjacencies,
        baseline_start_deviation,
        baseline_machine_changes,
        fixed_error,
        unscheduled_service_critical_jobs,
    ) = best

    by_machine = {}
    for machine in machines:
        machine_schedule = [
            row for row in rows if row["machine"] == machine
        ]
        processing = sum(row["duration_sec"] for row in machine_schedule)
        available = sum(
            int(shift["end_sec"]) - int(shift["start_sec"])
            for shift in shifts.get(machine, [])
        )
        by_machine[machine] = {
            "jobs": len(machine_schedule),
            "processing_sec": round(processing, 3),
            "available_sec": available,
            "processing_utilization": (
                round(processing / available, 4) if available else 0
            ),
        }

    requested = sum(job.qty for job in jobs)
    success = mandatory_missing == 0 and not fixed_error
    status = "HEURISTIC_FEASIBLE" if success else "HEURISTIC_INFEASIBLE"
    kpis = {
        "engine": "hybrid_gap_insertion_v2",
        "n_jobs": len(jobs),
        "scheduled_jobs": len(rows),
        "unscheduled_jobs": len(unscheduled),
        "requested_batches": requested,
        "unscheduled_batches": missing_batches,
        "mandatory_unscheduled_batches": mandatory_missing,
        "service_level_batches": (
            round((requested - missing_batches) / requested, 5)
            if requested
            else 1.0
        ),
        "service_critical_jobs": len(service_critical),
        "optional_capacity_fill_jobs": len(jobs) - len(service_critical),
        "unscheduled_service_critical_jobs": unscheduled_service_critical_jobs,
        "construction_policy": (
            "service-critical route closure before optional capacity-fill; "
            "surplus may backfill genuine earlier gaps"
        ),
        "total_tardiness_sec": round(total_tardiness, 3),
        "makespan_sec": round(makespan, 3),
        "sequence_setup_sec": round(setup_total, 3),
        "heavy_adjacencies": heavy_adjacencies,
        "baseline_start_deviation_sec": round(
            baseline_start_deviation, 3
        ),
        "baseline_machine_changes": baseline_machine_changes,
        "frozen_jobs": len(fixed),
        "by_machine": by_machine,
        "warnings": warnings,
        "restarts": restarts,
        "restarts_started": restarts_started,
        "search_budget": {
            **budget_snapshot(deadline, started_perf=started_perf),
            "budget_exhausted": budget_exhausted
            or deadline_reached(deadline),
        },
    }
    return SolveResult(
        status,
        success,
        float(best_score),
        None,
        time.time() - started,
        (
            "Gap-insertion multi-start scheduler with service-first surplus "
            "construction, freeze/downtime/stability support; exact optimality "
            "not claimed"
        ),
        rows,
        unscheduled,
        kpis,
    )

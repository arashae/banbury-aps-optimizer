from __future__ import annotations

import random
import time
from typing import Any, Dict, List, Optional, Tuple

from .core import (
    Job,
    SolveResult,
    generate_jobs,
    machine_duration,
    transition_setup,
)
from .preprocess import baseline_job_map, effective_shifts, feasible_machines, frozen_job_specs


def _edge_lag_sec(up: Job, dn: Job, plant: Dict[str, Any]) -> int:
    rules = plant["rules"]
    special = set(rules.get("special_final_120min_compounds", ["GIKUW", "GILUW", "GJKVW"]))
    if up.compound == dn.compound and up.compound in special:
        return int(rules.get("special_final_min_separation_sec", 7200))
    return int(up.age_after_sec)


def _rows_in_shift(rows: List[Dict[str, Any]], shift: Dict[str, int]) -> List[Dict[str, Any]]:
    st, en = float(shift["start_sec"]), float(shift["end_sec"])
    return sorted(
        [r for r in rows if float(r["start_sec"]) >= st - 1e-9 and float(r["end_sec"]) <= en + 1e-9],
        key=lambda r: float(r["start_sec"]),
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
) -> Optional[Tuple[Tuple[float, float, int], int, float, float, int]]:
    """Find the best setup-feasible insertion position on a machine.

    Unlike the v1 append-only scheduler, this can use holes before/among
    already scheduled jobs, which matters for frozen schedules and downtime.
    """
    best = None
    j = jobs[job_idx]
    for si, sh in enumerate(shifts):
        sh_start, sh_end = float(sh["start_sec"]), float(sh["end_sec"])
        rr = _rows_in_shift(machine_rows, sh)
        for pos in range(len(rr) + 1):
            prev = rr[pos - 1] if pos > 0 else None
            nxt = rr[pos] if pos < len(rr) else None
            st = max(sh_start, float(earliest_start))
            setup_before = 0
            if prev is not None:
                pi = int(prev["_idx"])
                setup_before = transition_setup(jobs[pi], j, machine, plant)
                st = max(st, float(prev["end_sec"]) + setup_before)
            en = st + duration
            if en > sh_end + 1e-9 or en > latest_finish + 1e-9:
                continue
            setup_after = 0
            if nxt is not None:
                ni = int(nxt["_idx"])
                setup_after = transition_setup(j, jobs[ni], machine, plant)
                if en + setup_after > float(nxt["start_sec"]) + 1e-9:
                    continue
            incremental_setup = setup_before + setup_after
            if prev is not None and nxt is not None:
                incremental_setup -= transition_setup(jobs[int(prev["_idx"])], jobs[int(nxt["_idx"])], machine, plant)
            key = (en, float(max(0, incremental_setup)), pos)
            cand = (key, si, st, en, incremental_setup)
            if best is None or cand[0] < best[0]:
                best = cand
    return best


def _sequence_metrics(machine_rows: Dict[str, List[Dict[str, Any]]], jobs: List[Job], plant: Dict[str, Any]) -> Tuple[float, int]:
    setup_total = 0.0
    heavy_adj = 0
    avoid = set(plant["rules"].get("avoid_consecutive_on_A", []))
    for machine, rows in machine_rows.items():
        rr = sorted(rows, key=lambda r: float(r["start_sec"]))
        for a, b in zip(rr, rr[1:]):
            ja, jb = jobs[int(a["_idx"])], jobs[int(b["_idx"])]
            setup_total += transition_setup(ja, jb, machine, plant)
            if machine == "A" and ja.compound in avoid and jb.compound in avoid:
                heavy_adj += 1
    return setup_total, heavy_adj


def heuristic_solve(plant: Dict[str, Any], scenario: Dict[str, Any], restarts: int = 80) -> SolveResult:
    """Fast multi-start, precedence-aware gap-insertion scheduler.

    V2 improvements over the original list scheduler:
    - respects hard ``fixed_jobs`` and baseline freeze windows;
    - subtracts planned machine downtime from shifts;
    - inserts jobs into internal gaps instead of only appending at machine tails;
    - adds schedule-stability penalties for machine changes and start-time drift;
    - reports failure when a mandatory job must be dropped.
    """
    t0 = time.time()
    jobs, precedence, _, warnings = generate_jobs(plant, scenario)
    if not jobs:
        return SolveResult("NO_JOBS", True, 0.0, None, 0.0, "No production jobs requested", [], [], {"warnings": warnings})

    jid = {j.id: i for i, j in enumerate(jobs)}
    preds: Dict[int, List[int]] = {i: [] for i in range(len(jobs))}
    succs: Dict[int, List[int]] = {i: [] for i in range(len(jobs))}
    for u_id, d_id in precedence:
        if u_id in jid and d_id in jid:
            u, d = jid[u_id], jid[d_id]
            if u not in preds[d]:
                preds[d].append(u)
                succs[u].append(d)

    machines = list(plant["machines"].keys())
    shifts = {m: effective_shifts(scenario, m) for m in machines}
    elig = {i: feasible_machines(j, plant, scenario) for i, j in enumerate(jobs)}
    durs = {(i, m): machine_duration(jobs[i], m, plant) for i in range(len(jobs)) for m in elig[i]}
    minproc = {i: min((durs[(i, m)] for m in elig[i]), default=10**12) for i in range(len(jobs))}

    memo: Dict[int, float] = {}

    def tail(i: int) -> float:
        if i in memo:
            return memo[i]
        if not succs[i]:
            memo[i] = float(jobs[i].age_after_sec if jobs[i].due_sec is not None else 0)
            return memo[i]
        memo[i] = max(
            (_edge_lag_sec(jobs[i], jobs[d], plant) + minproc[d] + tail(d) for d in succs[i]),
            default=0.0,
        )
        return memo[i]

    for i in range(len(jobs)):
        tail(i)

    default_due = int(scenario.get("default_due_sec", scenario["horizon_sec"]))
    product_due = {k: int(v) for k, v in scenario.get("due_by_product_sec", {}).items()}
    due_for = {
        i: int(jobs[i].due_sec if jobs[i].due_sec is not None else product_due.get(jobs[i].product, default_due))
        for i in range(len(jobs))
    }

    product_indices: Dict[str, List[int]] = {}
    for i, j in enumerate(jobs):
        product_indices.setdefault(j.product, []).append(i)
    product_slack: Dict[str, float] = {}
    for prod, inds in product_indices.items():
        work = sum(minproc[i] for i in inds if minproc[i] < 10**11)
        ages = sum(max((jobs[i].age_after_sec for i in inds if jobs[i].stage_index == st), default=0) for st in {jobs[i].stage_index for i in inds})
        product_slack[prod] = float(min(due_for[i] for i in inds) - work - ages)

    fixed = frozen_job_specs(scenario)
    baseline = baseline_job_map(scenario)
    objw = plant.get("objective_weights", {})
    rng = random.Random(int(scenario.get("heuristic_seed", 1405)))
    restarts = int(scenario.get("heuristic_restarts", restarts))
    lookahead = float(scenario.get("heuristic_lookahead_sec", 3600))

    best = None
    best_score = float("inf")

    for r in range(max(1, restarts)):
        scheduled: Dict[int, Dict[str, Any]] = {}
        machine_rows: Dict[str, List[Dict[str, Any]]] = {m: [] for m in machines}
        dropped = set()
        remaining = set(range(len(jobs)))
        fixed_error = False

        # Seed hard-frozen jobs. They are treated as immutable anchors around which
        # the gap-insertion heuristic schedules the remaining work.
        for job_id, spec in fixed.items():
            if job_id not in jid:
                warnings.append(f"fixed/frozen job id not generated: {job_id}")
                continue
            i = jid[job_id]
            if "machine" not in spec or "start_sec" not in spec:
                warnings.append(f"fixed job {job_id} needs machine and start_sec for heuristic mode")
                continue
            m = str(spec["machine"])
            if m not in elig[i]:
                warnings.append(f"fixed job {job_id} requests infeasible machine {m}")
                fixed_error = True
                continue
            st = float(spec["start_sec"])
            en = st + durs[(i, m)]
            si = next((k for k, sh in enumerate(shifts[m]) if st >= sh["start_sec"] - 1e-9 and en <= sh["end_sec"] + 1e-9), None)
            if si is None:
                warnings.append(f"fixed job {job_id} does not fit an effective shift")
                fixed_error = True
                continue
            rec = {"machine": m, "shift_index": si, "start_sec": st, "end_sec": en, "_idx": i, "fixed": True}
            scheduled[i] = rec
            machine_rows[m].append(rec)
            remaining.discard(i)

        for m in machines:
            machine_rows[m].sort(key=lambda q: q["start_sec"])

        while remaining:
            invalid = [i for i in remaining if any(p in dropped for p in preds[i])]
            for i in invalid:
                dropped.add(i)
                remaining.remove(i)
            if not remaining:
                break

            ready = [i for i in remaining if all(p in scheduled for p in preds[i])]
            if not ready:
                i = min(remaining, key=lambda q: (not jobs[q].mandatory, jobs[q].qty, tail(q)))
                dropped.add(i)
                remaining.remove(i)
                continue

            candidates = []
            infeasible_ready = []
            for i in ready:
                j = jobs[i]
                release = float(j.release_sec)
                for pidx in preds[i]:
                    release = max(release, float(scheduled[pidx]["end_sec"]) + _edge_lag_sec(jobs[pidx], j, plant))

                latest_finish = float("inf")
                for sidx in succs[i]:
                    if sidx in scheduled:
                        latest_finish = min(latest_finish, float(scheduled[sidx]["start_sec"]) - _edge_lag_sec(j, jobs[sidx], plant))

                best_place = None
                for m in elig[i]:
                    slot = _find_insertion_slot(
                        m, i, jobs, machine_rows[m], shifts[m], release, latest_finish, durs[(i, m)], plant
                    )
                    if slot is None:
                        continue
                    _, si, st, en, inc_setup = slot
                    emergency = 0.0
                    if j.compound == "BINVX" and m == "C":
                        emergency += float(objw.get("emergency_assignment", 200000)) * j.qty
                    if j.compound_type == "Line Rework" and m == "B":
                        emergency += float(objw.get("emergency_assignment", 200000)) * j.qty
                    bspec = baseline.get(j.id, {})
                    machine_change = 1 if bspec.get("machine") and bspec.get("machine") != m else 0
                    start_dev = abs(st - float(bspec["start_sec"])) if "start_sec" in bspec else 0.0
                    stability = (
                        float(objw.get("reschedule_machine", 0.0)) * machine_change
                        + float(objw.get("reschedule_start_sec", 0.0)) * start_dev
                    )
                    dyn_slack = due_for[i] - (en + tail(i))
                    jitter = rng.random() * (120 + 10 * r / max(1, restarts))
                    key = (
                        product_slack.get(j.product, dyn_slack) + jitter,
                        dyn_slack,
                        emergency + stability + max(0, inc_setup) * float(objw.get("setup_sec", 0.05)),
                        en,
                        m,
                    )
                    if best_place is None or key < best_place[0]:
                        best_place = (key, m, si, st, en)
                if best_place is None:
                    infeasible_ready.append(i)
                else:
                    candidates.append((best_place[0], i, best_place))

            if not candidates:
                i = min(infeasible_ready or ready, key=lambda q: (not jobs[q].mandatory, jobs[q].qty, tail(q)))
                dropped.add(i)
                remaining.remove(i)
                continue

            min_start = min(c[2][3] for c in candidates)
            near = [c for c in candidates if c[2][3] <= min_start + lookahead]
            near.sort(key=lambda x: x[0])
            _, i, place = near[0]
            _, m, si, st, en = place
            rec = {"machine": m, "shift_index": si, "start_sec": st, "end_sec": en, "_idx": i, "fixed": False}
            scheduled[i] = rec
            machine_rows[m].append(rec)
            machine_rows[m].sort(key=lambda q: q["start_sec"])
            remaining.remove(i)

        rows = []
        total_tard = 0.0
        start_deviation = 0.0
        machine_changes = 0
        for i, rec in scheduled.items():
            j = jobs[i]
            tard = max(0.0, rec["end_sec"] + j.age_after_sec - (j.due_sec or due_for[i])) if j.due_sec is not None else 0.0
            total_tard += tard
            bspec = baseline.get(j.id, {})
            if "start_sec" in bspec:
                start_deviation += abs(float(rec["start_sec"]) - float(bspec["start_sec"]))
            if bspec.get("machine") and bspec.get("machine") != rec["machine"]:
                machine_changes += 1
            rows.append({
                "job_id": j.id,
                "product": j.product,
                "stage": j.stage_index + 1,
                "compound": j.compound,
                "type": j.compound_type,
                "qty_batches": j.qty,
                "machine": rec["machine"],
                "shift_index": rec["shift_index"],
                "start_sec": round(rec["start_sec"], 3),
                "end_sec": round(rec["end_sec"], 3),
                "duration_sec": round(rec["end_sec"] - rec["start_sec"], 3),
                "ready_after_age_sec": round(rec["end_sec"] + j.age_after_sec, 3),
                "due_sec": j.due_sec,
                "tardiness_sec": round(tard, 3),
                "source": j.source,
                "fixed": bool(rec.get("fixed", False)),
            })
        rows.sort(key=lambda q: (q["machine"], q["start_sec"], q["compound"]))
        uns = [
            {"job_id": jobs[i].id, "compound": jobs[i].compound, "qty": jobs[i].qty, "product": jobs[i].product, "reason": "capacity/precedence"}
            for i in sorted(dropped)
        ]
        missing_batches = sum(jobs[i].qty for i in dropped)
        mandatory_missing = sum(jobs[i].qty for i in dropped if jobs[i].mandatory)
        makespan = max((v["end_sec"] for v in scheduled.values()), default=0.0)
        setup_total, heavy_adj = _sequence_metrics(machine_rows, jobs, plant)
        score = (
            float(objw.get("unmet_batch", 10_000_000)) * missing_batches
            + float(objw.get("tardiness_sec", 20)) * total_tard
            + float(objw.get("makespan_sec", 1)) * makespan
            + float(objw.get("setup_sec", 0.05)) * setup_total
            + float(objw.get("heavy_adjacency", 50_000)) * heavy_adj
            + float(objw.get("reschedule_start_sec", 0.0)) * start_deviation
            + float(objw.get("reschedule_machine", 0.0)) * machine_changes
            + (10**15 if fixed_error else 0)
        )
        if score < best_score:
            best_score = score
            best = (rows, uns, missing_batches, mandatory_missing, total_tard, makespan, setup_total, heavy_adj, start_deviation, machine_changes, fixed_error)

    assert best is not None
    rows, uns, missing_batches, mandatory_missing, total_tard, makespan, setup_total, heavy_adj, start_deviation, machine_changes, fixed_error = best

    by_machine = {}
    for m in machines:
        mr = [x for x in rows if x["machine"] == m]
        proc = sum(x["duration_sec"] for x in mr)
        avail = sum(int(sh["end_sec"]) - int(sh["start_sec"]) for sh in shifts.get(m, []))
        by_machine[m] = {
            "jobs": len(mr),
            "processing_sec": round(proc, 3),
            "available_sec": avail,
            "processing_utilization": round(proc / avail, 4) if avail else 0,
        }

    requested = sum(j.qty for j in jobs)
    success = mandatory_missing == 0 and not fixed_error
    status = "HEURISTIC_FEASIBLE" if success else "HEURISTIC_INFEASIBLE"
    kpis = {
        "engine": "hybrid_gap_insertion_v2",
        "n_jobs": len(jobs),
        "scheduled_jobs": len(rows),
        "unscheduled_jobs": len(uns),
        "requested_batches": requested,
        "unscheduled_batches": missing_batches,
        "mandatory_unscheduled_batches": mandatory_missing,
        "service_level_batches": round((requested - missing_batches) / requested, 5) if requested else 1.0,
        "total_tardiness_sec": round(total_tard, 3),
        "makespan_sec": round(makespan, 3),
        "sequence_setup_sec": round(setup_total, 3),
        "heavy_adjacencies": heavy_adj,
        "baseline_start_deviation_sec": round(start_deviation, 3),
        "baseline_machine_changes": machine_changes,
        "frozen_jobs": len(fixed),
        "by_machine": by_machine,
        "warnings": warnings,
        "restarts": restarts,
    }
    return SolveResult(
        status=status,
        success=success,
        objective=float(best_score),
        mip_gap=None,
        solve_seconds=time.time() - t0,
        message="Gap-insertion multi-start scheduler with freeze/downtime/stability support; exact optimality not claimed",
        schedule=rows,
        unscheduled=uns,
        kpis=kpis,
    )
from __future__ import annotations

import time
from typing import Any, Dict, List, Tuple, Optional

import numpy as np

from .core import (
    Job, SolveResult, generate_jobs, eligible_machines, machine_duration,
    transition_setup,
)

def _edge_lag_sec(up: Job, dn: Job, plant: Dict[str, Any]) -> int:
    rules = plant["rules"]
    special = set(rules.get("special_final_120min_compounds", ["GIKUW", "GILUW", "GJKVW"]))
    if up.compound == dn.compound and up.compound in special:
        return int(rules.get("special_final_min_separation_sec", 7200))
    return int(up.age_after_sec)


def _find_append_slot(shifts: List[Dict[str, int]], earliest_start: float, duration: int) -> Optional[Tuple[int, float, float]]:
    for si, sh in enumerate(shifts):
        st = max(float(sh["start_sec"]), float(earliest_start))
        en = st + duration
        if en <= float(sh["end_sec"]) + 1e-9:
            return si, st, en
    return None


def heuristic_solve(plant: Dict[str, Any], scenario: Dict[str, Any], restarts: int = 80) -> SolveResult:
    """Fast multi-start precedence-aware list scheduler.

    It is deliberately append-only on each machine, which makes every produced schedule executable and
    extremely fast. The exact HiGHS MILP remains the preferred engine for small/medium job sets.
    """
    import random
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

    elig = {i: eligible_machines(j.compound, plant, scenario) for i, j in enumerate(jobs)}
    durs = {(i,m): machine_duration(jobs[i], m, plant) for i in range(len(jobs)) for m in elig[i]}
    minproc = {i: min((durs[(i,m)] for m in elig[i]), default=10**12) for i in range(len(jobs))}

    memo: Dict[int, float] = {}
    def tail(i: int) -> float:
        if i in memo:
            return memo[i]
        if not succs[i]:
            memo[i] = float(jobs[i].age_after_sec if jobs[i].due_sec is not None else 0)
            return memo[i]
        v = 0.0
        for d in succs[i]:
            lag = _edge_lag_sec(jobs[i], jobs[d], plant)
            v = max(v, lag + minproc[d] + tail(d))
        memo[i] = v
        return v
    for i in range(len(jobs)):
        tail(i)

    product_due = {k: int(v) for k,v in scenario.get("due_by_product_sec", {}).items()}
    default_due = int(scenario.get("default_due_sec", scenario["horizon_sec"]))
    due_for = {i: int(jobs[i].due_sec if jobs[i].due_sec is not None else product_due.get(jobs[i].product, default_due)) for i in range(len(jobs))}

    product_indices: Dict[str, List[int]] = {}
    for i,j in enumerate(jobs):
        product_indices.setdefault(j.product, []).append(i)
    product_slack: Dict[str, float] = {}
    for prod, inds in product_indices.items():
        stage_groups: Dict[int, List[int]] = {}
        for i in inds:
            stage_groups.setdefault(jobs[i].stage_index, []).append(i)
        total_work = sum(minproc[i] for i in inds)
        stage_ages = 0
        for st, g in stage_groups.items():
            stage_ages += max((jobs[i].age_after_sec for i in g), default=0)
        duep = min(due_for[i] for i in inds)
        product_slack[prod] = float(duep - total_work - stage_ages)

    objw = plant.get("objective_weights", {})
    machines = list(plant["machines"].keys())
    shifts = scenario["shifts"]
    avoid = set(plant["rules"].get("avoid_consecutive_on_A", []))

    best = None
    best_score = float("inf")
    rng = random.Random(int(scenario.get("heuristic_seed", 1405)))
    restarts = int(scenario.get("heuristic_restarts", restarts))

    for r in range(max(1, restarts)):
        machine_tail = {m: (None, 0.0) for m in machines}
        scheduled: Dict[int, Dict[str, Any]] = {}
        dropped = set()
        remaining = set(range(len(jobs)))
        setup_total = 0.0
        heavy_adj = 0

        while remaining:
            invalid = [i for i in remaining if any(p in dropped for p in preds[i])]
            for i in invalid:
                dropped.add(i); remaining.remove(i)
            if not remaining:
                break

            ready = [i for i in remaining if all(p in scheduled for p in preds[i])]
            if not ready:
                i = min(remaining, key=lambda q: jobs[q].qty)
                dropped.add(i); remaining.remove(i)
                continue

            candidates = []
            infeasible_ready = []
            for i in ready:
                j = jobs[i]
                release = float(j.release_sec)
                for pidx in preds[i]:
                    pj = jobs[pidx]
                    release = max(release, scheduled[pidx]["end_sec"] + _edge_lag_sec(pj, j, plant))

                best_place = None
                for m in elig[i]:
                    last_i, last_end = machine_tail[m]
                    setup = transition_setup(jobs[last_i], j, m, plant) if last_i is not None else 0
                    est = max(release, last_end + setup)
                    slot = _find_append_slot(shifts.get(m, []), est, durs[(i,m)])
                    if slot is None:
                        continue
                    si, st, en = slot
                    emergency = 0.0
                    if j.compound == "BINVX" and m == "C":
                        emergency += float(objw.get("emergency_assignment", 200000)) * j.qty
                    if j.compound_type == "Line Rework" and m == "B":
                        emergency += float(objw.get("emergency_assignment", 200000)) * j.qty
                    hpen = float(objw.get("heavy_adjacency", 50000)) if (m == "A" and last_i is not None and jobs[last_i].compound in avoid and j.compound in avoid) else 0.0
                    predicted_ready = en + tail(i)
                    dyn_slack = due_for[i] - predicted_ready
                    jitter = rng.random() * (300 + 30*r/max(1,restarts))
                    key = (product_slack.get(j.product, dyn_slack) + jitter, j.stage_index, dyn_slack, en + emergency/1e6 + hpen/1e5, setup, m)
                    if best_place is None or key < best_place[0]:
                        best_place = (key, m, si, st, en, setup, hpen)
                if best_place is None:
                    infeasible_ready.append(i)
                else:
                    candidates.append((best_place[0], i, best_place))

            if not candidates:
                i = min(infeasible_ready or ready, key=lambda q: (jobs[q].qty, tail(q)))
                dropped.add(i); remaining.remove(i)
                continue

            min_start = min(c[2][3] for c in candidates)
            lookahead = float(scenario.get("heuristic_lookahead_sec", 3600))
            near = [c for c in candidates if c[2][3] <= min_start + lookahead]
            near.sort(key=lambda x: x[0])
            _, i, place = near[0]
            _, m, si, st, en, setup, hpen = place
            scheduled[i] = {"machine": m, "shift_index": si, "start_sec": st, "end_sec": en, "setup_before_sec": setup}
            if hpen > 0:
                heavy_adj += 1
            setup_total += setup
            machine_tail[m] = (i, en)
            remaining.remove(i)

        rows = []
        total_tard = 0.0
        for i, rec in scheduled.items():
            j = jobs[i]
            tard = max(0.0, rec["end_sec"] + (j.age_after_sec if j.due_sec is not None else 0) - (j.due_sec or due_for[i])) if j.due_sec is not None else 0.0
            total_tard += tard
            rows.append({
                "job_id": j.id, "product": j.product, "stage": j.stage_index+1, "compound": j.compound,
                "type": j.compound_type, "qty_batches": j.qty, "machine": rec["machine"], "shift_index": rec["shift_index"],
                "start_sec": round(rec["start_sec"],3), "end_sec": round(rec["end_sec"],3),
                "duration_sec": round(rec["end_sec"]-rec["start_sec"],3),
                "ready_after_age_sec": round(rec["end_sec"]+j.age_after_sec,3), "due_sec": j.due_sec,
                "tardiness_sec": round(tard,3), "source": j.source,
            })
        rows.sort(key=lambda q: (q["machine"], q["start_sec"], q["compound"]))
        uns = [{"job_id": jobs[i].id, "compound": jobs[i].compound, "qty": jobs[i].qty, "product": jobs[i].product, "reason": "capacity/precedence"} for i in sorted(dropped)]
        missing_batches = sum(jobs[i].qty for i in dropped)
        makespan = max((v["end_sec"] for v in scheduled.values()), default=0.0)
        score = (
            float(objw.get("unmet_batch", 10_000_000))*missing_batches +
            float(objw.get("tardiness_sec",20))*total_tard +
            float(objw.get("makespan_sec",1))*makespan +
            float(objw.get("setup_sec",0.05))*setup_total +
            float(objw.get("heavy_adjacency",50000))*heavy_adj
        )
        if score < best_score:
            best_score = score
            best = (rows, uns, missing_batches, total_tard, makespan, setup_total, heavy_adj)

    rows, uns, missing_batches, total_tard, makespan, setup_total, heavy_adj = best
    by_machine = {}
    for m in machines:
        mr = [x for x in rows if x["machine"] == m]
        proc = sum(x["duration_sec"] for x in mr)
        avail = sum(int(sh["end_sec"])-int(sh["start_sec"]) for sh in shifts.get(m,[]))
        by_machine[m] = {"jobs":len(mr),"processing_sec":round(proc,3),"available_sec":avail,"processing_utilization":round(proc/avail,4) if avail else 0}
    requested = sum(j.qty for j in jobs)
    kpis = {
        "engine":"hybrid_heuristic", "n_jobs":len(jobs), "scheduled_jobs":len(rows), "unscheduled_jobs":len(uns),
        "requested_batches":requested, "unscheduled_batches":missing_batches,
        "service_level_batches":round((requested-missing_batches)/requested,5) if requested else 1.0,
        "total_tardiness_sec":round(total_tard,3), "makespan_sec":round(makespan,3),
        "sequence_setup_sec":round(setup_total,3), "heavy_adjacencies":heavy_adj,
        "by_machine":by_machine, "warnings":warnings,
        "restarts":restarts,
    }
    return SolveResult(
        status="HEURISTIC_FEASIBLE", success=True, objective=float(best_score), mip_gap=None,
        solve_seconds=time.time()-t0, message="Fast multi-start feasible scheduler; exact optimality not claimed",
        schedule=rows, unscheduled=uns, kpis=kpis,
    )

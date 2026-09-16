from __future__ import annotations

import time
from typing import Any, Dict, List, Set, Tuple

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import coo_matrix

from .core import Job, SolveResult, generate_jobs, machine_duration, transition_setup
from .preprocess import effective_shifts, feasible_machines, normalized_scenario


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

    def var(self, name: str, lb: float = 0, ub: float = np.inf, integer: bool = False, obj: float = 0) -> int:
        idx = len(self.names)
        self.names.append(name)
        self.lb.append(lb)
        self.ub.append(ub)
        self.integrality.append(1 if integer else 0)
        self.c.append(obj)
        return idx

    def add(self, coefs: Dict[int, float], lb: float = -np.inf, ub: float = np.inf):
        r = len(self.clb)
        for k, v in coefs.items():
            if abs(v) > 0:
                self.rows.append(r)
                self.cols.append(k)
                self.vals.append(float(v))
        self.clb.append(lb)
        self.cub.append(ub)

    def eq(self, coefs: Dict[int, float], rhs: float):
        self.add(coefs, rhs, rhs)

    def le(self, coefs: Dict[int, float], rhs: float):
        self.add(coefs, -np.inf, rhs)

    def ge(self, coefs: Dict[int, float], rhs: float):
        self.add(coefs, rhs, np.inf)

    def matrices(self):
        A = coo_matrix((self.vals, (self.rows, self.cols)), shape=(len(self.clb), len(self.names))).tocsr()
        return (
            np.array(self.c, dtype=float),
            np.array(self.integrality, dtype=np.int8),
            Bounds(np.array(self.lb, dtype=float), np.array(self.ub, dtype=float)),
            LinearConstraint(A, np.array(self.clb, dtype=float), np.array(self.cub, dtype=float)),
        )


def _precedence_reachability(
    jobs: List[Job], precedence: List[Tuple[str, str]]
) -> Set[Tuple[int, int]]:
    """Transitive precedence closure used only to remove impossible sequence arcs."""
    jid = {j.id: i for i, j in enumerate(jobs)}
    succ: Dict[int, List[int]] = {i: [] for i in range(len(jobs))}
    for a, b in precedence:
        if a in jid and b in jid:
            succ[jid[a]].append(jid[b])
    reach: Set[Tuple[int, int]] = set()
    for src in range(len(jobs)):
        stack = list(succ[src])
        seen = set()
        while stack:
            v = stack.pop()
            if v in seen:
                continue
            seen.add(v)
            reach.add((src, v))
            stack.extend(succ[v])
    return reach


def solve(plant: Dict[str, Any], scenario: Dict[str, Any]) -> SolveResult:
    t0 = time.time()
    scenario = normalized_scenario(scenario)
    jobs, precedence, _, gen_warnings = generate_jobs(plant, scenario)
    if not jobs:
        return SolveResult("NO_JOBS", True, 0.0, 0.0, 0.0, "No production jobs requested", [], [], {"warnings": gen_warnings})

    H = int(scenario["horizon_sec"])
    rules = plant["rules"]
    objw = plant.get("objective_weights", {})
    b = MILPBuilder()

    jid = {j.id: k for k, j in enumerate(jobs)}
    machines = list(plant["machines"].keys())
    # Lot sizing above intentionally sees nominal shifts. The optimization
    # capacity below uses downtime-subtracted windows, preserving job IDs across
    # replans while still respecting maintenance/breakdowns.
    shifts = {m: effective_shifts(scenario, m) for m in machines}

    p: Dict[int, int] = {}
    s: Dict[int, int] = {}
    e: Dict[int, int] = {}
    tard: Dict[int, int] = {}
    x: Dict[Tuple[int, str], int] = {}
    z: Dict[Tuple[int, str, int], int] = {}
    elig: Dict[int, List[str]] = {}
    duration: Dict[Tuple[int, str], int] = {}
    assignment_options_before = 0
    assignment_options_after = 0
    shift_options_pruned = 0

    for jidx, j in enumerate(jobs):
        unmet_pen = float(objw.get("unmet_batch", 10_000_000)) * j.qty
        p[jidx] = b.var(f"present[{j.id}]", 1 if j.mandatory else 0, 1, integer=True)
        miss = b.var(f"miss[{j.id}]", 0, 0 if j.mandatory else 1, integer=True, obj=unmet_pen)
        b.eq({p[jidx]: 1, miss: 1}, 1)
        s[jidx] = b.var(f"start[{j.id}]", 0, H)
        e[jidx] = b.var(f"end[{j.id}]", 0, H)
        tard[jidx] = b.var(f"tard[{j.id}]", 0, H, obj=float(objw.get("tardiness_sec", 20.0)))

        raw_machines = feasible_machines(j, plant, scenario)
        assignment_options_before += len(raw_machines)
        machine_options: List[Tuple[str, int, List[Tuple[int, Dict[str, int]]]]] = []
        for m in raw_machines:
            dur = machine_duration(j, m, plant)
            fit_shifts: List[Tuple[int, Dict[str, int]]] = []
            for si, sh in enumerate(shifts.get(m, [])):
                st, en = int(sh["start_sec"]), int(sh["end_sec"])
                if max(st, int(j.release_sec)) + dur <= en:
                    fit_shifts.append((si, sh))
                else:
                    shift_options_pruned += 1
            if fit_shifts:
                machine_options.append((m, dur, fit_shifts))

        elig[jidx] = [m for m, _, _ in machine_options]
        assignment_options_after += len(elig[jidx])
        if not elig[jidx]:
            if j.mandatory:
                raise ValueError(f"Mandatory job {j.id}/{j.compound} has no calendar-feasible machine")
            b.eq({p[jidx]: 1}, 0)
            continue

        b.le({s[jidx]: 1, p[jidx]: -H}, 0)
        b.le({e[jidx]: 1, p[jidx]: -H}, 0)
        if j.release_sec > 0:
            b.ge({s[jidx]: 1, p[jidx]: -j.release_sec}, 0)

        assign_sum: Dict[int, float] = {p[jidx]: -1}
        for m, dur, fit_shifts in machine_options:
            pref_pen = 0.0
            if j.compound == "BINVX" and m == "C":
                pref_pen += float(objw.get("emergency_assignment", 200_000)) * j.qty
            if j.compound_type == "Line Rework" and m == "B":
                pref_pen += float(objw.get("emergency_assignment", 200_000)) * j.qty
            x[(jidx, m)] = b.var(f"assign[{j.id},{m}]", 0, 1, integer=True, obj=pref_pen)
            assign_sum[x[(jidx, m)]] = 1
            duration[(jidx, m)] = dur

            shift_sum = {x[(jidx, m)]: -1}
            for si, sh in fit_shifts:
                zz = b.var(f"shift[{j.id},{m},{si}]", 0, 1, integer=True)
                z[(jidx, m, si)] = zz
                shift_sum[zz] = 1
                st = int(sh["start_sec"])
                en = int(sh["end_sec"])
                M = H + max(dur, 1)
                b.ge({s[jidx]: 1, zz: -M}, st - M)
                b.le({e[jidx]: 1, zz: M}, en + M)
            b.eq(shift_sum, 0)
        b.eq(assign_sum, 0)

        co = {e[jidx]: 1, s[jidx]: -1}
        for m in elig[jidx]:
            co[x[(jidx, m)]] = -duration[(jidx, m)]
        b.eq(co, 0)

        if j.due_sec is not None:
            due = int(j.due_sec)
            ready_age = int(j.age_after_sec)
            M = H + ready_age + 1
            b.ge({tard[jidx]: 1, e[jidx]: -1, p[jidx]: -M}, ready_age - due - M)
        else:
            b.eq({tard[jidx]: 1}, 0)

    cmax = b.var("makespan", 0, H, obj=float(objw.get("makespan_sec", 1.0)))
    for jidx in range(len(jobs)):
        b.ge({cmax: 1, e[jidx]: -1}, 0)

    reach = _precedence_reachability(jobs, precedence)
    arc: Dict[Tuple[str, int, int], int] = {}
    src: Dict[Tuple[str, int], int] = {}
    snk: Dict[Tuple[str, int], int] = {}
    use: Dict[str, int] = {}
    arc_pruned_by_precedence = 0
    avoid = set(rules.get("avoid_consecutive_on_A", []))

    for m in machines:
        candidates = [jidx for jidx in range(len(jobs)) if (jidx, m) in x]
        if not candidates:
            continue
        use[m] = b.var(f"use[{m}]", 0, 1, integer=True)
        src_sum = {use[m]: -1}
        snk_sum = {use[m]: -1}
        for jidx in candidates:
            src[(m, jidx)] = b.var(f"src[{m},{jobs[jidx].id}]", 0, 1, integer=True)
            snk[(m, jidx)] = b.var(f"snk[{m},{jobs[jidx].id}]", 0, 1, integer=True)
            src_sum[src[(m, jidx)]] = 1
            snk_sum[snk[(m, jidx)]] = 1
        b.eq(src_sum, 0)
        b.eq(snk_sum, 0)
        b.le({use[m]: 1, **{x[(jidx, m)]: -1 for jidx in candidates}}, 0)
        b.le({x[(jidx, m)]: 1 for jidx in candidates} | {use[m]: -len(candidates)}, 0)

        incoming: Dict[int, Dict[int, float]] = {
            jidx: {src[(m, jidx)]: 1, x[(jidx, m)]: -1} for jidx in candidates
        }
        outgoing: Dict[int, Dict[int, float]] = {
            jidx: {snk[(m, jidx)]: 1, x[(jidx, m)]: -1} for jidx in candidates
        }

        for i in candidates:
            for j in candidates:
                if i == j:
                    continue
                if (j, i) in reach:
                    arc_pruned_by_precedence += 1
                    continue
                setup = transition_setup(jobs[i], jobs[j], m, plant)
                arc_obj = float(objw.get("setup_sec", 0.05)) * setup
                if m == "A" and jobs[i].compound in avoid and jobs[j].compound in avoid:
                    arc_obj += float(objw.get("heavy_adjacency", 50_000))
                a = b.var(f"arc[{m},{jobs[i].id}->{jobs[j].id}]", 0, 1, integer=True, obj=arc_obj)
                arc[(m, i, j)] = a
                incoming[j][a] = 1
                outgoing[i][a] = 1
                b.le({a: 1, x[(i, m)]: -1}, 0)
                b.le({a: 1, x[(j, m)]: -1}, 0)
                M = H + setup + max(duration[(i, m)], 1)
                b.ge({s[j]: 1, e[i]: -1, a: -M}, setup - M)

        for jidx in candidates:
            b.eq(incoming[jidx], 0)
            b.eq(outgoing[jidx], 0)

    sep_special = set(rules.get("special_final_120min_compounds", ["GIKUW", "GILUW", "GJKVW"]))
    sep_sec = int(rules.get("special_final_min_separation_sec", 7200))
    prec_seen = set()
    for up_id, dn_id in precedence:
        if up_id not in jid or dn_id not in jid:
            continue
        u, d = jid[up_id], jid[dn_id]
        if (u, d) in prec_seen:
            continue
        prec_seen.add((u, d))
        upj, dnj = jobs[u], jobs[d]
        b.le({p[d]: 1, p[u]: -1}, 0)
        if upj.compound == dnj.compound and upj.compound in sep_special:
            age = 0
            extra = sep_sec
        else:
            age = int(upj.age_after_sec)
            extra = 0
        M = H + age + extra + 1
        b.ge({s[d]: 1, e[u]: -1, p[d]: -M}, age + extra - M)

    fixed = scenario.get("fixed_jobs", {})
    for job_id, spec in fixed.items():
        if job_id not in jid:
            gen_warnings.append(f"fixed_jobs refers to unknown generated job id {job_id}")
            continue
        jj = jid[job_id]
        b.eq({p[jj]: 1}, 1)
        if "start_sec" in spec:
            b.eq({s[jj]: 1}, int(spec["start_sec"]))
        if "machine" in spec:
            mm = spec["machine"]
            if (jj, mm) not in x:
                raise ValueError(f"Fixed job {job_id} requests ineligible/calendar-infeasible machine {mm}")
            b.eq({x[(jj, mm)]: 1}, 1)

    c, integrality, bounds, constraints = b.matrices()
    options = {
        "time_limit": float(scenario.get("solver_time_limit_sec", 120)),
        "mip_rel_gap": float(scenario.get("mip_rel_gap", 0.02)),
        "presolve": True,
        "disp": bool(scenario.get("solver_log", False)),
    }
    res = milp(c=c, integrality=integrality, bounds=bounds, constraints=constraints, options=options)
    elapsed = time.time() - t0

    if res.x is None:
        status_map = {0: "OPTIMAL", 1: "LIMIT_REACHED", 2: "INFEASIBLE", 3: "UNBOUNDED", 4: "ERROR"}
        return SolveResult(
            status=status_map.get(int(res.status), f"STATUS_{res.status}"),
            success=False,
            objective=None,
            mip_gap=None,
            solve_seconds=elapsed,
            message=str(res.message),
            schedule=[],
            unscheduled=[],
            kpis={
                "warnings": gen_warnings,
                "n_jobs": len(jobs),
                "model_size": {"variables": len(b.names), "constraints": len(b.clb), "nonzeros": len(b.vals)},
                "preprocessing": {
                    "assignment_options_before": assignment_options_before,
                    "assignment_options_after": assignment_options_after,
                    "shift_options_pruned": shift_options_pruned,
                    "sequence_arcs_pruned_by_precedence": arc_pruned_by_precedence,
                },
            },
        )

    sol = res.x
    schedule: List[Dict[str, Any]] = []
    unscheduled: List[Dict[str, Any]] = []
    for jidx, j in enumerate(jobs):
        present = sol[p[jidx]] > 0.5
        if not present:
            unscheduled.append({"job_id": j.id, "compound": j.compound, "qty": j.qty, "product": j.product, "reason": "capacity/objective"})
            continue
        mm = next((m for m in elig[jidx] if sol[x[(jidx, m)]] > 0.5), None)
        st = float(sol[s[jidx]])
        en = float(sol[e[jidx]])
        shift_idx = None
        if mm is not None:
            shift_idx = next(
                (si for si, _ in enumerate(shifts.get(mm, [])) if (jidx, mm, si) in z and sol[z[(jidx, mm, si)]] > 0.5),
                None,
            )
        schedule.append({
            "job_id": j.id,
            "product": j.product,
            "stage": j.stage_index + 1,
            "compound": j.compound,
            "type": j.compound_type,
            "qty_batches": j.qty,
            "machine": mm,
            "shift_index": shift_idx,
            "start_sec": round(st, 3),
            "end_sec": round(en, 3),
            "duration_sec": round(en - st, 3),
            "ready_after_age_sec": round(en + j.age_after_sec, 3),
            "due_sec": j.due_sec,
            "tardiness_sec": round(float(sol[tard[jidx]]), 3),
            "source": j.source,
            "fixed": j.id in fixed,
        })
    schedule.sort(key=lambda r: (r["machine"] or "Z", r["start_sec"], r["compound"]))

    by_machine: Dict[str, Dict[str, float]] = {}
    for m in machines:
        rows = [r for r in schedule if r["machine"] == m]
        proc = sum(r["duration_sec"] for r in rows)
        available = sum(max(0, int(sh["end_sec"]) - int(sh["start_sec"])) for sh in shifts.get(m, []))
        by_machine[m] = {
            "jobs": len(rows),
            "processing_sec": round(proc, 3),
            "available_sec": available,
            "processing_utilization": round(proc / available, 4) if available else 0,
        }

    total_requested = sum(j.qty for j in jobs)
    total_unscheduled = sum(r["qty"] for r in unscheduled)
    total_tard = sum(r["tardiness_sec"] for r in schedule)
    max_end = max((r["end_sec"] for r in schedule), default=0)
    mip_gap = getattr(res, "mip_gap", None)
    mip_gap = float(mip_gap) if mip_gap is not None and np.isfinite(mip_gap) else None
    status_map = {0: "OPTIMAL", 1: "LIMIT_REACHED", 2: "INFEASIBLE", 3: "UNBOUNDED", 4: "ERROR"}
    status = status_map.get(int(res.status), f"STATUS_{res.status}")

    kpis = {
        "n_jobs": len(jobs),
        "scheduled_jobs": len(schedule),
        "unscheduled_jobs": len(unscheduled),
        "requested_batches": total_requested,
        "unscheduled_batches": total_unscheduled,
        "service_level_batches": round((total_requested - total_unscheduled) / total_requested, 5) if total_requested else 1.0,
        "total_tardiness_sec": round(total_tard, 3),
        "makespan_sec": round(max_end, 3),
        "by_machine": by_machine,
        "warnings": gen_warnings,
        "model_size": {"variables": len(b.names), "constraints": len(b.clb), "nonzeros": len(b.vals), "sequence_arcs": len(arc)},
        "preprocessing": {
            "assignment_options_before": assignment_options_before,
            "assignment_options_after": assignment_options_after,
            "shift_options_pruned": shift_options_pruned,
            "sequence_arcs_pruned_by_precedence": arc_pruned_by_precedence,
        },
    }
    return SolveResult(
        status=status,
        success=res.x is not None,
        objective=float(res.fun) if res.fun is not None else None,
        mip_gap=mip_gap,
        solve_seconds=elapsed,
        message=str(res.message),
        schedule=schedule,
        unscheduled=unscheduled,
        kpis=kpis,
    )

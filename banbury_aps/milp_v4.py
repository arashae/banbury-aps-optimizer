from __future__ import annotations

import time
from typing import Any, Dict, List, Tuple

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import coo_matrix

from .core import Job, SolveResult, generate_jobs, machine_duration, transition_setup
from .preprocess import feasible_machines
from .time_bounds import precedence_lag, propagate_precedence_bounds


class Builder:
    def __init__(self):
        self.names = []
        self.lb = []
        self.ub = []
        self.integer = []
        self.c = []
        self.rows = []
        self.cols = []
        self.vals = []
        self.clb = []
        self.cub = []

    def var(self, name, lb=0, ub=np.inf, integer=False, obj=0):
        i = len(self.names)
        self.names.append(name)
        self.lb.append(lb)
        self.ub.append(ub)
        self.integer.append(1 if integer else 0)
        self.c.append(obj)
        return i

    def add(self, co, lb=-np.inf, ub=np.inf):
        r = len(self.clb)
        for k, v in co.items():
            if abs(v) > 0:
                self.rows.append(r)
                self.cols.append(k)
                self.vals.append(float(v))
        self.clb.append(lb)
        self.cub.append(ub)

    def eq(self, co, rhs):
        self.add(co, rhs, rhs)

    def le(self, co, rhs):
        self.add(co, -np.inf, rhs)

    def ge(self, co, rhs):
        self.add(co, rhs, np.inf)

    def build(self):
        A = coo_matrix(
            (self.vals, (self.rows, self.cols)),
            shape=(len(self.clb), len(self.names)),
        ).tocsr()
        return (
            np.asarray(self.c, float),
            np.asarray(self.integer, np.int8),
            Bounds(np.asarray(self.lb, float), np.asarray(self.ub, float)),
            LinearConstraint(A, np.asarray(self.clb, float), np.asarray(self.cub, float)),
        )


def _reach(n: int, precedence: List[Tuple[str, str]], jid: Dict[str, int]):
    succ = {i: [] for i in range(n)}
    for u, d in precedence:
        if u in jid and d in jid:
            succ[jid[u]].append(jid[d])
    cache = {}
    visiting = set()

    def dfs(i):
        if i in cache:
            return cache[i]
        if i in visiting:
            raise ValueError("Cycle in technology precedence graph")
        visiting.add(i)
        out = set()
        for d in succ[i]:
            out.add(d)
            out.update(dfs(d))
        visiting.remove(i)
        cache[i] = out
        return out

    for i in range(n):
        dfs(i)
    return cache


def _windows_v4(jobs, precedence, plant, scenario, fixed):
    shifts = scenario["shifts"]
    raw = {}
    duration = {}
    initial_lb = {}
    initial_ub = {}
    min_duration = {}
    stats = {
        "pruned_machine_no_window": 0,
        "pruned_shift_no_fit": 0,
        "pruned_shift_precedence_bounds": 0,
        "pruned_machine_precedence_bounds": 0,
    }

    for i, job in enumerate(jobs):
        spec = fixed.get(job.id, {})
        fixed_machine = str(spec["machine"]) if "machine" in spec else None
        fixed_start = float(spec["start_sec"]) if "start_sec" in spec else None
        machines = feasible_machines(job, plant, scenario)
        if fixed_machine is not None:
            machines = [m for m in machines if m == fixed_machine]

        raw[i] = {}
        all_lo = []
        all_hi = []
        durs = []
        for machine in machines:
            d = machine_duration(job, machine, plant)
            duration[i, machine] = d
            options = []
            for si, sh in enumerate(shifts.get(machine, [])):
                lo = max(float(sh["start_sec"]), float(job.release_sec))
                hi = float(sh["end_sec"]) - d
                if lo > hi + 1e-9:
                    stats["pruned_shift_no_fit"] += 1
                    continue
                if fixed_start is not None and not (lo - 1e-9 <= fixed_start <= hi + 1e-9):
                    continue
                if fixed_start is not None:
                    lo = fixed_start
                    hi = fixed_start
                options.append((si, lo, hi))
                all_lo.append(lo)
                all_hi.append(hi)
                durs.append(float(d))
            if options:
                raw[i][machine] = options
            else:
                stats["pruned_machine_no_window"] += 1

        initial_lb[i] = min(all_lo) if all_lo else 0.0
        initial_ub[i] = max(all_hi) if all_hi else 0.0
        min_duration[i] = min(durs) if durs else 0.0

    glb, gub, must_present, bound_stats = propagate_precedence_bounds(
        jobs,
        precedence,
        plant,
        fixed,
        initial_lb,
        initial_ub,
        min_duration,
        hard_due_dates=bool(scenario.get("hard_due_dates", False)),
    )
    stats.update(bound_stats)

    elig = {}
    opts = {}
    opt_bounds = {}
    es = {}
    ee = {}
    ls = {}
    le = {}
    start_ub = {}
    end_ub = {}

    for i, job in enumerate(jobs):
        kept_machines = []
        for machine, options in raw[i].items():
            clipped = []
            d = duration[i, machine]
            for si, lo, hi in options:
                clipped_lo = max(float(lo), float(glb[i]))
                clipped_hi = min(float(hi), float(gub[i]))
                if clipped_lo > clipped_hi + 1e-9:
                    stats["pruned_shift_precedence_bounds"] += 1
                    continue
                clipped.append((si, clipped_lo, clipped_hi))
                opt_bounds[i, machine, si] = (clipped_lo, clipped_hi)
            if not clipped:
                stats["pruned_machine_precedence_bounds"] += 1
                continue
            kept_machines.append(machine)
            opts[i, machine] = [si for si, _, _ in clipped]
            es[i, machine] = min(lo for _, lo, _ in clipped)
            ee[i, machine] = es[i, machine] + d
            ls[i, machine] = max(hi for _, _, hi in clipped)
            le[i, machine] = ls[i, machine] + d
        elig[i] = kept_machines
        start_ub[i] = max((ls[i, m] for m in kept_machines), default=0.0)
        end_ub[i] = max((le[i, m] for m in kept_machines), default=0.0)

    stats["feasible_assignments"] = sum(map(len, elig.values()))
    stats["feasible_shift_choices"] = sum(map(len, opts.values()))
    stats["propagated_start_lb_positive"] = sum(1 for v in glb.values() if v > 1e-9)
    stats["propagated_start_ub_tightened"] = sum(
        1 for i in range(len(jobs)) if gub[i] < initial_ub[i] - 1e-9
    )
    return (
        elig,
        duration,
        opts,
        opt_bounds,
        es,
        ee,
        ls,
        le,
        start_ub,
        end_ub,
        glb,
        gub,
        must_present,
        stats,
    )


def solve(plant: Dict[str, Any], scenario: Dict[str, Any]) -> SolveResult:
    t0 = time.time()
    jobs, precedence, _, warnings = generate_jobs(plant, scenario)
    if not jobs:
        return SolveResult(
            "NO_JOBS", True, 0, 0, 0, "No production jobs requested", [], [], {"warnings": warnings}
        )

    H = int(scenario["horizon_sec"])
    rules = plant["rules"]
    w = plant.get("objective_weights", {})
    shifts = scenario["shifts"]
    jid = {j.id: i for i, j in enumerate(jobs)}
    machines = list(plant["machines"])
    fixed = {str(k): dict(v) for k, v in scenario.get("fixed_jobs", {}).items()}
    reach = _reach(len(jobs), precedence, jid)

    (
        elig,
        dur,
        opts,
        opt_bounds,
        es,
        ee,
        ls,
        le,
        sub,
        eub,
        glb,
        gub,
        must_present,
        prep,
    ) = _windows_v4(jobs, precedence, plant, scenario, fixed)

    for i, job in enumerate(jobs):
        if not elig[i] and (job.mandatory or must_present[i]):
            raise ValueError(
                f"Required job {job.id}/{job.compound} has no feasible machine-window after precedence propagation"
            )
        if job.id in fixed and not elig[i]:
            raise ValueError(f"Fixed job {job.id} has no feasible requested window")

    b = Builder()
    p = {}
    s = {}
    e = {}
    tard = {}
    x = {}
    z = {}

    for i, job in enumerate(jobs):
        forced = bool(job.mandatory or must_present[i])
        p[i] = b.var(f"present[{job.id}]", 1 if forced else 0, 1)
        miss = b.var(
            f"miss[{job.id}]",
            0,
            0 if forced else 1,
            obj=float(w.get("unmet_batch", 1e7)) * job.qty,
        )
        b.eq({p[i]: 1, miss: 1}, 1)
        s[i] = b.var(f"start[{job.id}]", 0, sub[i])
        e[i] = b.var(f"end[{job.id}]", 0, eub[i])
        tard[i] = b.var(
            f"tard[{job.id}]", 0, H, obj=float(w.get("tardiness_sec", 20))
        )

        if not elig[i]:
            b.eq({p[i]: 1}, 0)
            b.eq({s[i]: 1}, 0)
            b.eq({e[i]: 1}, 0)
            b.eq({tard[i]: 1}, 0)
            continue

        if glb[i] > 0:
            b.ge({s[i]: 1, p[i]: -float(glb[i])}, 0)
        b.le({s[i]: 1, p[i]: -sub[i]}, 0)
        b.le({e[i]: 1, p[i]: -eub[i]}, 0)

        assignment_sum = {p[i]: -1}
        duration_eq = {e[i]: 1, s[i]: -1}
        for machine in elig[i]:
            penalty = 0.0
            if job.compound == "BINVX" and machine == "C":
                penalty += float(w.get("emergency_assignment", 2e5)) * job.qty
            if job.compound_type == "Line Rework" and machine == "B":
                penalty += float(w.get("emergency_assignment", 2e5)) * job.qty

            x[i, machine] = b.var(
                f"assign[{job.id},{machine}]", 0, 1, obj=penalty
            )
            assignment_sum[x[i, machine]] = 1
            duration_eq[x[i, machine]] = -dur[i, machine]
            shift_sum = {x[i, machine]: -1}

            for si in opts[i, machine]:
                lo, hi = opt_bounds[i, machine, si]
                zz = b.var(f"shift[{job.id},{machine},{si}]", 0, 1, integer=True)
                z[i, machine, si] = zz
                shift_sum[zz] = 1

                b.ge({s[i]: 1, zz: -float(lo)}, 0)
                relax = max(0.0, sub[i] - float(hi))
                b.le({s[i]: 1, zz: relax}, float(hi) + relax)

            b.eq(shift_sum, 0)

        b.eq(assignment_sum, 0)
        b.eq(duration_eq, 0)

        if job.due_sec is not None:
            M = max(1.0, eub[i] + job.age_after_sec)
            b.ge(
                {tard[i]: 1, e[i]: -1, p[i]: -M},
                job.age_after_sec - float(job.due_sec) - M,
            )
        else:
            b.eq({tard[i]: 1}, 0)

        # A hard due date is a feasibility rule.  Time-window pruning based on
        # minimum duration is not enough when machines have different durations.
        if bool(scenario.get("hard_due_dates", False)) and job.due_sec is not None:
            due_finish = float(job.due_sec) - float(job.age_after_sec)
            M = max(1.0, float(H) + max(0.0, -due_finish))
            b.le({e[i]: 1, p[i]: M}, due_finish + M)

    cmax = b.var("makespan", 0, H, obj=float(w.get("makespan_sec", 1)))
    for i in range(len(jobs)):
        b.ge({cmax: 1, e[i]: -1}, 0)

    avoid = set(rules.get("avoid_consecutive_on_A", []))
    src = {}
    snk = {}
    use = {}
    naive = kept = pprec = ptime = pfixed = 0

    for machine in machines:
        cand = [i for i in range(len(jobs)) if (i, machine) in x]
        naive += len(cand) * max(0, len(cand) - 1)
        if not cand:
            continue

        use[machine] = b.var(f"use[{machine}]", 0, 1)
        source_sum = {use[machine]: -1}
        sink_sum = {use[machine]: -1}
        for i in cand:
            src[machine, i] = b.var(f"src[{machine},{jobs[i].id}]", 0, 1)
            snk[machine, i] = b.var(f"snk[{machine},{jobs[i].id}]", 0, 1)
            source_sum[src[machine, i]] = 1
            sink_sum[snk[machine, i]] = 1
        b.eq(source_sum, 0)
        b.eq(sink_sum, 0)
        b.le({use[machine]: 1, **{x[i, machine]: -1 for i in cand}}, 0)
        b.le({**{x[i, machine]: 1 for i in cand}, use[machine]: -len(cand)}, 0)

        incoming = {
            i: {src[machine, i]: 1, x[i, machine]: -1} for i in cand
        }
        outgoing = {
            i: {snk[machine, i]: 1, x[i, machine]: -1} for i in cand
        }

        for i in cand:
            for j in cand:
                if i == j:
                    continue
                if i in reach.get(j, set()):
                    pprec += 1
                    continue

                fi = fixed.get(jobs[i].id, {})
                fj = fixed.get(jobs[j].id, {})
                if (
                    fi.get("machine") == machine
                    and fj.get("machine") == machine
                    and "start_sec" in fi
                    and "start_sec" in fj
                    and float(fi["start_sec"]) >= float(fj["start_sec"])
                ):
                    pfixed += 1
                    continue

                setup = transition_setup(jobs[i], jobs[j], machine, plant)
                if ee[i, machine] + setup > ls[j, machine] + 1e-9:
                    ptime += 1
                    continue

                objective = float(w.get("setup_sec", 0.05)) * setup
                if (
                    machine == "A"
                    and jobs[i].compound in avoid
                    and jobs[j].compound in avoid
                ):
                    objective += float(w.get("heavy_adjacency", 50000))

                arc = b.var(
                    f"arc[{machine},{jobs[i].id}->{jobs[j].id}]",
                    0,
                    1,
                    integer=True,
                    obj=objective,
                )
                kept += 1
                incoming[j][arc] = 1
                outgoing[i][arc] = 1
                b.le({arc: 1, x[i, machine]: -1}, 0)
                b.le({arc: 1, x[j, machine]: -1}, 0)
                M = max(1.0, eub[i] + setup)
                b.ge({s[j]: 1, e[i]: -1, arc: -M}, setup - M)

        for i in cand:
            b.eq(incoming[i], 0)
            b.eq(outgoing[i], 0)

    seen = set()
    for up_id, down_id in precedence:
        if up_id not in jid or down_id not in jid:
            continue
        u, d = jid[up_id], jid[down_id]
        if (u, d) in seen:
            continue
        seen.add((u, d))
        b.le({p[d]: 1, p[u]: -1}, 0)
        lag = precedence_lag(jobs[u], jobs[d], plant)
        M = max(1.0, eub[u] + lag)
        b.ge({s[d]: 1, e[u]: -1, p[d]: -M}, lag - M)

    for job_id, spec in fixed.items():
        if job_id not in jid:
            warnings.append(f"fixed_jobs refers to unknown generated job id {job_id}")
            continue
        i = jid[job_id]
        b.eq({p[i]: 1}, 1)
        if "start_sec" in spec:
            b.eq({s[i]: 1}, float(spec["start_sec"]))
        if "machine" in spec:
            machine = str(spec["machine"])
            if (i, machine) not in x:
                raise ValueError(f"Fixed job {job_id} requests infeasible machine {machine}")
            b.eq({x[i, machine]: 1}, 1)

    c, integrality, bounds, constraints = b.build()
    res = milp(
        c=c,
        integrality=integrality,
        bounds=bounds,
        constraints=constraints,
        options={
            "time_limit": float(scenario.get("solver_time_limit_sec", 120)),
            "mip_rel_gap": float(scenario.get("mip_rel_gap", 0.02)),
            "presolve": True,
            "disp": bool(scenario.get("solver_log", False)),
        },
    )
    elapsed = time.time() - t0

    model = {
        "variables": len(b.names),
        "binary_variables": int(np.count_nonzero(integrality)),
        "constraints": len(b.clb),
        "nonzeros": len(b.vals),
        "naive_directed_arcs": naive,
        "kept_directed_arcs": kept,
        "pruned_arcs_precedence": pprec,
        "pruned_arcs_time_windows": ptime,
        "pruned_arcs_fixed_order": pfixed,
        **prep,
    }

    if res.x is None:
        status = {
            0: "OPTIMAL",
            1: "LIMIT_REACHED",
            2: "INFEASIBLE",
            3: "UNBOUNDED",
            4: "ERROR",
        }.get(int(res.status), f"STATUS_{res.status}")
        return SolveResult(
            status,
            False,
            None,
            None,
            elapsed,
            str(res.message),
            [],
            [],
            {
                "engine": "highs_milp_v2",
                "engine_revision": "v4",
                "warnings": warnings,
                "n_jobs": len(jobs),
                "model_size": model,
            },
        )

    sol = res.x
    schedule = []
    unscheduled = []
    for i, job in enumerate(jobs):
        if sol[p[i]] <= 0.5:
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
        machine = next((m for m in elig[i] if sol[x[i, m]] > 0.5), None)
        st = float(sol[s[i]])
        en = float(sol[e[i]])
        shift_index = None
        if machine is not None:
            shift_index = next(
                (si for si in opts[i, machine] if sol[z[i, machine, si]] > 0.5),
                None,
            )
        schedule.append(
            {
                "job_id": job.id,
                "product": job.product,
                "stage": job.stage_index + 1,
                "compound": job.compound,
                "type": job.compound_type,
                "qty_batches": job.qty,
                "machine": machine,
                "shift_index": shift_index,
                "start_sec": round(st, 3),
                "end_sec": round(en, 3),
                "duration_sec": round(en - st, 3),
                "ready_after_age_sec": round(en + job.age_after_sec, 3),
                "due_sec": job.due_sec,
                "tardiness_sec": round(float(sol[tard[i]]), 3),
                "source": job.source,
                "fixed": job.id in fixed,
            }
        )
    schedule.sort(key=lambda r: (r["machine"] or "Z", r["start_sec"], r["compound"]))

    by_machine = {}
    for machine in machines:
        rows = [r for r in schedule if r["machine"] == machine]
        processing = sum(r["duration_sec"] for r in rows)
        available = sum(
            max(0, int(sh["end_sec"]) - int(sh["start_sec"]))
            for sh in shifts.get(machine, [])
        )
        by_machine[machine] = {
            "jobs": len(rows),
            "processing_sec": round(processing, 3),
            "available_sec": available,
            "processing_utilization": round(processing / available, 4) if available else 0,
        }

    requested = sum(job.qty for job in jobs)
    missing = sum(row["qty"] for row in unscheduled)
    total_tardiness = sum(row["tardiness_sec"] for row in schedule)
    max_end = max((row["end_sec"] for row in schedule), default=0)
    gap = getattr(res, "mip_gap", None)
    gap = float(gap) if gap is not None and np.isfinite(gap) else None
    status = {
        0: "OPTIMAL",
        1: "LIMIT_REACHED",
        2: "INFEASIBLE",
        3: "UNBOUNDED",
        4: "ERROR",
    }.get(int(res.status), f"STATUS_{res.status}")

    return SolveResult(
        status,
        True,
        float(res.fun) if res.fun is not None else None,
        gap,
        elapsed,
        str(res.message),
        schedule,
        unscheduled,
        {
            "engine": "highs_milp_v2",
            "engine_revision": "v4",
            "n_jobs": len(jobs),
            "scheduled_jobs": len(schedule),
            "unscheduled_jobs": len(unscheduled),
            "requested_batches": requested,
            "unscheduled_batches": missing,
            "service_level_batches": round((requested - missing) / requested, 5) if requested else 1.0,
            "total_tardiness_sec": round(total_tardiness, 3),
            "makespan_sec": round(max_end, 3),
            "by_machine": by_machine,
            "warnings": warnings,
            "model_size": model,
        },
    )

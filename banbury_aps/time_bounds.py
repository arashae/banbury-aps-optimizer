from __future__ import annotations

from collections import deque
from typing import Any, Dict, Iterable, List, Tuple

from .core import Job
from .plant_rules import resolved_plant_rules


def precedence_lag(up: Job, down: Job, plant: Dict[str, Any]) -> int:
    """Minimum lag between two consecutive priorities.

    For a special final compound the separation rule tau_sep overrides ordinary
    ageing; every other pair waits for the upstream ageing time.
    """
    if up.compound == down.compound:
        rules = resolved_plant_rules(plant)
        if up.compound in rules.special_final_compounds:
            return rules.special_final_separation_sec
    return int(up.age_after_sec)


def _graph(
    jobs: List[Job], precedence: Iterable[Tuple[str, str]],
) -> Tuple[Dict[int, List[int]], Dict[int, List[int]], List[int]]:
    jid = {job.id: i for i, job in enumerate(jobs)}
    succ: Dict[int, List[int]] = {i: [] for i in range(len(jobs))}
    pred: Dict[int, List[int]] = {i: [] for i in range(len(jobs))}
    seen = set()
    for up_id, down_id in precedence:
        if up_id not in jid or down_id not in jid:
            continue
        edge = (jid[up_id], jid[down_id])
        if edge in seen:
            continue
        seen.add(edge)
        u, d = edge
        succ[u].append(d)
        pred[d].append(u)

    indeg = {i: len(pred[i]) for i in range(len(jobs))}
    queue = deque(sorted(i for i, degree in indeg.items() if degree == 0))
    topo: List[int] = []
    while queue:
        u = queue.popleft()
        topo.append(u)
        for d in succ[u]:
            indeg[d] -= 1
            if indeg[d] == 0:
                queue.append(d)
    if len(topo) != len(jobs):
        raise ValueError("Cycle in technology precedence graph")
    return succ, pred, topo


def propagate_precedence_bounds(
    jobs: List[Job],
    precedence: Iterable[Tuple[str, str]],
    plant: Dict[str, Any],
    fixed: Dict[str, Dict[str, Any]],
    base_start_lb: Dict[int, float],
    base_start_ub: Dict[int, float],
    min_duration: Dict[int, float],
    *,
    hard_due_dates: bool = False,
) -> Tuple[Dict[int, float], Dict[int, float], Dict[int, bool], Dict[str, int]]:
    """Safely propagate time windows through the technology DAG.

    Forward lower bounds are conditional on the downstream job being present, so they
    are safe even when unmet demand is allowed. Backward latest-start propagation is
    only applied through jobs that are guaranteed present (mandatory/fixed, including
    their recursively required predecessors); otherwise it could incorrectly restrict
    an upstream lot when an optional downstream lot is dropped.

    Due dates are soft in the default objective and therefore are *not* hard bounds.
    They are used only when ``hard_due_dates=True`` is explicitly requested.
    """
    succ, pred, topo = _graph(jobs, precedence)
    lb = {i: float(base_start_lb[i]) for i in range(len(jobs))}
    ub = {i: float(base_start_ub[i]) for i in range(len(jobs))}

    must_present = {
        i: bool(jobs[i].mandatory or jobs[i].id in fixed) for i in range(len(jobs))
    }
    for d in reversed(topo):
        if must_present[d]:
            for u in pred[d]:
                must_present[u] = True

    fixed_jobs = 0
    for i, job in enumerate(jobs):
        spec = fixed.get(job.id, {})
        if "start_sec" in spec:
            value = float(spec["start_sec"])
            lb[i] = value
            ub[i] = value
            fixed_jobs += 1

    hard_due_applied = 0
    if hard_due_dates:
        for i, job in enumerate(jobs):
            if job.due_sec is None:
                continue
            latest = float(job.due_sec) - float(job.age_after_sec) - float(min_duration[i])
            if latest < ub[i]:
                ub[i] = latest
                hard_due_applied += 1

    lower_updates = 0
    for u in topo:
        for d in succ[u]:
            lag = precedence_lag(jobs[u], jobs[d], plant)
            candidate = lb[u] + float(min_duration[u]) + float(lag)
            if candidate > lb[d] + 1e-9:
                lb[d] = candidate
                lower_updates += 1

    upper_updates = 0
    for d in reversed(topo):
        if not must_present[d]:
            continue
        for u in pred[d]:
            lag = precedence_lag(jobs[u], jobs[d], plant)
            candidate = ub[d] - float(min_duration[u]) - float(lag)
            if candidate < ub[u] - 1e-9:
                ub[u] = candidate
                upper_updates += 1

    infeasible_must = 0
    for i in range(len(jobs)):
        if must_present[i] and lb[i] > ub[i] + 1e-9:
            infeasible_must += 1

    stats = {
        "precedence_bound_lb_updates": lower_updates,
        "precedence_bound_ub_updates": upper_updates,
        "precedence_bound_must_present_jobs": sum(must_present.values()),
        "precedence_bound_fixed_jobs": fixed_jobs,
        "precedence_bound_hard_due_applied": hard_due_applied,
        "precedence_bound_infeasible_must_jobs": infeasible_must,
    }
    return lb, ub, must_present, stats

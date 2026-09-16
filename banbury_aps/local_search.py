from __future__ import annotations

from copy import deepcopy
import time
from typing import Any, Dict, List, Optional, Tuple

from .core import SolveResult, generate_jobs, machine_duration, transition_setup
from .heuristic import _edge_lag_sec
from .preprocess import baseline_job_map, feasible_machines, frozen_job_specs, normalized_scenario


def _objective_parts(rows, unscheduled, jobs_by_id, plant, scenario):
    objw = plant.get('objective_weights', {})
    missing = sum(int(r.get('qty', 0)) for r in unscheduled)
    tard = sum(float(r.get('tardiness_sec', 0) or 0) for r in rows)
    makespan = max((float(r.get('end_sec', 0)) for r in rows), default=0.0)
    setup = 0.0
    heavy = 0
    avoid = set(plant['rules'].get('avoid_consecutive_on_A', []))
    by_m = {m: [] for m in plant['machines']}
    for r in rows:
        by_m.setdefault(r['machine'], []).append(r)
    for m, rr in by_m.items():
        rr.sort(key=lambda q: float(q['start_sec']))
        for a, b in zip(rr, rr[1:]):
            ja, jb = jobs_by_id[a['job_id']], jobs_by_id[b['job_id']]
            setup += transition_setup(ja, jb, m, plant)
            if m == 'A' and ja.compound in avoid and jb.compound in avoid:
                heavy += 1
    emergency_batches = 0
    for r in rows:
        j = jobs_by_id[r['job_id']]
        if j.compound == 'BINVX' and r['machine'] == 'C':
            emergency_batches += j.qty
        if j.compound_type == 'Line Rework' and r['machine'] == 'B':
            emergency_batches += j.qty
    baseline = baseline_job_map(scenario)
    start_dev = 0.0
    machine_changes = 0
    for r in rows:
        spec = baseline.get(r['job_id'], {})
        if 'start_sec' in spec:
            start_dev += abs(float(r['start_sec']) - float(spec['start_sec']))
        if spec.get('machine') and spec.get('machine') != r['machine']:
            machine_changes += 1
    parts = {
        'unmet': float(objw.get('unmet_batch', 10_000_000)) * missing,
        'tardiness': float(objw.get('tardiness_sec', 20)) * tard,
        'makespan': float(objw.get('makespan_sec', 1)) * makespan,
        'setup': float(objw.get('setup_sec', 0.05)) * setup,
        'heavy_adjacency': float(objw.get('heavy_adjacency', 50_000)) * heavy,
        'emergency_assignment': float(objw.get('emergency_assignment', 200_000)) * emergency_batches,
        'reschedule_start': float(objw.get('reschedule_start_sec', 0.0)) * start_dev,
        'reschedule_machine': float(objw.get('reschedule_machine', 0.0)) * machine_changes,
    }
    metrics = {
        'sequence_setup_sec': setup,
        'heavy_adjacencies': heavy,
        'baseline_start_deviation_sec': start_dev,
        'baseline_machine_changes': machine_changes,
        'makespan_sec': makespan,
        'total_tardiness_sec': tard,
    }
    return sum(parts.values()), parts, metrics


def _find_shift(shifts: List[Dict[str, Any]], earliest: float, duration: int):
    for si, sh in enumerate(shifts):
        st = max(float(sh['start_sec']), earliest)
        en = st + duration
        if en <= float(sh['end_sec']) + 1e-9:
            return si, st, en
    return None


def _evaluate_sequences(
    plant: Dict[str, Any],
    scenario: Dict[str, Any],
    scheduled_ids: set[str],
    sequences: Dict[str, List[str]],
    assignment: Dict[str, str],
    unscheduled: List[Dict[str, Any]],
):
    working = normalized_scenario(scenario)
    jobs, precedence, _, warnings = generate_jobs(plant, working)
    jm = {j.id: j for j in jobs}
    if not scheduled_ids <= set(jm):
        return None

    fixed = frozen_job_specs(scenario)
    preds: Dict[str, List[Tuple[str, int]]] = {jid: [] for jid in scheduled_ids}
    succ: Dict[str, List[str]] = {jid: [] for jid in scheduled_ids}

    def add_edge(u: str, v: str, lag: int):
        if u not in scheduled_ids or v not in scheduled_ids:
            return
        preds[v].append((u, lag))
        succ[u].append(v)

    for u, v in precedence:
        if u in scheduled_ids and v in scheduled_ids:
            add_edge(u, v, _edge_lag_sec(jm[u], jm[v], plant))
        elif v in scheduled_ids and u not in scheduled_ids:
            return None

    for m, seq in sequences.items():
        for jid in seq:
            if assignment.get(jid) != m:
                return None
        for a, b in zip(seq, seq[1:]):
            add_edge(a, b, transition_setup(jm[a], jm[b], m, plant))

    indeg = {jid: len(preds[jid]) for jid in scheduled_ids}
    ready = [jid for jid, d in indeg.items() if d == 0]
    ready.sort()
    rows_by_id: Dict[str, Dict[str, Any]] = {}
    processed = 0

    while ready:
        jid = ready.pop(0)
        processed += 1
        j = jm[jid]
        m = assignment[jid]
        if m not in feasible_machines(j, plant, working):
            return None
        dur = machine_duration(j, m, plant)
        earliest = float(j.release_sec)
        for pjid, lag in preds[jid]:
            if pjid not in rows_by_id:
                return None
            earliest = max(earliest, float(rows_by_id[pjid]['end_sec']) + lag)

        spec = fixed.get(jid, {})
        if 'machine' in spec and str(spec['machine']) != m:
            return None
        shifts = working.get('shifts', {}).get(m, [])
        if 'start_sec' in spec:
            st = float(spec['start_sec'])
            en = st + dur
            if earliest > st + 1e-6:
                return None
            si = next((k for k, sh in enumerate(shifts)
                       if st >= float(sh['start_sec']) - 1e-9 and en <= float(sh['end_sec']) + 1e-9), None)
            if si is None:
                return None
        else:
            slot = _find_shift(shifts, earliest, dur)
            if slot is None:
                return None
            si, st, en = slot

        tard = 0.0
        if j.due_sec is not None:
            tard = max(0.0, en + j.age_after_sec - float(j.due_sec))
        rows_by_id[jid] = {
            'job_id': jid,
            'product': j.product,
            'stage': j.stage_index + 1,
            'compound': j.compound,
            'type': j.compound_type,
            'qty_batches': j.qty,
            'machine': m,
            'shift_index': si,
            'start_sec': round(st, 3),
            'end_sec': round(en, 3),
            'duration_sec': round(en - st, 3),
            'ready_after_age_sec': round(en + j.age_after_sec, 3),
            'due_sec': j.due_sec,
            'tardiness_sec': round(tard, 3),
            'source': j.source,
            'fixed': jid in fixed,
        }
        for v in succ[jid]:
            indeg[v] -= 1
            if indeg[v] == 0:
                ready.append(v)
        ready.sort()

    if processed != len(scheduled_ids):
        return None

    rows = sorted(rows_by_id.values(), key=lambda r: (r['machine'], r['start_sec'], r['compound']))
    score, parts, metrics = _objective_parts(rows, unscheduled, jm, plant, scenario)
    return rows, score, parts, metrics


def improve_schedule(plant: Dict[str, Any], scenario: Dict[str, Any], base: SolveResult) -> SolveResult:
    """Constraint-guided local search over machine sequences.

    Uses exact feasibility reconstruction for every candidate sequence: technology precedence,
    aging, release times, shift/downtime calendars, sequence-dependent setup and frozen jobs are
    all rechecked before a move is accepted. The search is deterministic for reproducibility.
    """
    started = time.time()
    if not base.success or not base.schedule:
        return base

    sequences: Dict[str, List[str]] = {m: [] for m in plant['machines']}
    assignment: Dict[str, str] = {}
    for m in plant['machines']:
        rr = sorted([r for r in base.schedule if r['machine'] == m], key=lambda q: float(q['start_sec']))
        sequences[m] = [r['job_id'] for r in rr]
        for r in rr:
            assignment[r['job_id']] = m
    scheduled_ids = set(assignment)
    fixed_ids = set(frozen_job_specs(scenario))

    current = _evaluate_sequences(plant, scenario, scheduled_ids, sequences, assignment, base.unscheduled)
    if current is None:
        return base
    rows, current_score, current_parts, current_metrics = current
    initial_score = current_score
    initial_metrics = dict(current_metrics)

    radius = int(scenario.get('local_search_radius', 10))
    max_passes = int(scenario.get('local_search_passes', 12))
    evaluations = 0
    accepted_moves = 0

    for _ in range(max_passes):
        best = None
        best_score = current_score

        for m, seq in sequences.items():
            n = len(seq)
            for old_pos, jid in enumerate(list(seq)):
                if jid in fixed_ids:
                    continue
                lo = max(0, old_pos - radius)
                hi = min(n - 1, old_pos + radius)
                for new_pos in range(lo, hi + 1):
                    if new_pos == old_pos:
                        continue
                    cand_seq = list(seq)
                    cand_seq.pop(old_pos)
                    cand_seq.insert(new_pos, jid)
                    cand_sequences = dict(sequences)
                    cand_sequences[m] = cand_seq
                    ev = _evaluate_sequences(
                        plant, scenario, scheduled_ids, cand_sequences, assignment, base.unscheduled
                    )
                    evaluations += 1
                    if ev is None:
                        continue
                    _, score, _, _ = ev
                    if score + 1e-6 < best_score:
                        best_score = score
                        best = (m, cand_seq, ev)

        if best is None:
            break
        m, cand_seq, ev = best
        sequences[m] = cand_seq
        rows, current_score, current_parts, current_metrics = ev
        accepted_moves += 1

    if bool(scenario.get('local_search_cross_machine', True)):
        working = normalized_scenario(scenario)
        jobs, _, _, _ = generate_jobs(plant, working)
        jm = {j.id: j for j in jobs}
        best = None
        best_score = current_score
        for jid in sorted(scheduled_ids):
            if jid in fixed_ids:
                continue
            j = jm[jid]
            old_m = assignment[jid]
            for new_m in feasible_machines(j, plant, working):
                if new_m == old_m:
                    continue
                old_seq = list(sequences[old_m])
                old_seq.remove(jid)
                target = sequences[new_m]
                for pos in range(len(target) + 1):
                    new_seq = list(target)
                    new_seq.insert(pos, jid)
                    cand_sequences = dict(sequences)
                    cand_sequences[old_m] = old_seq
                    cand_sequences[new_m] = new_seq
                    cand_assignment = dict(assignment)
                    cand_assignment[jid] = new_m
                    ev = _evaluate_sequences(
                        plant, scenario, scheduled_ids, cand_sequences, cand_assignment, base.unscheduled
                    )
                    evaluations += 1
                    if ev is None:
                        continue
                    _, score, _, _ = ev
                    if score + 1e-6 < best_score:
                        best_score = score
                        best = (old_m, new_m, jid, old_seq, new_seq, cand_assignment, ev)
        if best is not None:
            old_m, new_m, jid, old_seq, new_seq, cand_assignment, ev = best
            sequences[old_m] = old_seq
            sequences[new_m] = new_seq
            assignment = cand_assignment
            rows, current_score, current_parts, current_metrics = ev
            accepted_moves += 1

    if current_score + 1e-6 >= initial_score:
        base.solve_seconds += time.time() - started
        base.kpis['local_search'] = {
            'attempted': True,
            'accepted_moves': 0,
            'evaluations': evaluations,
            'initial_score': initial_score,
            'final_score': initial_score,
        }
        return base

    out = deepcopy(base)
    out.schedule = rows
    out.solve_seconds = base.solve_seconds + (time.time() - started)
    out.objective = current_score
    out.status = 'HEURISTIC_LOCAL_IMPROVED'
    out.message = 'Feasible multi-start schedule improved by constraint-guided sequence local search'
    out.kpis.update({
        'makespan_sec': round(current_metrics['makespan_sec'], 3),
        'total_tardiness_sec': round(current_metrics['total_tardiness_sec'], 3),
        'sequence_setup_sec': round(current_metrics['sequence_setup_sec'], 3),
        'heavy_adjacencies': int(current_metrics['heavy_adjacencies']),
        'baseline_start_deviation_sec': round(current_metrics['baseline_start_deviation_sec'], 3),
        'baseline_machine_changes': int(current_metrics['baseline_machine_changes']),
    })
    out.kpis['local_search'] = {
        'attempted': True,
        'accepted_moves': accepted_moves,
        'evaluations': evaluations,
        'initial_score': initial_score,
        'final_score': current_score,
        'improvement': initial_score - current_score,
        'initial_metrics': initial_metrics,
        'final_metrics': current_metrics,
        'final_objective_parts': current_parts,
    }
    return out

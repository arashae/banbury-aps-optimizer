from __future__ import annotations

from typing import Any, Dict, List

from .core import (
    SolveResult,
    generate_jobs,
    eligible_machines,
    machine_duration,
    transition_setup,
    lot_limit,
)
from .heuristic import _edge_lag_sec
from .preprocess import effective_shifts, frozen_job_specs, normalized_scenario


def validate_result(result: SolveResult, plant: Dict[str, Any], scenario: Dict[str, Any]) -> Dict[str, Any]:
    # Use exactly the same calendar/freeze normalization as the solver.  This is
    # important because downtime can change lot_limit() and therefore generated
    # job IDs/quantities; validating against the raw nominal calendar could
    # otherwise report false coverage errors.
    scenario = normalized_scenario(scenario)
    jobs, precedence, _, gen_warnings = generate_jobs(plant, scenario)
    jm = {j.id: j for j in jobs}
    rows = {r["job_id"]: r for r in result.schedule}
    uns = {r["job_id"] for r in result.unscheduled}
    errors: List[Dict[str, Any]] = []
    warnings: List[str] = list(gen_warnings)

    dup = set(rows) & uns
    for job_id in sorted(dup):
        errors.append({"rule": "duplicate_coverage", "job_id": job_id, "detail": "job is both scheduled and unscheduled"})

    all_ids = set(jm)
    known = set(rows) | uns
    for miss in sorted(all_ids - known):
        errors.append({"rule": "coverage", "job_id": miss, "detail": "job is neither scheduled nor explicitly unscheduled"})
    for extra in sorted(known - all_ids):
        errors.append({"rule": "unknown_job", "job_id": extra})

    for job_id in sorted(uns):
        if job_id in jm and jm[job_id].mandatory:
            errors.append({"rule": "mandatory_unscheduled", "job_id": job_id, "qty": jm[job_id].qty})

    for job_id, r in rows.items():
        if job_id not in jm:
            continue
        j = jm[job_id]
        m = r["machine"]
        st = float(r["start_sec"])
        en = float(r["end_sec"])
        if m not in eligible_machines(j.compound, plant, scenario):
            errors.append({"rule": "eligibility", "job_id": job_id, "machine": m})
            continue
        expected = machine_duration(j, m, plant)
        if abs((en - st) - expected) > 1e-5:
            errors.append({"rule": "duration", "job_id": job_id, "actual": en - st, "expected": expected})
        eff = effective_shifts(scenario, m)
        if not any(st >= float(sh["start_sec"]) - 1e-6 and en <= float(sh["end_sec"]) + 1e-6 for sh in eff):
            errors.append({"rule": "effective_calendar", "job_id": job_id, "machine": m, "start": st, "end": en})
        if st + 1e-6 < float(j.release_sec):
            errors.append({"rule": "release_time", "job_id": job_id, "release": j.release_sec, "actual_start": st})
        if j.qty > lot_limit(j.compound, plant, scenario):
            errors.append({"rule": "priority_batch_limit", "job_id": job_id, "qty": j.qty, "limit": lot_limit(j.compound, plant, scenario)})
        if j.due_sec is not None and en + j.age_after_sec > float(j.due_sec) + float(r.get("tardiness_sec", 0)) + 1e-6:
            errors.append({"rule": "tardiness_accounting", "job_id": job_id})

    for m in plant["machines"]:
        rr = sorted([r for r in result.schedule if r["machine"] == m], key=lambda q: float(q["start_sec"]))
        for a, b in zip(rr, rr[1:]):
            if a["job_id"] not in jm or b["job_id"] not in jm:
                continue
            ja, jb = jm[a["job_id"]], jm[b["job_id"]]
            need = float(a["end_sec"]) + transition_setup(ja, jb, m, plant)
            if float(b["start_sec"]) + 1e-6 < need:
                errors.append({
                    "rule": "machine_sequence_setup",
                    "machine": m,
                    "from": a["job_id"],
                    "to": b["job_id"],
                    "required_start": need,
                    "actual_start": float(b["start_sec"]),
                })

    for u_id, d_id in precedence:
        if d_id in rows and u_id not in rows:
            errors.append({"rule": "missing_predecessor", "upstream": u_id, "downstream": d_id})
            continue
        if u_id in rows and d_id in rows:
            lag = _edge_lag_sec(jm[u_id], jm[d_id], plant)
            need = float(rows[u_id]["end_sec"]) + lag
            if float(rows[d_id]["start_sec"]) + 1e-6 < need:
                errors.append({
                    "rule": "aging_or_spacing",
                    "upstream": u_id,
                    "downstream": d_id,
                    "required_start": need,
                    "actual_start": float(rows[d_id]["start_sec"]),
                })

    frozen = frozen_job_specs(scenario)
    for job_id, spec in frozen.items():
        if job_id not in jm:
            warnings.append(f"frozen job id was not generated: {job_id}")
            continue
        if job_id not in rows:
            errors.append({"rule": "frozen_job_missing", "job_id": job_id})
            continue
        r = rows[job_id]
        if "machine" in spec and r.get("machine") != spec["machine"]:
            errors.append({"rule": "frozen_machine", "job_id": job_id, "expected": spec["machine"], "actual": r.get("machine")})
        if "start_sec" in spec and abs(float(r["start_sec"]) - float(spec["start_sec"])) > 1e-6:
            errors.append({"rule": "frozen_start", "job_id": job_id, "expected": spec["start_sec"], "actual": r["start_sec"]})

    req = sum(j.qty for j in jobs)
    sched_q = sum(jm[jid].qty for jid in rows if jid in jm)
    uns_q = sum(jm[jid].qty for jid in uns if jid in jm)
    if sched_q + uns_q != req:
        errors.append({"rule": "batch_accounting", "requested": req, "scheduled": sched_q, "unscheduled": uns_q})

    return {
        "valid": len(errors) == 0,
        "error_count": len(errors),
        "errors": errors,
        "warnings": warnings,
        "checked_jobs": len(rows),
        "requested_batches": req,
        "scheduled_batches": sched_q,
        "unscheduled_batches": uns_q,
        "frozen_jobs_checked": len(frozen),
    }

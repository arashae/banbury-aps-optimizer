from __future__ import annotations

from copy import deepcopy
from typing import Any, Dict, Iterable, List, Tuple

from .core import Job, eligible_machines, machine_duration


def _interval_pair(raw: Any) -> Tuple[int, int]:
    if isinstance(raw, dict):
        return int(raw["start_sec"]), int(raw["end_sec"])
    if isinstance(raw, (list, tuple)) and len(raw) == 2:
        return int(raw[0]), int(raw[1])
    raise ValueError(f"Invalid interval specification: {raw!r}")


def subtract_intervals(
    windows: Iterable[Dict[str, int]],
    blocks: Iterable[Any],
) -> List[Dict[str, int]]:
    """Subtract downtime blocks from working windows.

    Returned windows are sorted, non-overlapping, and retain the ``start_sec`` /
    ``end_sec`` schema used everywhere else in the project.
    """
    block_pairs = sorted(_interval_pair(b) for b in blocks)
    out: List[Dict[str, int]] = []
    for w in windows:
        ws, we = int(w["start_sec"]), int(w["end_sec"])
        if we <= ws:
            continue
        segments = [(ws, we)]
        for bs, be in block_pairs:
            if be <= bs:
                continue
            next_segments: List[Tuple[int, int]] = []
            for a, b in segments:
                if be <= a or bs >= b:
                    next_segments.append((a, b))
                    continue
                if a < bs:
                    next_segments.append((a, min(bs, b)))
                if be < b:
                    next_segments.append((max(be, a), b))
            segments = next_segments
        out.extend({"start_sec": a, "end_sec": b} for a, b in segments if b > a)
    out.sort(key=lambda x: (x["start_sec"], x["end_sec"]))
    return out


def effective_shifts(scenario: Dict[str, Any], machine: str) -> List[Dict[str, int]]:
    shifts = scenario.get("shifts", {}).get(machine, [])
    downtime = scenario.get("machine_downtime", {}).get(machine, [])
    return subtract_intervals(shifts, downtime)


def baseline_job_map(scenario: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """Normalize baseline schedule input to ``job_id -> spec``.

    Both a mapping and a list of schedule rows are accepted so an old
    ``schedule.csv`` export can be converted to YAML/JSON almost verbatim.
    """
    raw = scenario.get("baseline_schedule", scenario.get("baseline_jobs", {}))
    if not raw:
        return {}
    if isinstance(raw, dict):
        return {str(k): dict(v) for k, v in raw.items()}
    if isinstance(raw, list):
        out: Dict[str, Dict[str, Any]] = {}
        for row in raw:
            if not isinstance(row, dict) or "job_id" not in row:
                continue
            out[str(row["job_id"])] = dict(row)
        return out
    raise ValueError("baseline_schedule/baseline_jobs must be a mapping or list of rows")


def frozen_job_specs(scenario: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """Return hard-fixed jobs after applying the replanning freeze horizon."""
    fixed = {str(k): dict(v) for k, v in scenario.get("fixed_jobs", {}).items()}
    freeze_until = scenario.get("freeze_until_sec")
    if freeze_until is None:
        return fixed
    freeze_until = float(freeze_until)
    for job_id, spec in baseline_job_map(scenario).items():
        if "start_sec" not in spec:
            continue
        if float(spec["start_sec"]) < freeze_until:
            target = fixed.setdefault(job_id, {})
            target.setdefault("start_sec", float(spec["start_sec"]))
            if "machine" in spec:
                target.setdefault("machine", spec["machine"])
    return fixed


def normalized_scenario(scenario: Dict[str, Any]) -> Dict[str, Any]:
    """Create the engine-facing scenario.

    - planned downtime is converted to effective shift windows;
    - baseline jobs inside ``freeze_until_sec`` become ordinary ``fixed_jobs``.

    This operation is intentionally idempotent: normalizing an already
    normalized scenario does not reintroduce capacity or move fixed jobs.
    """
    out = deepcopy(scenario)
    machines = set(out.get("shifts", {})) | set(out.get("machine_downtime", {}))
    out["shifts"] = {m: effective_shifts(scenario, m) for m in machines}
    out["fixed_jobs"] = frozen_job_specs(scenario)
    return out


def exact_model_scenario(plant: Dict[str, Any], scenario: Dict[str, Any]) -> Dict[str, Any]:
    """Normalize an exact-MILP scenario and make its time bounds aging-safe.

    The v1 MILP used ``horizon_sec`` as both the production-time bound and the
    tardiness-variable upper bound.  A job produced inside the real horizon can
    nevertheless be ready *after* the horizon because of an 8-hour aging lag;
    if its due date is early, tardiness may therefore exceed the production
    horizon.  That made an otherwise feasible schedule artificially infeasible.

    We preserve the real planning horizon/due defaults and enlarge only the
    internal mathematical time bound by the largest configured aging lag.  The
    actual machine shifts are not extended, so production still cannot occur
    outside the real calendar.
    """
    out = normalized_scenario(scenario)
    real_horizon = int(out["horizon_sec"])
    out.setdefault("default_due_sec", real_horizon)
    out.setdefault("direct_due_sec", int(out["default_due_sec"]))
    max_age = max(
        (int(c.get("age_after_sec", 0)) for c in plant.get("compounds", {}).values()),
        default=0,
    )
    out["planning_horizon_sec"] = real_horizon
    out["horizon_sec"] = real_horizon + max_age
    return out


def feasible_machines(job: Job, plant: Dict[str, Any], scenario: Dict[str, Any]) -> List[str]:
    """Eligibility plus a cheap calendar-fit screen.

    A machine is removed when the job cannot fit in any effective working
    window even at its release time. This is safe preprocessing and useful to
    both constructive heuristics and the exact-MILP sparsification layer.
    """
    out: List[str] = []
    for machine in eligible_machines(job.compound, plant, scenario):
        duration = machine_duration(job, machine, plant)
        for sh in effective_shifts(scenario, machine):
            start = max(float(sh["start_sec"]), float(job.release_sec))
            if start + duration <= float(sh["end_sec"]) + 1e-9:
                out.append(machine)
                break
    return out

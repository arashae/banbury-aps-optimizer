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
    windows: Iterable[Dict[str, int]], blocks: Iterable[Any]
) -> List[Dict[str, int]]:
    """Subtract downtime blocks from production windows."""
    block_pairs = sorted(_interval_pair(block) for block in blocks)
    out: List[Dict[str, int]] = []
    for window in windows:
        ws, we = int(window["start_sec"]), int(window["end_sec"])
        if we <= ws:
            continue
        segments = [(ws, we)]
        for bs, be in block_pairs:
            if be <= bs:
                continue
            nxt = []
            for a, b in segments:
                if be <= a or bs >= b:
                    nxt.append((a, b))
                    continue
                if a < bs:
                    nxt.append((a, min(bs, b)))
                if be < b:
                    nxt.append((max(be, a), b))
            segments = nxt
        out.extend(
            {"start_sec": a, "end_sec": b} for a, b in segments if b > a
        )
    out.sort(key=lambda item: (item["start_sec"], item["end_sec"]))
    return out


def effective_shifts(scenario: Dict[str, Any], machine: str) -> List[Dict[str, int]]:
    return subtract_intervals(
        scenario.get("shifts", {}).get(machine, []),
        scenario.get("machine_downtime", {}).get(machine, []),
    )


def baseline_job_map(scenario: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    raw = scenario.get("baseline_schedule", scenario.get("baseline_jobs", {}))
    if not raw:
        return {}
    if isinstance(raw, dict):
        return {str(key): dict(value) for key, value in raw.items()}
    if isinstance(raw, list):
        out: Dict[str, Dict[str, Any]] = {}
        for row in raw:
            if isinstance(row, dict) and "job_id" in row:
                out[str(row["job_id"])] = dict(row)
        return out
    raise ValueError("baseline_schedule must be a mapping or list of job rows")


def frozen_job_specs(scenario: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """Merge explicit fixed jobs with baseline jobs inside the freeze window."""
    fixed = {
        str(key): dict(value) for key, value in scenario.get("fixed_jobs", {}).items()
    }
    freeze = scenario.get("freeze_until_sec")
    if freeze is None:
        return fixed

    freeze = float(freeze)
    for job_id, spec in baseline_job_map(scenario).items():
        if "start_sec" not in spec or float(spec["start_sec"]) >= freeze:
            continue
        target = fixed.setdefault(job_id, {})
        target.setdefault("start_sec", float(spec["start_sec"]))
        if "machine" in spec:
            target.setdefault("machine", spec["machine"])
    return fixed


def normalized_scenario(scenario: Dict[str, Any]) -> Dict[str, Any]:
    """Return a solver-ready copy with downtime removed and freeze jobs materialized."""
    out = deepcopy(scenario)
    machines = set(out.get("shifts", {})) | set(out.get("machine_downtime", {}))
    out["shifts"] = {machine: effective_shifts(scenario, machine) for machine in machines}
    out["fixed_jobs"] = frozen_job_specs(scenario)
    return out


def feasible_machines(
    job: Job, plant: Dict[str, Any], scenario: Dict[str, Any]
) -> List[str]:
    """Prune eligible machines on which this lot cannot fit any effective shift."""
    feasible: List[str] = []
    for machine in eligible_machines(job.compound, plant, scenario):
        duration = machine_duration(job, machine, plant)
        for shift in effective_shifts(scenario, machine):
            start = max(float(shift["start_sec"]), float(job.release_sec))
            if start + duration <= float(shift["end_sec"]) + 1e-9:
                feasible.append(machine)
                break
    return feasible

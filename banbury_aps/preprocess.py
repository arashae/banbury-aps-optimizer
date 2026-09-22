from __future__ import annotations

import math
from copy import deepcopy
from typing import Any, Dict, Iterable, List, Mapping, Tuple

from .core import Job, eligible_machines, machine_duration


def _strict_bool(value: Any, field: str) -> bool:
    if not isinstance(value, bool):
        raise ValueError(f"{field} must be a boolean")
    return value


def _finite_float(value: Any, field: str) -> float:
    try:
        parsed = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field} must be a finite number") from exc
    if not math.isfinite(parsed):
        raise ValueError(f"{field} must be a finite number")
    return parsed


def _integer_seconds(value: Any, field: str) -> int:
    parsed = _finite_float(value, field)
    rounded = round(parsed)
    if abs(parsed - rounded) > 1e-9:
        raise ValueError(f"{field} must be integer seconds")
    return int(rounded)


def _interval_pair(raw: Any, field: str = "interval") -> Tuple[int, int]:
    if isinstance(raw, Mapping):
        if "start_sec" not in raw or "end_sec" not in raw:
            raise ValueError(f"{field} must contain start_sec and end_sec")
        start = _integer_seconds(raw["start_sec"], f"{field}.start_sec")
        end = _integer_seconds(raw["end_sec"], f"{field}.end_sec")
    elif isinstance(raw, (list, tuple)) and len(raw) == 2:
        start = _integer_seconds(raw[0], f"{field}[0]")
        end = _integer_seconds(raw[1], f"{field}[1]")
    else:
        raise ValueError(f"Invalid interval specification for {field}: {raw!r}")
    if start < 0 or end <= start:
        raise ValueError(f"{field} must satisfy 0 <= start_sec < end_sec")
    return start, end


def _mapping_field(scenario: Mapping[str, Any], field: str) -> Mapping[str, Any]:
    value = scenario.get(field, {})
    if not isinstance(value, Mapping):
        raise ValueError(f"{field} must be a mapping")
    return value


def merge_contiguous_windows(
    windows: Iterable[Dict[str, int]],
) -> List[Dict[str, int]]:
    """Merge touching/overlapping availability into maximal continuous blocks."""
    pairs = sorted(
        _interval_pair(window, f"availability[{index}]")
        for index, window in enumerate(windows)
    )
    merged: List[List[int]] = []
    for start, end in pairs:
        if not merged or start > merged[-1][1]:
            merged.append([start, end])
            continue
        merged[-1][1] = max(merged[-1][1], end)
    return [
        {"start_sec": start, "end_sec": end}
        for start, end in merged
    ]


def subtract_intervals(
    windows: Iterable[Dict[str, int]], blocks: Iterable[Any]
) -> List[Dict[str, int]]:
    """Subtract downtime blocks without coercing malformed/fractional times."""
    block_pairs = sorted(
        _interval_pair(block, f"downtime[{index}]")
        for index, block in enumerate(blocks)
    )
    out: List[Dict[str, int]] = []
    for index, window in enumerate(windows):
        ws, we = _interval_pair(window, f"shift[{index}]")
        segments = [(ws, we)]
        for bs, be in block_pairs:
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
    """Return effective capacity under the same strict contract as preparation."""
    shifts = _mapping_field(scenario, "shifts")
    downtime = _mapping_field(scenario, "machine_downtime")
    windows_raw = shifts.get(machine, [])
    blocks_raw = downtime.get(machine, [])
    if not isinstance(windows_raw, list):
        raise ValueError(f"shifts[{machine!r}] must be a list")
    if not isinstance(blocks_raw, list):
        raise ValueError(f"machine_downtime[{machine!r}] must be a list")

    windows = subtract_intervals(windows_raw, blocks_raw)
    continuous = _strict_bool(
        scenario.get("continuous_capacity_windows", True),
        "continuous_capacity_windows",
    )
    extension_policy = _mapping_field(scenario, "shift_extension_policy")
    extension_enabled = _strict_bool(
        extension_policy.get("enabled", False),
        "shift_extension_policy.enabled",
    )
    if continuous and not extension_enabled:
        return merge_contiguous_windows(windows)
    return windows


def baseline_job_map(scenario: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    raw = scenario.get("baseline_schedule", scenario.get("baseline_jobs", {}))
    if isinstance(raw, dict):
        out: Dict[str, Dict[str, Any]] = {}
        for key, value in raw.items():
            if not isinstance(value, Mapping):
                raise ValueError(f"baseline_schedule[{key!r}] must be a mapping")
            out[str(key)] = dict(value)
        return out
    if isinstance(raw, list):
        out = {}
        for index, row in enumerate(raw):
            if not isinstance(row, Mapping):
                raise ValueError(f"baseline_schedule[{index}] must be a job-row mapping")
            job_id = str(row.get("job_id", ""))
            if not job_id:
                raise ValueError(f"baseline_schedule[{index}] is missing job_id")
            out[job_id] = dict(row)
        return out
    raise ValueError("baseline_schedule must be a mapping or list of job rows")


def frozen_job_specs(scenario: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """Merge explicit fixed jobs with baseline jobs inside the freeze window."""
    fixed_raw = scenario.get("fixed_jobs", {})
    if not isinstance(fixed_raw, Mapping):
        raise ValueError("fixed_jobs must be a mapping")
    fixed: Dict[str, Dict[str, Any]] = {}
    for key, value in fixed_raw.items():
        if not isinstance(value, Mapping):
            raise ValueError(f"fixed_jobs[{key!r}] must be a mapping")
        fixed[str(key)] = dict(value)

    freeze = scenario.get("freeze_until_sec")
    if freeze is None:
        return fixed

    freeze_value = _finite_float(freeze, "freeze_until_sec")
    if freeze_value < 0:
        raise ValueError("freeze_until_sec cannot be negative")
    if "horizon_sec" in scenario:
        horizon = _finite_float(scenario.get("horizon_sec"), "horizon_sec")
        if horizon <= 0:
            raise ValueError("horizon_sec must be positive when freeze_until_sec is set")
        if freeze_value > horizon:
            raise ValueError("freeze_until_sec cannot exceed horizon_sec")

    for job_id, spec in baseline_job_map(scenario).items():
        if "start_sec" not in spec:
            continue
        baseline_start = _finite_float(
            spec["start_sec"], f"baseline_schedule[{job_id!r}].start_sec"
        )
        if baseline_start >= freeze_value:
            continue
        target = fixed.setdefault(job_id, {})
        for field, value in spec.items():
            target.setdefault(field, value)
        target["start_sec"] = _finite_float(
            target["start_sec"], f"fixed_jobs[{job_id!r}].start_sec"
        )
    return fixed


def ordered_product_demand(scenario: Dict[str, Any]) -> Dict[str, Any]:
    """Return route demand in deterministic shared-inventory allocation order."""
    raw = scenario.get("demand_by_product", {})
    if not isinstance(raw, dict):
        raise ValueError("demand_by_product must be a mapping")

    priorities = scenario.get("product_priority", {})
    if not isinstance(priorities, dict):
        raise ValueError("product_priority must be a mapping product -> numeric priority")
    due_by_product = scenario.get("due_by_product_sec", {})
    if not isinstance(due_by_product, dict):
        raise ValueError("due_by_product_sec must be a mapping product -> due time")

    parsed_priorities: Dict[str, float] = {}
    for product, value in priorities.items():
        parsed_priorities[str(product)] = _finite_float(
            value, f"product_priority[{product!r}]"
        )

    default_due_raw = scenario.get("default_due_sec", scenario.get("horizon_sec", 10**12))
    default_due = _integer_seconds(default_due_raw, "default_due_sec")
    parsed_dues: Dict[str, int] = {}
    for product, value in due_by_product.items():
        parsed_dues[str(product)] = _integer_seconds(
            value, f"due_by_product_sec[{product!r}]"
        )

    if len(raw) <= 1:
        return dict(raw)

    original_index = {product: idx for idx, product in enumerate(raw)}
    ordered_products = sorted(
        raw,
        key=lambda product: (
            -parsed_priorities.get(str(product), 0.0),
            parsed_dues.get(str(product), default_due),
            original_index[product],
        ),
    )
    return {product: raw[product] for product in ordered_products}


def normalized_scenario(scenario: Dict[str, Any]) -> Dict[str, Any]:
    """Return one solver-ready copy with shared operational semantics."""
    if not isinstance(scenario, Mapping):
        raise ValueError("scenario must be a mapping")
    out = deepcopy(dict(scenario))
    shifts = _mapping_field(out, "shifts")
    downtime = _mapping_field(out, "machine_downtime")
    machines = set(shifts) | set(downtime)
    out["shifts"] = {
        machine: effective_shifts(out, machine) for machine in machines
    }
    out["fixed_jobs"] = frozen_job_specs(out)
    out["demand_by_product"] = ordered_product_demand(out)
    return out


def feasible_machines(
    job: Job, plant: Dict[str, Any], scenario: Dict[str, Any]
) -> List[str]:
    """Prune machines on which this lot cannot fit a continuous capacity block."""
    feasible: List[str] = []
    for machine in eligible_machines(job.compound, plant, scenario):
        duration = machine_duration(job, machine, plant)
        for shift in effective_shifts(scenario, machine):
            start = max(float(shift["start_sec"]), float(job.release_sec))
            if start + duration <= float(shift["end_sec"]) + 1e-9:
                feasible.append(machine)
                break
    return feasible

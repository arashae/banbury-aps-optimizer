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


def merge_contiguous_windows(
    windows: Iterable[Dict[str, int]],
) -> List[Dict[str, int]]:
    """Merge touching/overlapping availability into maximal continuous blocks.

    This is a capacity operation, not a downtime relaxation: any real positive gap
    remains a hard gap. Consequently one job may span a former *touching* nominal
    boundary, but it can never run through a maintenance/breakdown interval or any
    other interval where capacity is actually unavailable.
    """
    pairs = sorted(
        (int(window["start_sec"]), int(window["end_sec"]))
        for window in windows
        if int(window["end_sec"]) > int(window["start_sec"])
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
    windows = subtract_intervals(
        scenario.get("shifts", {}).get(machine, []),
        scenario.get("machine_downtime", {}).get(machine, []),
    )
    continuous = bool(scenario.get("continuous_capacity_windows", True))
    extension_enabled = bool(
        (scenario.get("shift_extension_policy", {}) or {}).get("enabled", False)
    )
    # Exact extension-tier accounting is intentionally tied to nominal shifts.
    # Preserve those boundaries whenever tier selection is active; otherwise a
    # merged block could belong to more than one priced nominal tier. With tiers
    # disabled, touching/overlapping capacity is safely one continuous block.
    if continuous and not extension_enabled:
        return merge_contiguous_windows(windows)
    return windows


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
        # Preserve the full operational identity of a frozen baseline job.  A
        # start/machine-only copy allowed a changed lot with the same generated
        # ID to masquerade as the committed job after replanning.
        target = fixed.setdefault(job_id, {})
        for field, value in spec.items():
            target.setdefault(field, value)
        target["start_sec"] = float(target["start_sec"])
    return fixed


def ordered_product_demand(scenario: Dict[str, Any]) -> Dict[str, Any]:
    """Return route demand in the order used to consume shared usable inventory.

    Some intermediate compounds are shared across several final-product routes.  The
    core lot generator consumes ``usable_inventory`` sequentially while it walks the
    product routes.  Relying on the YAML/dict insertion order therefore makes scarce
    shared inventory allocation arbitrary.

    v2 makes the policy explicit:

    1. larger ``product_priority`` value wins;
    2. ties are broken by earlier product due time;
    3. remaining ties preserve the user's original demand order.

    With no ``product_priority`` and equal due dates, behavior is therefore fully
    backward compatible with the previous scenario order.
    """
    raw = scenario.get("demand_by_product", {})
    if not isinstance(raw, dict) or len(raw) <= 1:
        return dict(raw) if isinstance(raw, dict) else raw

    priorities = scenario.get("product_priority", {}) or {}
    if not isinstance(priorities, dict):
        raise ValueError("product_priority must be a mapping product -> numeric priority")

    due_by_product = scenario.get("due_by_product_sec", {}) or {}
    default_due = int(scenario.get("default_due_sec", scenario.get("horizon_sec", 10**12)))
    original_index = {product: idx for idx, product in enumerate(raw)}

    def _priority(product: str) -> float:
        value = priorities.get(product, 0)
        try:
            return float(value)
        except (TypeError, ValueError) as exc:
            raise ValueError(
                f"product_priority[{product!r}] must be numeric, got {value!r}"
            ) from exc

    def _due(product: str) -> int:
        value = due_by_product.get(product, default_due)
        try:
            return int(value)
        except (TypeError, ValueError) as exc:
            raise ValueError(
                f"due_by_product_sec[{product!r}] must be an integer-like value, got {value!r}"
            ) from exc

    ordered_products = sorted(
        raw,
        key=lambda product: (
            -_priority(product),
            _due(product),
            original_index[product],
        ),
    )
    return {product: raw[product] for product in ordered_products}


def normalized_scenario(scenario: Dict[str, Any]) -> Dict[str, Any]:
    """Return one solver-ready copy with shared operational semantics.

    Normalization currently:
    - subtracts downtime from nominal machine calendars;
    - merges touching/overlapping availability into continuous capacity blocks when
      ``continuous_capacity_windows`` is enabled and priced extension tiers are off;
    - materializes baseline jobs inside the freeze window as fixed jobs;
    - orders route demand for deterministic priority/due-aware allocation of shared
      usable intermediate inventory.
    """
    out = deepcopy(scenario)
    machines = set(out.get("shifts", {})) | set(out.get("machine_downtime", {}))
    out["shifts"] = {
        machine: effective_shifts(scenario, machine) for machine in machines
    }
    out["fixed_jobs"] = frozen_job_specs(scenario)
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

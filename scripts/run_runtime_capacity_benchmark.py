#!/usr/bin/env python3
"""Runtime/capacity benchmark matrix for the Banbury APS solver portfolio.

Measures whole-solve wall time, process CPU consumption, sampled peak RSS, workload
shape, model size, proof status, and validation outcome for a configurable matrix
of scenarios/profiles. Results are evidence for the exact commit/environment that
produced them; they are not factory SLAs.
"""
from __future__ import annotations

import argparse
import copy
import json
import math
import os
import platform
import statistics
import sys
import threading
import time
from datetime import datetime, timezone
from importlib import metadata
from pathlib import Path
from typing import Any

import psutil
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import optimizer as aps

# scripts/ is sys.path[0] when this file is executed directly.
from run_solver_benchmark import PROFILES, commit_sha


def _package_version(name: str) -> str | None:
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return None


def _cpu_model() -> str:
    value = platform.processor().strip()
    if value:
        return value
    env_value = os.environ.get("PROCESSOR_IDENTIFIER", "").strip()
    if env_value:
        return env_value
    cpuinfo = Path("/proc/cpuinfo")
    if cpuinfo.exists():
        try:
            for line in cpuinfo.read_text(encoding="utf-8", errors="ignore").splitlines():
                if line.lower().startswith("model name") and ":" in line:
                    return line.split(":", 1)[1].strip()
        except OSError:
            pass
    return "unknown"


def _machine_metadata() -> dict[str, Any]:
    vm = psutil.virtual_memory()
    freq = psutil.cpu_freq()
    return {
        "platform": platform.platform(),
        "python": sys.version,
        "cpu_model": _cpu_model(),
        "physical_cores": psutil.cpu_count(logical=False),
        "logical_cores": psutil.cpu_count(logical=True),
        "cpu_frequency_mhz_current": (
            round(float(freq.current), 1) if freq is not None else None
        ),
        "total_ram_gib": round(float(vm.total) / (1024**3), 3),
        "packages": {
            "numpy": _package_version("numpy"),
            "scipy": _package_version("scipy"),
            "PyYAML": _package_version("PyYAML"),
            "psutil": _package_version("psutil"),
        },
    }


class _PeakRSSSampler:
    def __init__(self, interval_sec: float) -> None:
        self.interval_sec = max(0.005, float(interval_sec))
        self.process = psutil.Process(os.getpid())
        self.stop_event = threading.Event()
        self.peak_rss_bytes = int(self.process.memory_info().rss)
        self.samples = 1
        self.thread = threading.Thread(target=self._run, daemon=True)

    def _run(self) -> None:
        while not self.stop_event.wait(self.interval_sec):
            try:
                rss = int(self.process.memory_info().rss)
            except (psutil.Error, OSError):
                continue
            self.peak_rss_bytes = max(self.peak_rss_bytes, rss)
            self.samples += 1

    def start(self) -> None:
        self.thread.start()

    def stop(self) -> int:
        self.stop_event.set()
        self.thread.join(timeout=max(1.0, self.interval_sec * 4.0))
        try:
            self.peak_rss_bytes = max(
                self.peak_rss_bytes,
                int(self.process.memory_info().rss),
            )
        except (psutil.Error, OSError):
            pass
        return self.peak_rss_bytes


def _proc_cpu_seconds(process: psutil.Process) -> float:
    times = process.cpu_times()
    return float(times.user) + float(times.system)


def _count_windows(scenario: dict[str, Any], key: str) -> int:
    mapping = scenario.get(key, {})
    if not isinstance(mapping, dict):
        return 0
    total = 0
    for rows in mapping.values():
        if isinstance(rows, list):
            total += len(rows)
    return total


def _workload_shape(scenario: dict[str, Any]) -> dict[str, Any]:
    demand = scenario.get(
        "_service_demand_by_product",
        scenario.get("demand_by_product", {}),
    )
    demand = demand if isinstance(demand, dict) else {}
    baseline = scenario.get("baseline_schedule", [])
    fixed = scenario.get("fixed_jobs", {})
    utility = scenario.get("production_utility_policy", {})
    return {
        "horizon_sec": scenario.get("horizon_sec"),
        "products_with_positive_demand": sum(
            1
            for value in demand.values()
            if isinstance(value, (int, float)) and float(value) > 0
        ),
        "customer_demand_batches": sum(
            float(value)
            for value in demand.values()
            if isinstance(value, (int, float))
        ),
        "shift_windows": _count_windows(scenario, "shifts"),
        "downtime_windows": _count_windows(scenario, "machine_downtime"),
        "hard_due_dates": bool(scenario.get("hard_due_dates", False)),
        "allow_unmet": bool(scenario.get("allow_unmet", False)),
        "production_utility_enabled": bool(
            isinstance(utility, dict) and utility.get("enabled", False)
        ),
        "baseline_rows": len(baseline) if isinstance(baseline, list) else 0,
        "fixed_jobs": len(fixed) if isinstance(fixed, dict) else 0,
    }


def _pctl(values: list[float], percentile: float) -> float | None:
    clean = sorted(float(value) for value in values if value is not None)
    if not clean:
        return None
    if len(clean) == 1:
        return clean[0]
    pos = (len(clean) - 1) * percentile
    lower = math.floor(pos)
    upper = math.ceil(pos)
    if lower == upper:
        return clean[lower]
    fraction = pos - lower
    return clean[lower] * (1.0 - fraction) + clean[upper] * fraction


def _median(values: list[Any]) -> float | None:
    clean = [float(value) for value in values if value is not None]
    return statistics.median(clean) if clean else None


def _latency_class(seconds: float | None) -> str:
    if seconds is None:
        return "unknown"
    if seconds <= 2:
        return "interactive"
    if seconds <= 10:
        return "near-interactive"
    if seconds <= 60:
        return "planning"
    if seconds <= 300:
        return "heavy-planning"
    return "batch/offline"


def _case_record(
    *,
    plant: dict[str, Any],
    base_scenario: dict[str, Any],
    case_name: str,
    scenario_path: str,
    profile: str,
    overrides: dict[str, Any],
    repetition: int,
    sample_interval_sec: float,
) -> dict[str, Any]:
    scenario = copy.deepcopy(base_scenario)
    scenario.update(PROFILES[profile])
    scenario.update(copy.deepcopy(overrides))

    process = psutil.Process(os.getpid())
    cpu_before = _proc_cpu_seconds(process)
    sampler = _PeakRSSSampler(sample_interval_sec)
    wall_started = time.perf_counter()
    sampler.start()
    try:
        result = aps.solve_auto(plant, scenario)
    finally:
        peak_rss_bytes = sampler.stop()
    wall_seconds = time.perf_counter() - wall_started
    cpu_seconds = max(0.0, _proc_cpu_seconds(process) - cpu_before)

    validation = result.kpis.get("validation")
    if not isinstance(validation, dict):
        validation = aps.validate_result(result, plant, scenario)

    kpis = result.kpis
    policy = kpis.get("policy_objective", {})
    wall = max(wall_seconds, 1e-12)
    logical_cores = psutil.cpu_count(logical=True) or 1
    effective_cores = cpu_seconds / wall
    model_size = kpis.get("model_size")
    if not isinstance(model_size, dict):
        model_size = {}

    return {
        "case": case_name,
        "scenario": scenario_path,
        "profile": profile,
        "objective_mode": scenario.get("objective_mode"),
        "repetition": repetition,
        "status": result.status,
        "success": result.success,
        "valid": bool(validation.get("valid")),
        "release_eligible": bool(validation.get("release_eligible", False)),
        "validator_errors": validation.get("errors", []),
        "engine": kpis.get("engine"),
        "engine_revision": kpis.get("engine_revision"),
        "lexicographic_optimal": kpis.get("lexicographic_optimal"),
        "lexicographic_stages": kpis.get("lexicographic_stages"),
        "mip_gap": result.mip_gap,
        "wall_seconds_including_validation": wall_seconds,
        "cpu_seconds_process": cpu_seconds,
        "effective_cpu_cores": effective_cores,
        "machine_cpu_fraction": effective_cores / float(logical_cores),
        "peak_rss_mib": peak_rss_bytes / (1024**2),
        "rss_samples": sampler.samples,
        "sample_interval_sec": sample_interval_sec,
        "workload": _workload_shape(scenario),
        "n_jobs": kpis.get("n_jobs"),
        "requested_batches": kpis.get("requested_batches"),
        "scheduled_jobs": kpis.get("scheduled_jobs"),
        "unscheduled_jobs": kpis.get("unscheduled_jobs"),
        "service_shortage_batches": policy.get(
            "total_service_shortage_batches"
        ),
        "max_shortage_ratio": policy.get("max_shortage_ratio"),
        "production_utility": policy.get("production_utility"),
        "total_tardiness_sec": policy.get(
            "total_tardiness_sec",
            kpis.get("total_tardiness_sec"),
        ),
        "sequence_setup_sec": policy.get(
            "sequence_setup_sec",
            kpis.get("sequence_setup_sec"),
        ),
        "makespan_sec": policy.get(
            "makespan_sec",
            kpis.get("makespan_sec"),
        ),
        "model_size": model_size,
        "solver_selection": kpis.get("solver_selection", {}),
        "hierarchical_local_search": kpis.get("hierarchical_local_search"),
        "hierarchical_pair_swap": kpis.get("hierarchical_pair_swap"),
        "large_neighborhood_search": kpis.get("large_neighborhood_search"),
    }


def _summary(records: list[dict[str, Any]]) -> dict[str, Any]:
    names = list(dict.fromkeys(str(row["case"]) for row in records))
    output: dict[str, Any] = {}
    for name in names:
        rows = [row for row in records if row["case"] == name]
        first = rows[0]
        wall = [float(row["wall_seconds_including_validation"]) for row in rows]
        cpu = [float(row["cpu_seconds_process"]) for row in rows]
        rss = [float(row["peak_rss_mib"]) for row in rows]
        cores = [float(row["effective_cpu_cores"]) for row in rows]
        model_rows = [
            row.get("model_size", {})
            for row in rows
            if isinstance(row.get("model_size"), dict)
        ]
        representative_model = next(
            (row for row in model_rows if row),
            {},
        )
        median_wall = _median(wall)
        output[name] = {
            "scenario": first["scenario"],
            "profile": first["profile"],
            "objective_mode": first["objective_mode"],
            "engine": first["engine"],
            "runs": len(rows),
            "valid_release_runs": sum(
                bool(row["valid"] and row["release_eligible"])
                for row in rows
            ),
            "fully_proven_runs": sum(
                bool(row.get("lexicographic_optimal"))
                or (
                    row.get("objective_mode") == "legacy_weighted"
                    and row.get("status") == "OPTIMAL"
                    and (
                        row.get("mip_gap") is None
                        or float(row["mip_gap"]) <= 1e-12
                    )
                )
                for row in rows
            ),
            "median_wall_seconds": median_wall,
            "p95_wall_seconds": _pctl(wall, 0.95),
            "median_cpu_seconds": _median(cpu),
            "median_effective_cpu_cores": _median(cores),
            "max_peak_rss_mib": max(rss) if rss else None,
            "latency_class": _latency_class(median_wall),
            "n_jobs": first.get("n_jobs"),
            "requested_batches": first.get("requested_batches"),
            "workload": first.get("workload"),
            "model_size": representative_model,
            "median_service_shortage_batches": _median(
                [row.get("service_shortage_batches") for row in rows]
            ),
            "median_tardiness_sec": _median(
                [row.get("total_tardiness_sec") for row in rows]
            ),
        }
    return output


def _fmt(value: Any, digits: int = 3) -> str:
    if value is None:
        return "-"
    if isinstance(value, float):
        return f"{value:.{digits}f}"
    return str(value)


def _markdown(payload: dict[str, Any]) -> str:
    lines = [
        "# Banbury APS runtime and compute-capacity benchmark",
        "",
        "Measured evidence for this exact commit/environment; not a factory SLA.",
        "",
        "## Hardware",
        "",
        "| Item | Value |",
        "|---|---|",
    ]
    for key, value in payload["metadata"]["machine"].items():
        if key == "packages":
            continue
        lines.append(f"| {key} | {value} |")
    lines += [
        "",
        "## Capacity summary",
        "",
        "| Case | Scenario | Profile | Engine | Jobs | Batches | Valid | Proven | Median wall (s) | p95 wall (s) | Median CPU (s) | Effective cores | Peak RSS (MiB) | Class |",
        "|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for name, row in payload["summary"].items():
        lines.append(
            f"| {name} | {row['scenario']} | {row['profile']} | "
            f"{row['engine']} | {_fmt(row['n_jobs'], 0)} | "
            f"{_fmt(row['requested_batches'], 0)} | "
            f"{row['valid_release_runs']}/{row['runs']} | "
            f"{row['fully_proven_runs']}/{row['runs']} | "
            f"{_fmt(row['median_wall_seconds'])} | "
            f"{_fmt(row['p95_wall_seconds'])} | "
            f"{_fmt(row['median_cpu_seconds'])} | "
            f"{_fmt(row['median_effective_cpu_cores'], 2)} | "
            f"{_fmt(row['max_peak_rss_mib'], 1)} | "
            f"{row['latency_class']} |"
        )
    lines += [
        "",
        "## Interpretation",
        "",
        "- `wall` is one complete `solve_auto(...)` call including its single release validation.",
        "- `CPU seconds / wall seconds` is reported as effective CPU cores used on average; it is observational, not a configured thread count.",
        "- `peak RSS` is sampled process resident memory and includes Python, SciPy/HiGHS, the model, search state and validation in the same process.",
        "- Exact-v5 model size is copied from `kpis.model_size` when available; hybrid rows may not have MILP variable/constraint counts.",
        "- Compare timings only when commit, scenario, profile, proof controls, hardware and dependency versions are recorded.",
        "- For capacity planning, use repeated runs and the p95 wall/peak-memory envelope with deployment headroom; do not size production from a single median.",
        "",
        "## Raw evidence",
        "",
        "See `capacity_benchmark.json` for workload shape, model size, proof stages, search diagnostics and every repetition.",
    ]
    return "\n".join(lines) + "\n"


def _load_matrix(path: Path) -> dict[str, Any]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("benchmark matrix must be a mapping")
    cases = data.get("cases")
    if not isinstance(cases, list) or not cases:
        raise ValueError("benchmark matrix requires a non-empty cases list")
    return data


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--matrix",
        type=Path,
        default=Path("benchmarks/runtime_matrix.yaml"),
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("artifacts/runtime-capacity"),
    )
    parser.add_argument(
        "--repetitions",
        type=int,
        default=None,
        help="Override per-case repetition counts.",
    )
    parser.add_argument(
        "--sample-interval-sec",
        type=float,
        default=0.05,
        help="RSS polling interval; default 50 ms.",
    )
    args = parser.parse_args()
    if args.repetitions is not None and args.repetitions < 1:
        parser.error("--repetitions must be >= 1")
    if args.sample_interval_sec <= 0:
        parser.error("--sample-interval-sec must be > 0")

    matrix_path = args.matrix if args.matrix.is_absolute() else ROOT / args.matrix
    matrix = _load_matrix(matrix_path)
    plant_path = Path(matrix.get("plant", "plant.yaml"))
    plant_path = plant_path if plant_path.is_absolute() else ROOT / plant_path
    plant = aps.load_yaml(plant_path)

    records: list[dict[str, Any]] = []
    for raw_case in matrix["cases"]:
        if not isinstance(raw_case, dict):
            raise ValueError("each benchmark case must be a mapping")
        name = str(raw_case.get("name", "")).strip()
        scenario_text = str(raw_case.get("scenario", "")).strip()
        profile = str(raw_case.get("profile", "")).strip()
        if not name or not scenario_text or profile not in PROFILES:
            raise ValueError(
                "each case requires name, scenario, and a valid profile; "
                f"valid profiles: {', '.join(PROFILES)}"
            )
        scenario_path = Path(scenario_text)
        resolved = scenario_path if scenario_path.is_absolute() else ROOT / scenario_path
        base = aps.load_yaml(resolved)
        overrides = raw_case.get("overrides", {})
        if not isinstance(overrides, dict):
            raise ValueError(f"case {name}: overrides must be a mapping")
        repetitions = (
            args.repetitions
            if args.repetitions is not None
            else int(raw_case.get("repetitions", matrix.get("repetitions", 3)))
        )
        if repetitions < 1:
            raise ValueError(f"case {name}: repetitions must be >= 1")
        for repetition in range(repetitions):
            records.append(
                _case_record(
                    plant=plant,
                    base_scenario=base,
                    case_name=name,
                    scenario_path=scenario_text,
                    profile=profile,
                    overrides=overrides,
                    repetition=repetition,
                    sample_interval_sec=args.sample_interval_sec,
                )
            )

    payload = {
        "metadata": {
            "created_at_utc": datetime.now(timezone.utc).isoformat(),
            "commit_sha": commit_sha(),
            "matrix": str(args.matrix),
            "plant": str(plant_path.relative_to(ROOT))
            if plant_path.is_relative_to(ROOT)
            else str(plant_path),
            "timing_scope": (
                "one solve_auto call including its single independent release validation"
            ),
            "resource_scope": (
                "current Python process; peak RSS sampled during each solve"
            ),
            "machine": _machine_metadata(),
        },
        "summary": _summary(records),
        "records": records,
    }

    output = args.output_dir if args.output_dir.is_absolute() else ROOT / args.output_dir
    output.mkdir(parents=True, exist_ok=True)
    (output / "capacity_benchmark.json").write_text(
        json.dumps(payload, indent=2) + "\n",
        encoding="utf-8",
    )
    (output / "CAPACITY_REPORT.md").write_text(
        _markdown(payload),
        encoding="utf-8",
    )
    print(json.dumps(payload["summary"], indent=2))


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Process-isolated runtime/capacity benchmark orchestrator.

Runs every case/repetition from benchmarks/runtime_matrix.yaml in a fresh Python
process, then aggregates resource and solver evidence into one report. This avoids
cross-case Python/native allocator retention contaminating peak-RSS comparisons.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from run_runtime_capacity_benchmark import _machine_metadata, _markdown, _summary
from run_solver_benchmark import PROFILES, commit_sha


def _load_matrix(path: Path) -> dict[str, Any]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("benchmark matrix must be a mapping")
    cases = data.get("cases")
    if not isinstance(cases, list) or not cases:
        raise ValueError("benchmark matrix requires a non-empty cases list")
    return data


def _solver_limit(case: dict[str, Any], base_default: float = 120.0) -> float:
    overrides = case.get("overrides", {})
    if isinstance(overrides, dict) and "solver_time_limit_sec" in overrides:
        return float(overrides["solver_time_limit_sec"])
    return float(base_default)


def _run_isolated(
    *,
    plant: str,
    case: dict[str, Any],
    repetition: int,
    sample_interval_sec: float,
    timeout_sec: float,
) -> dict[str, Any]:
    one_case = dict(case)
    one_case["repetitions"] = 1
    matrix = {
        "plant": plant,
        "repetitions": 1,
        "cases": [one_case],
    }
    with tempfile.TemporaryDirectory(prefix="banbury-capacity-") as tmp:
        tmp_path = Path(tmp)
        matrix_path = tmp_path / "matrix.yaml"
        output_dir = tmp_path / "out"
        matrix_path.write_text(
            yaml.safe_dump(matrix, sort_keys=False),
            encoding="utf-8",
        )
        command = [
            sys.executable,
            str(ROOT / "scripts" / "run_runtime_capacity_benchmark.py"),
            "--matrix",
            str(matrix_path),
            "--output-dir",
            str(output_dir),
            "--repetitions",
            "1",
            "--sample-interval-sec",
            str(sample_interval_sec),
        ]
        started = time.perf_counter()
        completed = subprocess.run(
            command,
            cwd=ROOT,
            text=True,
            capture_output=True,
            timeout=timeout_sec,
            check=False,
        )
        worker_wall = time.perf_counter() - started
        if completed.returncode != 0:
            raise RuntimeError(
                f"capacity worker failed for {case.get('name')!r} "
                f"repetition {repetition} with exit {completed.returncode}\n"
                f"stdout:\n{completed.stdout}\n"
                f"stderr:\n{completed.stderr}"
            )
        payload = json.loads(
            (output_dir / "capacity_benchmark.json").read_text(
                encoding="utf-8"
            )
        )
        rows = payload.get("records", [])
        if len(rows) != 1:
            raise RuntimeError(
                f"capacity worker returned {len(rows)} records; expected 1"
            )
        record = dict(rows[0])
        record["repetition"] = repetition
        record["process_isolated"] = True
        record["worker_wall_seconds_including_spawn"] = worker_wall
        return record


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
        help="Override all per-case repetition counts.",
    )
    parser.add_argument(
        "--sample-interval-sec",
        type=float,
        default=0.05,
    )
    parser.add_argument(
        "--worker-timeout-sec",
        type=float,
        default=None,
        help=(
            "Hard wall timeout for each fresh worker process. Default is "
            "max(300s, 3x solver_time_limit_sec)."
        ),
    )
    args = parser.parse_args()
    if args.repetitions is not None and args.repetitions < 1:
        parser.error("--repetitions must be >= 1")
    if args.sample_interval_sec <= 0:
        parser.error("--sample-interval-sec must be > 0")
    if args.worker_timeout_sec is not None and args.worker_timeout_sec <= 0:
        parser.error("--worker-timeout-sec must be > 0")

    matrix_path = args.matrix if args.matrix.is_absolute() else ROOT / args.matrix
    matrix = _load_matrix(matrix_path)
    plant = str(matrix.get("plant", "plant.yaml"))
    default_repetitions = int(matrix.get("repetitions", 3))
    if default_repetitions < 1:
        raise ValueError("matrix repetitions must be >= 1")

    records: list[dict[str, Any]] = []
    for raw_case in matrix["cases"]:
        if not isinstance(raw_case, dict):
            raise ValueError("each benchmark case must be a mapping")
        case = dict(raw_case)
        name = str(case.get("name", "")).strip()
        scenario = str(case.get("scenario", "")).strip()
        profile = str(case.get("profile", "")).strip()
        if not name or not scenario or profile not in PROFILES:
            raise ValueError(
                "each case requires name, scenario, and a valid profile; "
                f"valid profiles: {', '.join(PROFILES)}"
            )
        repetitions = (
            args.repetitions
            if args.repetitions is not None
            else int(case.get("repetitions", default_repetitions))
        )
        if repetitions < 1:
            raise ValueError(f"case {name}: repetitions must be >= 1")
        timeout = (
            float(args.worker_timeout_sec)
            if args.worker_timeout_sec is not None
            else max(300.0, 3.0 * _solver_limit(case))
        )
        for repetition in range(repetitions):
            records.append(
                _run_isolated(
                    plant=plant,
                    case=case,
                    repetition=repetition,
                    sample_interval_sec=args.sample_interval_sec,
                    timeout_sec=timeout,
                )
            )

    payload = {
        "metadata": {
            "created_at_utc": datetime.now(timezone.utc).isoformat(),
            "commit_sha": commit_sha(),
            "matrix": str(args.matrix),
            "plant": plant,
            "timing_scope": (
                "one solve_auto call including its single independent release validation"
            ),
            "resource_scope": (
                "fresh Python process per case/repetition; peak RSS sampled during solve"
            ),
            "process_isolated": True,
            "worker_spawn_time_recorded_separately": True,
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
    report = _markdown(payload)
    report += (
        "\n## Process isolation\n\n"
        "Every repetition in this aggregate was executed in a fresh Python process. "
        "`wall_seconds_including_validation` remains solver/validation scope; "
        "`worker_wall_seconds_including_spawn` in raw records additionally captures "
        "Python process startup, imports, input loading, solve, report write, and exit.\n"
    )
    (output / "CAPACITY_REPORT.md").write_text(report, encoding="utf-8")
    print(json.dumps(payload["summary"], indent=2))


if __name__ == "__main__":
    main()

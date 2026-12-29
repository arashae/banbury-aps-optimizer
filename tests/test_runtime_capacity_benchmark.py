import json
from pathlib import Path
import subprocess
import sys

import yaml

ROOT = Path(__file__).resolve().parents[1]


def test_runtime_capacity_matrix_records_compute_and_memory(tmp_path):
    matrix = tmp_path / "matrix.yaml"
    matrix.write_text(
        yaml.safe_dump(
            {
                "plant": "plant.yaml",
                "repetitions": 1,
                "cases": [
                    {
                        "name": "small_legacy_exact",
                        "scenario": "examples/scenario_small.yaml",
                        "profile": "legacy_exact",
                        "repetitions": 1,
                        "overrides": {
                            "solver_time_limit_sec": 60,
                            "mip_rel_gap": 0.0,
                        },
                    }
                ],
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    output = tmp_path / "capacity"
    completed = subprocess.run(
        [
            sys.executable,
            "scripts/run_runtime_capacity_matrix.py",
            "--matrix",
            str(matrix),
            "--output-dir",
            str(output),
            "--repetitions",
            "1",
            "--worker-timeout-sec",
            "120",
        ],
        cwd=ROOT,
        text=True,
        capture_output=True,
        timeout=180,
        check=True,
    )
    assert completed.stdout

    payload = json.loads(
        (output / "capacity_benchmark.json").read_text(encoding="utf-8")
    )
    assert (output / "CAPACITY_REPORT.md").exists()
    assert payload["metadata"]["process_isolated"] is True
    assert payload["metadata"]["machine"]["logical_cores"] >= 1
    assert payload["metadata"]["machine"]["total_ram_gib"] > 0

    record = payload["records"][0]
    assert record["process_isolated"] is True
    assert record["valid"] is True
    assert record["release_eligible"] is True
    assert record["wall_seconds_including_validation"] > 0
    assert record["worker_wall_seconds_including_spawn"] >= record[
        "wall_seconds_including_validation"
    ]
    assert record["cpu_seconds_process"] >= 0
    assert record["effective_cpu_cores"] >= 0
    assert record["peak_rss_mib"] > 0
    assert record["rss_samples"] >= 1
    assert record["n_jobs"] is not None
    assert record["requested_batches"] is not None
    assert record["workload"]["products_with_positive_demand"] > 0

    summary = payload["summary"]["small_legacy_exact"]
    assert summary["runs"] == 1
    assert summary["valid_release_runs"] == 1
    assert summary["median_wall_seconds"] > 0
    assert summary["max_peak_rss_mib"] > 0

import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def test_benchmark_runner_records_valid_exact_profile(tmp_path):
    output = tmp_path / "benchmark"
    command = [
        sys.executable,
        "scripts/run_solver_benchmark.py",
        "--scenario",
        "examples/scenario_small.yaml",
        "--profiles",
        "legacy_exact",
        "--repetitions",
        "1",
        "--output-dir",
        str(output),
    ]
    completed = subprocess.run(
        command, cwd=ROOT, text=True, capture_output=True, timeout=60, check=True
    )
    assert completed.stdout
    payload = json.loads((output / "benchmark.json").read_text(encoding="utf-8"))
    assert payload["metadata"]["profiles"] == ["legacy_exact"]
    assert payload["metadata"]["timing_scope"] == "solve_auto plus independent validation"
    record = payload["records"][0]
    assert record["objective_mode"] == "legacy_weighted"
    assert record["engine"] == "highs_milp_v2"
    assert record["valid"], record["validator_errors"]
    assert (output / "BENCHMARK_REPORT.md").exists()


def test_benchmark_runner_separates_lns_profile(tmp_path):
    output = tmp_path / "benchmark-lns"
    command = [
        sys.executable,
        "scripts/run_solver_benchmark.py",
        "--scenario",
        "examples/scenario_small.yaml",
        "--profiles",
        "hierarchical_base,hierarchical_lns",
        "--repetitions",
        "1",
        "--output-dir",
        str(output),
    ]
    subprocess.run(command, cwd=ROOT, text=True, capture_output=True, timeout=60, check=True)
    payload = json.loads((output / "benchmark.json").read_text(encoding="utf-8"))
    records = {row["profile"]: row for row in payload["records"]}
    assert records["hierarchical_base"]["valid"]
    assert records["hierarchical_lns"]["valid"]
    assert records["hierarchical_base"]["large_neighborhood_search"] is None
    assert records["hierarchical_lns"]["large_neighborhood_search"]["acceptance"].startswith(
        "strictly policy-safe"
    )

import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def _run(tmp_path, profiles: str, name: str = "benchmark"):
    output = tmp_path / name
    command = [
        sys.executable,
        "scripts/run_solver_benchmark.py",
        "--scenario",
        "examples/scenario_small.yaml",
        "--profiles",
        profiles,
        "--repetitions",
        "1",
        "--output-dir",
        str(output),
    ]
    completed = subprocess.run(
        command,
        cwd=ROOT,
        text=True,
        capture_output=True,
        timeout=120,
        check=True,
    )
    assert completed.stdout
    payload = json.loads(
        (output / "benchmark.json").read_text(encoding="utf-8")
    )
    assert (output / "BENCHMARK_REPORT.md").exists()
    assert (
        payload["metadata"]["primary_shortage_metric"]
        == "policy_objective.total_service_shortage_batches"
    )
    return output, payload


def test_benchmark_runner_records_valid_legacy_exact_profile(tmp_path):
    _, payload = _run(tmp_path, "legacy_exact")
    assert payload["metadata"]["profiles"] == ["legacy_exact"]
    assert payload["metadata"]["timing_scope"] == (
        "one solve_auto call including its single independent release validation"
    )
    record = payload["records"][0]
    assert record["objective_mode"] == "legacy_weighted"
    assert record["engine"] == "highs_milp_v2"
    assert record["valid"], record["validator_errors"]
    assert record["release_eligible"] is True
    assert record["service_shortage_batches"] == record["policy_objective"][
        "total_service_shortage_batches"
    ]
    assert payload["summary"]["legacy_exact"]["fully_proven_runs"] == 1


def test_benchmark_runner_records_exact_v5_stage_proof(tmp_path):
    _, payload = _run(tmp_path, "hierarchical_exact", "benchmark-v5")
    record = payload["records"][0]
    assert record["objective_mode"] == "hierarchical_v3"
    assert record["engine"] == "highs_lexicographic_v5"
    assert record["valid"], record["validator_errors"]
    assert record["release_eligible"] is True
    assert record["lexicographic_optimal"] is True
    assert record["lexicographic_stages"]
    assert all(
        stage["proven_optimal"] for stage in record["lexicographic_stages"]
    )
    assert record["lexicographic_proof_contract"]["allow_approximate"] is False
    assert record["service_shortage_batches"] == record["policy_objective"][
        "total_service_shortage_batches"
    ]
    assert payload["summary"]["hierarchical_exact"][
        "median_service_shortage_batches"
    ] == record["service_shortage_batches"]
    assert payload["summary"]["hierarchical_exact"]["fully_proven_runs"] == 1


def test_benchmark_runner_separates_hybrid_base_and_lns_profile(tmp_path):
    _, payload = _run(
        tmp_path,
        "hierarchical_base,hierarchical_lns",
        "benchmark-lns",
    )
    records = {row["profile"]: row for row in payload["records"]}
    assert records["hierarchical_base"]["valid"]
    assert records["hierarchical_lns"]["valid"]
    assert records["hierarchical_base"]["release_eligible"]
    assert records["hierarchical_lns"]["release_eligible"]
    assert records["hierarchical_base"]["engine"] != "highs_lexicographic_v5"
    assert records["hierarchical_lns"]["engine"] != "highs_lexicographic_v5"
    assert records["hierarchical_base"]["large_neighborhood_search"] is None
    assert records["hierarchical_lns"]["large_neighborhood_search"][
        "acceptance"
    ].startswith("strictly policy-safe")

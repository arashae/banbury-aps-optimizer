from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from banbury_aps.core import SolveResult
from banbury_aps.lns import _mutable_ids
from banbury_aps.validation import validate_result


def test_lns_never_selects_explicitly_frozen_job_for_destruction():
    base = SolveResult(
        status="OK", success=True, objective=0, mip_gap=None, solve_seconds=0,
        message="", schedule=[
            {"job_id": "FROZEN", "machine": "A", "fixed": False},
            {"job_id": "MOVABLE", "machine": "A", "fixed": False},
        ], unscheduled=[], kpis={},
    )
    assert _mutable_ids(base, {"fixed_jobs": {"FROZEN": {"machine": "A", "start_sec": 0}}}) == ["MOVABLE"]


def test_validator_returns_structured_error_for_malformed_schedule_row():
    result = SolveResult(
        status="BAD", success=False, objective=None, mip_gap=None, solve_seconds=0,
        message="", schedule=[{"machine": "A"}], unscheduled=[], kpis={},
    )
    plant = {"machines": {"A": {}}, "compounds": {}, "routes": {}, "rules": {}}
    scenario = {"horizon_sec": 100, "shifts": {"A": [{"start_sec": 0, "end_sec": 100}]}}
    report = validate_result(result, plant, scenario)
    assert not report["valid"]
    assert any(error["rule"] == "scheduled_job_id_missing" for error in report["errors"])

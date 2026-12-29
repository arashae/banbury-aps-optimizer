from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from banbury_aps.core import SolveResult
from banbury_aps.exact import (
    _apply_lexicographic_proof_contract,
    _normalize_lexicographic_result_semantics,
)


def test_strict_proof_mode_rejects_nonzero_requested_mip_gap():
    with pytest.raises(ValueError, match="requires allow_approximate"):
        _apply_lexicographic_proof_contract(
            {
                "allow_approximate_lexicographic_proof": False,
                "lexicographic_mip_rel_gap": 0.01,
            }
        )


def test_strict_proof_mode_rejects_loose_proof_threshold():
    with pytest.raises(ValueError, match="strict numerical tolerance"):
        _apply_lexicographic_proof_contract(
            {
                "allow_approximate_lexicographic_proof": False,
                "lexicographic_mip_rel_gap": 0.0,
                "lexicographic_proof_gap": 0.01,
            }
        )


def test_approximate_opt_in_defaults_proof_gap_to_requested_gap():
    configured = _apply_lexicographic_proof_contract(
        {
            "allow_approximate_lexicographic_proof": True,
            "lexicographic_mip_rel_gap": 0.02,
        }
    )
    assert configured["lexicographic_mip_rel_gap"] == pytest.approx(0.02)
    assert configured["lexicographic_proof_gap"] == pytest.approx(0.02)


def test_negative_proof_controls_fail_fast():
    for key in (
        "lexicographic_mip_rel_gap",
        "lexicographic_proof_gap",
        "lexicographic_fix_tolerance",
    ):
        with pytest.raises(ValueError):
            _apply_lexicographic_proof_contract({key: -1.0})


def _closed_result(gap: float) -> SolveResult:
    return SolveResult(
        status="OPTIMAL_LEXICOGRAPHIC",
        success=True,
        objective=1.0,
        mip_gap=gap,
        solve_seconds=1.0,
        message="all stages closed",
        schedule=[],
        unscheduled=[],
        kpis={
            "lexicographic_optimal": True,
            "lexicographic_stages": [
                {
                    "stage": 1,
                    "name": "total_service_shortage_batches",
                    "mip_gap": gap,
                    "proven_optimal": True,
                }
            ],
        },
    )


def test_strict_closed_result_retains_exact_optimal_status():
    result = _normalize_lexicographic_result_semantics(
        _closed_result(0.0),
        {"allow_approximate_lexicographic_proof": False},
    )
    assert result.status == "OPTIMAL_LEXICOGRAPHIC"
    assert result.kpis["lexicographic_optimal"] is True
    assert result.kpis["lexicographic_exact_optimal"] is True
    assert result.kpis["lexicographic_approximate_closed"] is False
    stage = result.kpis["lexicographic_stages"][0]
    assert stage["proven_optimal"] is True
    assert stage["exact_proven_optimal"] is True


def test_approximate_closed_result_never_claims_exact_optimality():
    result = _normalize_lexicographic_result_semantics(
        _closed_result(0.02),
        {"allow_approximate_lexicographic_proof": True},
    )
    assert result.status == "APPROXIMATE_LEXICOGRAPHIC_CLOSED"
    assert result.kpis["lexicographic_optimal"] is False
    assert result.kpis["lexicographic_exact_optimal"] is False
    assert result.kpis["lexicographic_approximate_closed"] is True
    stage = result.kpis["lexicographic_stages"][0]
    assert stage["closed_under_configured_gap"] is True
    assert stage["proven_optimal"] is False
    assert stage["exact_proven_optimal"] is False


def test_approximate_permission_does_not_discard_an_exact_zero_gap_proof():
    result = _normalize_lexicographic_result_semantics(
        _closed_result(0.0),
        {"allow_approximate_lexicographic_proof": True},
    )
    assert result.status == "OPTIMAL_LEXICOGRAPHIC"
    assert result.kpis["lexicographic_optimal"] is True
    assert result.kpis["lexicographic_exact_optimal"] is True
    assert result.kpis["lexicographic_approximate_closed"] is False
    stage = result.kpis["lexicographic_stages"][0]
    assert stage["closed_under_configured_gap"] is True
    assert stage["proven_optimal"] is True
    assert stage["exact_proven_optimal"] is True

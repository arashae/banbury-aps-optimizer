from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from banbury_aps.exact import _apply_lexicographic_proof_contract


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

"""Constraint-by-constraint verification of the model, as a permanent test.

The probes live in ``scripts/verify_model_constraints.py`` so they can also be run
as a report. This module runs them for every engine and asserts the outcome, so a
regression in one constraint cannot hide behind an aggregate pass.

Statuses:

``enforced``
    The probe made the constraint reachable, tried to break it, and the solver
    respected it.
``refused``
    The engine named the missing rule and declined the case. Correct behaviour,
    but it means the plant cannot use that engine for that input yet.
``vacuous``
    The precondition never occurs. Not a pass: the constraint is untested.
``absent``
    The precondition occurs and the answer is wrong. This always fails the build.

Two probes are known plant-data gaps rather than code defects, so they are
asserted explicitly instead of being ignored. Fixing either one fails this test
on purpose, to force the list to be updated.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from verify_model_constraints import (  # noqa: E402
    ABSENT,
    ENFORCED,
    PROBES,
    REFUSED,
    VACUOUS,
    _run_probe,
    probe_end_to_end,
    Probe,
)

ENGINES = ("v5", "v6", "heuristic")

# Gaps in the shipped plant data, not in the solver. Both are documented in
# docs/MODEL_V7_COMPLETE_EN.md as open plant questions.
KNOWN_PLANT_GAPS = {
    19: "CQR/900 compounds appear in no route",
    20: "the bladder route does not end in a Final compound",
}


def _probe(number: int):
    for item in PROBES:
        if item.number == number:
            return item
    raise AssertionError(f"no probe numbered {number}")


@pytest.mark.parametrize("engine", ENGINES)
@pytest.mark.parametrize("number", [p.number for p in PROBES])
def test_no_constraint_is_silently_violated(engine, number):
    result = _run_probe(_probe(number), engine)
    if result.number in KNOWN_PLANT_GAPS:
        assert result.status == ABSENT, (
            f"probe #{result.number} was expected to stay a known plant gap "
            f"({KNOWN_PLANT_GAPS[result.number]}) but now reports {result.status}: "
            f"{result.detail}. Update KNOWN_PLANT_GAPS in this test."
        )
        return
    assert result.status != ABSENT, (
        f"#{result.number} {result.name} on {engine}: {result.detail}"
    )


@pytest.mark.parametrize("engine", ENGINES)
def test_end_to_end_is_clean_or_refused(engine):
    result = _run_probe(
        Probe(number=0, name="End-to-end on the shipped plant", run=probe_end_to_end),
        engine,
    )
    assert result.status in {ENFORCED, REFUSED}, (
        f"end-to-end on the shipped plant via {engine}: {result.detail}"
    )


@pytest.mark.parametrize("engine", ("v5", "heuristic"))
@pytest.mark.parametrize("number", [p.number for p in PROBES])
def test_complete_engines_enforce_or_reach_every_constraint(engine, number):
    """v5 and the heuristic implement the whole rule set, so nothing may be skipped.

    A ``vacuous`` result here means the probe stopped exercising a rule that the
    engine does implement, which would let a regression pass unnoticed.
    """
    result = _run_probe(_probe(number), engine)
    if result.number in KNOWN_PLANT_GAPS:
        return
    assert result.status == ENFORCED, (
        f"#{result.number} {result.name} on {engine} reported {result.status}: "
        f"{result.detail}"
    )


def test_special_final_separation_is_not_implemented_by_exact_v6():
    """exact v6 must refuse a multi-lot special final rather than pack the lots.

    Without this constraint v6 returned four GIKUW lots 140 seconds apart, which
    breaks the plant's 120-minute separation rule while still honouring the
    8-batch cap.
    """
    from verify_model_constraints import solve_with, tiny_plant, tiny_scenario

    plant = tiny_plant()
    scenario = tiny_scenario(demand_by_product={"IKU": 30})
    scenario["engine"] = "exact_v6"
    scenario["objective_mode"] = "hierarchical_v4"
    with pytest.raises(ValueError) as excinfo:
        solve_with("v6", plant, scenario)
    message = str(excinfo.value)
    assert "special-final minimum separation" in message
    assert "7200" in message

    # A single lot needs no separation, so the same engine must still accept it.
    single = tiny_scenario(demand_by_product={"IKU": 4})
    single["engine"] = "exact_v6"
    single["objective_mode"] = "hierarchical_v4"
    result = solve_with("v6", plant, single)
    assert result.success
    lots = [r for r in result.schedule if r["compound"] == "GIKUW"]
    assert len(lots) <= 1


def test_probe_suite_has_no_duplicate_numbers_or_names():
    numbers = [p.number for p in PROBES]
    names = [p.name for p in PROBES]
    assert len(set(numbers)) == len(numbers)
    assert len(set(names)) == len(names)
    assert set(KNOWN_PLANT_GAPS) <= set(numbers)
    assert {ABSENT, ENFORCED, REFUSED, VACUOUS}

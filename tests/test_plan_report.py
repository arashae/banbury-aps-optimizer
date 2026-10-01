"""The plan report must report the run, not a hand-written version of it.

The failure this guards against is subtle: a report is a snapshot, so it keeps
looking right after the model changes. These tests read the workbook back and
compare it against a fresh solve, so a silent divergence fails the build.
"""

from __future__ import annotations

import sys
from pathlib import Path

import openpyxl
import pytest

import banbury_aps as o
from scripts.build_plan_report import main as build_report

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def report(tmp_path_factory) -> Path:
    out = tmp_path_factory.mktemp("report") / "plan.xlsx"
    build_report([str(ROOT / "examples" / "scenario_real_day.yaml"), str(out)])
    assert out.exists() and out.stat().st_size > 0
    return out


@pytest.fixture(scope="module")
def sheets(report):
    return openpyxl.load_workbook(report, data_only=True)


def _rows(sheet):
    """Body rows below the header, as lists.

    Data rows fill at least two columns; the explanatory notes underneath fill
    only the first, so requiring a second cell excludes them.
    """
    body = []
    for row in sheet.iter_rows(min_row=5, values_only=True):
        if row[0] is not None and row[1] is not None:
            body.append(list(row))
    return body


def test_every_review_question_gets_a_sheet(sheets):
    names = " ".join(sheets.sheetnames)
    for needed in (
        "Demand",
        "Opening stock",
        "Calendar",
        "parameters",
        "Routes",
        "Rules",
        "Schedule",
        "Delivered",
        "Material balance",
        "Constraint",
        "Open items",
    ):
        assert needed in names, f"no sheet covers {needed}"


def test_demand_sheet_matches_the_scenario(sheets):
    scenario = o.load_yaml(ROOT / "examples" / "scenario_real_day.yaml")
    rows = _rows(sheets["1 Demand in"])
    assert len(rows) == len(scenario["demand_by_product"])
    for row in rows:
        product = row[0]
        assert int(row[4]) == int(scenario["demand_by_product"][product])


def test_material_balance_sums_demand_across_every_route_stage(sheets):
    """Each stage of a route needs the product's full batch count."""
    scenario = o.load_yaml(ROOT / "examples" / "scenario_real_day.yaml")
    plant = o.load_yaml(ROOT / "plant.yaml")
    rows = {r[0]: r for r in _rows(sheets["10 Material balance"])}

    for product, demand in scenario["demand_by_product"].items():
        for compound in plant["routes"][product]:
            assert compound in rows, f"{compound} missing from the material balance"
            assert int(rows[compound][2]) >= int(demand)


def test_gap_column_agrees_with_produced_and_net_need(sheets):
    for row in _rows(sheets["10 Material balance"]):
        net_need, produced, gap = int(row[4]), int(row[5]), int(row[7])
        assert gap == max(0, net_need - produced), row


def test_delivery_shortfall_agrees_with_a_fresh_solve(sheets):
    """The headline number must come from the run, so recompute it here."""
    plant = o.load_yaml(ROOT / "plant.yaml")
    scenario = dict(o.load_yaml(ROOT / "examples" / "scenario_real_day.yaml"))
    scenario["solver_time_limit_sec"] = 180
    result = o.solve(plant, scenario)

    produced: dict = {}
    for row in result.schedule:
        produced[row["compound"]] = produced.get(row["compound"], 0) + int(
            row["qty_batches"]
        )

    reported = {r[0]: r for r in _rows(sheets["9 Delivered vs not"])}
    assert reported, "delivery sheet is empty"
    for product, demand in scenario["demand_by_product"].items():
        final = plant["routes"][product][-1]
        opening = int(scenario["usable_inventory"].get(final, 0) or 0)
        shortfall = max(0, int(demand) - (produced.get(final, 0) + opening))
        assert int(reported[product][8]) == shortfall, product


def test_schedule_sheet_agrees_with_a_fresh_solve(sheets):
    plant = o.load_yaml(ROOT / "plant.yaml")
    scenario = dict(o.load_yaml(ROOT / "examples" / "scenario_real_day.yaml"))
    scenario["solver_time_limit_sec"] = 180
    result = o.solve(plant, scenario)

    rows = _rows(sheets["8 Schedule out"])
    # The workbook holds every scheduled row, plus the KPI block below it.
    assert len(rows) >= len(result.schedule)
    starts = sorted(
        (str(r[0]), str(r[1]), float(r[6]), float(r[7])) for r in rows[: len(result.schedule)]
    )
    expected = sorted(
        (str(r["machine"]), str(r["compound"]), float(r["start_sec"]), float(r["end_sec"]))
        for r in result.schedule
    )
    assert starts == expected


def test_every_constraint_carries_a_verdict_per_engine(sheets):
    sys.path.insert(0, str(ROOT / "scripts"))
    import verify_model_constraints as v

    rows = _rows(sheets["11 Constraint status"])
    assert len(rows) == len(v.PROBES)
    allowed = {v.ENFORCED, v.REFUSED, v.VACUOUS, v.ABSENT}
    for row in rows:
        for column in (2, 4, 6):
            assert row[column] in allowed, f"constraint {row[0]} column {column}: {row[column]!r}"
            assert str(row[column + 1]).strip(), f"constraint {row[0]} has no detail"


def test_known_data_gaps_are_still_listed_as_open(sheets):
    """Fixing a plant-data gap must fail this test until the list is updated."""
    text = " ".join(
        str(c.value)
        for name in sheets.sheetnames
        for row in sheets[name].iter_rows()
        for c in row
        if c.value is not None
    )
    for item in ("CQR", "900", "MSL", "WHITE", "BHLVX"):
        assert item in text, f"{item} gap disappeared from the open items sheet"

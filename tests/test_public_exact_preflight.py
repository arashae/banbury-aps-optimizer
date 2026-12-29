from __future__ import annotations

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import banbury_aps as aps
import optimizer


def test_public_exact_solve_uses_combined_lot_policy_preflight(monkeypatch):
    plant = optimizer.load_yaml(ROOT / "plant.yaml")
    scenario = {
        "horizon_sec": 10000,
        "default_due_sec": 10000,
        "allow_unmet": True,
        "objective_mode": "hierarchical_v3",
        "shifts": {
            "A": [{"start_sec": 0, "end_sec": 10000}],
            "B": [{"start_sec": 0, "end_sec": 10000}],
            "C": [{"start_sec": 0, "end_sec": 10000}],
        },
        "machine_downtime": {"A": [], "B": [], "C": []},
        "demand_by_product": {},
        "usable_inventory": {},
        "direct_requirements": {},
        "release_by_compound_sec": {},
        "line_rework_requested": {},
        "main_compound_planned_batches": {},
        "blocked_compounds": [],
        "due_by_product_sec": {},
        "product_priority": {},
        "fixed_jobs": {},
        "lot_sizing_policy": {"enabled": "false"},
    }

    backend_called = False

    def fake_exact(_plant, _scenario):
        nonlocal backend_called
        backend_called = True
        raise AssertionError("exact backend must not run for invalid public input")

    monkeypatch.setattr(aps, "_exact_solve", fake_exact)

    try:
        aps.solve(plant, scenario)
    except ValueError as exc:
        assert "lot_sizing_policy_enabled" in str(exc)
    else:
        raise AssertionError("invalid lot_sizing_policy must fail before exact solve")

    assert not backend_called

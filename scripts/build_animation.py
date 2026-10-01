"""Rebuild the embedded DATA blob in animation/index.html from a fresh solve.

The animation is a single self-contained HTML file: everything above the
``const DATA=`` line is hand-written presentation code, and that line holds the
solver's actual output. This script re-solves the scenario, checks the result
with the repo's own validator, and splices the numbers back in. Re-running it is
idempotent, so the page can always be rebuilt from source instead of being
hand-edited.

    python scripts/build_animation.py
    python scripts/build_animation.py --scenario examples/scenario_real_day.yaml
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import yaml  # noqa: E402

from banbury_aps.api import generate_jobs, validate_result  # noqa: E402
from optimizer import solve_auto  # noqa: E402

TARGET = ROOT / "animation" / "index.html"
MARKER = "const DATA="
# Plant metadata that never changes between runs; preserved verbatim on rebuild.
STATIC_KEYS = ("factoryCompounds", "factoryRoutes", "routes", "compounds")


def splice(html: str, data: Dict[str, Any]) -> str:
    """Replace the object literal after MARKER, keeping everything else intact."""
    start = html.index(MARKER) + len(MARKER)
    depth, in_str, esc = 0, False, False
    for i, ch in enumerate(html[start:], start=start):
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                blob = json.dumps(data, ensure_ascii=False,
                                  separators=(",", ":"), sort_keys=False)
                return html[:start] + blob + html[i + 1:]
    raise SystemExit("could not find the end of the DATA literal")


def extract(html: str) -> Dict[str, Any]:
    start = html.index(MARKER) + len(MARKER)
    depth, in_str, esc = 0, False, False
    for i, ch in enumerate(html[start:], start=start):
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return json.loads(html[start:i + 1])
    raise SystemExit("could not find the end of the DATA literal")


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True,
                          text=True, check=True).stdout.strip()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--scenario", default="examples/scenario_real_day.yaml",
                    help="scenario to solve (default: the real one-day scenario)")
    args = ap.parse_args()

    plant = yaml.safe_load((ROOT / "plant.yaml").read_text(encoding="utf-8"))
    scenario_path = ROOT / args.scenario
    scenario = yaml.safe_load(scenario_path.read_text(encoding="utf-8"))

    result = solve_auto(plant, scenario)
    report = validate_result(result, plant, scenario)
    print(f"engine    : {result.kpis.get('engine')}")
    print(f"status    : {result.status}")
    print(f"validator : valid={report['valid']} errors={report['error_count']}")

    if not report["valid"] or report["error_count"]:
        print("refusing to publish: the schedule does not validate")
        for err in report.get("errors", [])[:10]:
            print(f"  - {err}")
        return 1

    rel = args.scenario.replace("\\", "/")
    horizon = int(scenario["horizon_sec"])
    due = int(scenario.get("default_due_sec", horizon))
    demand = {k: int(v) for k, v in scenario["demand_by_product"].items()
              if int(v) > 0}
    inventory = scenario.get("usable_inventory") or {}

    # The axis has to reach past the last delivery-ready moment, otherwise the
    # ageing lane clips the slowest product. Round up to a whole 4 h tick.
    latest = max((float(r["ready_after_age_sec"]) for r in result.schedule),
                 default=float(horizon))
    display_end = max(horizon,
                      int(-(-latest // (4 * 3600))) * 4 * 3600)

    requirements = {
        p: [{"code": c, "gross": q, "used": int(inventory.get(c, 0)),
             "net": q - int(inventory.get(c, 0))}
            for c in plant["routes"][p]]
        for p, q in demand.items()
    }

    scheduled = {r["job_id"] for r in result.schedule}
    jobs = [{"id": j.id, "compound": j.compound, "qty": j.qty,
             "product": j.product, "lot": 1, "scheduled": j.id in scheduled}
            for j in generate_jobs(plant, scenario)[0]]

    html = TARGET.read_text(encoding="utf-8")
    data = extract(html)
    previous_static = {k: data[k] for k in STATIC_KEYS if k in data}

    data.update({
        "demand": demand,
        "shifts": scenario["shifts"],
        "requirements": requirements,
        "jobs": jobs,
        "schedule": result.schedule,
        "source": {
            "branch": git("rev-parse", "--abbrev-ref", "HEAD"),
            "commit": git("rev-parse", "HEAD"),
            "scenario": rel,
            "run_due_sec": due,
            "run_horizon_sec": horizon,
            "display_end_sec": display_end,
        },
    })

    for key, value in previous_static.items():
        data.setdefault(key, value)

    TARGET.write_text(splice(html, data), encoding="utf-8")

    finals = [r for r in result.schedule if r["type"] == "Final"]
    per_product = {}
    mixed_by_due = {}
    for r in finals:
        per_product[r["product"]] = per_product.get(r["product"], 0) + r["qty_batches"]
        if float(r["end_sec"]) <= due:
            mixed_by_due[r["product"]] = mixed_by_due.get(r["product"], 0) + r["qty_batches"]
    starved = [p for p in demand if per_product.get(p, 0) == 0]
    windows = len(scenario["shifts"].get("A", []))

    print(f"\nscenario  : {rel}")
    print(f"horizon   : {horizon} s, due {due} s, {windows} production windows")
    print(f"mixed     : " + "  ".join(
        f"{p} {per_product.get(p, 0)}/{demand[p]}" for p in demand))
    print(f"by due    : " + "  ".join(
        f"{p} {mixed_by_due.get(p, 0)}/{demand[p]}" for p in demand))
    for p in starved:
        stages = len(plant["routes"].get(p, []))
        print(f"  ! {p} not produced: {stages} stages but only "
              f"{windows} mixing windows")
    print(f"total     : {sum(per_product.values())}/{sum(demand.values())} "
          f"final batches mixed, {sum(mixed_by_due.values())} by the due date")
    print(f"wrote     : {TARGET.relative_to(ROOT)} ({TARGET.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
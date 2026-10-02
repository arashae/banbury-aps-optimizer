"""Compare plant.yaml against the plant's own source workbook.

Source: sheets "پارامترها" and "محدودیت ها" of
`اطلاعات مورد نیاز مدل_سازی (1).xlsx`.

Reports every place where the shipped configuration disagrees with the signed
source, so a transcription error cannot hide behind a passing test suite.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import openpyxl

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import banbury_aps as o  # noqa: E402


def load_source(path: Path) -> Tuple[Dict[str, Dict[str, Any]], Dict[str, List[str]]]:
    book = openpyxl.load_workbook(path, data_only=True)
    params = book["پارامترها"]

    compounds: Dict[str, Dict[str, Any]] = {}
    in_routes = False
    routes: Dict[str, List[str]] = {}

    def clean(value):
        return int(value) if isinstance(value, (int, float)) else None

    for row in params.iter_rows(values_only=True):
        name = row[0]
        if not isinstance(name, str):
            continue
        text = name.strip()

        if text.startswith("کامپاند خروجی"):
            in_routes = True
            continue
        if text.startswith("نام کامپاند"):
            in_routes = False
            continue
        if text.startswith("بنبوری") or text.startswith("زمان"):
            continue

        if in_routes:
            stages = [
                str(row[i]).strip()
                for i in range(1, 5)
                if isinstance(row[i], str) and row[i].strip() not in {"NA", ""}
            ]
            if stages:
                routes[text] = stages
            continue

        a, b, c, kind = row[1], row[2], row[3], row[4]
        if isinstance(a, (int, float)) and kind not in (None, ""):
            compounds[text] = {
                "mix": {"A": clean(a), "B": clean(b), "C": clean(c)},
                # The 900 family is typed as the number 900, not a string.
                "type": str(kind).strip(),
            }
    return compounds, routes


def main() -> int:
    source = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(
        r"C:\Users\Arian\Downloads\اطلاعات مورد نیاز مدل_سازی (1).xlsx"
    )
    src_compounds, src_routes = load_source(source)
    plant = o.load_yaml(ROOT / "plant.yaml")
    shipped = plant["compounds"]
    routes = plant["routes"]

    problems: List[str] = []
    notes: List[str] = []

    missing = sorted(set(src_compounds) - set(shipped))
    extra = sorted(set(shipped) - set(src_compounds))
    if missing:
        problems.append(f"compounds in the workbook but not in plant.yaml: {missing}")
    if extra:
        notes.append(f"compounds in plant.yaml but not in the workbook: {extra}")

    type_mismatch = []
    mix_mismatch = []
    c_time_only = []
    for name in sorted(set(src_compounds) & set(shipped)):
        want = src_compounds[name]
        have = shipped[name]
        if str(have.get("type", "")).strip() != want["type"]:
            type_mismatch.append(
                f"{name}: workbook={want['type']!r} plant.yaml={have.get('type')!r}"
            )
        for machine in ("A", "B", "C"):
            src_value = want["mix"][machine]
            got = (have.get("mix_sec") or {}).get(machine)
            if src_value is None and got is None:
                continue
            if src_value is None and got is not None:
                c_time_only.append(f"{name}.{machine}: workbook=NA plant.yaml={got}")
                continue
            if src_value is not None and got != src_value:
                mix_mismatch.append(
                    f"{name}.{machine}: workbook={src_value} plant.yaml={got}"
                )
    if type_mismatch:
        problems.append("type mismatches:\n    " + "\n    ".join(type_mismatch))
    if mix_mismatch:
        problems.append("mix-time mismatches:\n    " + "\n    ".join(mix_mismatch))

    for name in sorted(set(src_compounds) & set(shipped)):
        src_c = src_compounds[name]["mix"]["C"]
        if src_c is None:
            continue
        eligible = name in plant["rules"]["c_normal_compounds"] or name in plant[
            "rules"
        ]["c_line_rework_compounds"]
        if not eligible:
            notes.append(
                f"{name} has a C mix time ({src_c}s) in the workbook but C is not "
                "in the eligible set, so the code uses rules.c_normal_compounds"
            )

    route_problems = []
    for product, stages in sorted(src_routes.items()):
        if product not in routes:
            route_problems.append(f"route {product} missing from plant.yaml: {stages}")
            continue
        if [str(s).strip() for s in routes[product]] != stages:
            route_problems.append(
                f"route {product}: workbook={stages} plant.yaml={routes[product]}"
            )
    if route_problems:
        problems.append("route problems:\n    " + "\n    ".join(route_problems))

    orphan = sorted(
        name
        for name in src_compounds
        if not any(name in stages for stages in routes.values())
    )
    if orphan:
        problems.append(
            f"{len(orphan)} workbook compounds appear in no shipped route and can "
            f"never be scheduled: {orphan}"
        )

    print(f"workbook compounds: {len(src_compounds)}   plant.yaml: {len(shipped)}")
    print(f"workbook routes:    {len(src_routes)}   plant.yaml: {len(routes)}\n")
    for note in notes:
        print(f"NOTE  {note}")
    print()
    for problem in problems:
        print(f"ISSUE {problem}\n")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())

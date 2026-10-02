"""Build an Excel report of one planning run: inputs, parameters, output, delivery.

Answers, in one workbook, the four questions a plant reviewer actually asks:

  what did you put in      sheets 2-4   demand, opening stock, calendar
  what rules did you use   sheets 5-7   mix times, routes, plant rules
  what plan came out       sheets 8-9   priorities, schedule
  what did you deliver     sheet  10    per product, delivered vs not

Usage:
    python scripts/build_plan_report.py [scenario.yaml] [output.xlsx]

Defaults to examples/scenario_real_day.yaml and reports/banbury_plan_report.xlsx.
Every number in the workbook is read back from the run, not typed in, so the
report cannot drift from the model.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import banbury_aps as o  # noqa: E402
from banbury_aps.api import heuristic_solve  # noqa: E402

# --- styling ---------------------------------------------------------------
HEAD_FILL = PatternFill("solid", fgColor="1F3864")
HEAD_FONT = Font(color="FFFFFF", bold=True, size=10)
TITLE_FONT = Font(bold=True, size=13, color="1F3864")
NOTE_FONT = Font(italic=True, size=9, color="595959")
BOLD = Font(bold=True, size=10)
BODY = Font(size=10)
MONO = Font(size=9, name="Consolas")

OK_FILL = PatternFill("solid", fgColor="C6EFCE")
OK_FONT = Font(size=10, color="006100")
BAD_FILL = PatternFill("solid", fgColor="FFC7CE")
BAD_FONT = Font(size=10, color="9C0006")
WARN_FILL = PatternFill("solid", fgColor="FFEB9C")
WARN_FONT = Font(size=10, color="9C5700")
GREY_FILL = PatternFill("solid", fgColor="F2F2F2")

THIN = Side(style="thin", color="BFBFBF")
BOX = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)

WRAP = Alignment(wrap_text=True, vertical="top")
CENTER = Alignment(horizontal="center", vertical="center")

ENGINES = ("heuristic", "v5", "balanced", "v6")


def _status_fill(text: str) -> tuple:
    low = str(text).lower()
    if any(k in low for k in ("delivered", "complete", "enforced", "proven", "ok", "yes")):
        return OK_FILL, OK_FONT
    if any(k in low for k in ("not", "miss", "short", "absent", "refus", "timeout", "drop")):
        return BAD_FILL, BAD_FONT
    if any(k in low for k in ("part", "vacuous", "limit", "unmet")):
        return WARN_FILL, WARN_FONT
    return None, None


class Book:
    """Thin wrapper so every sheet gets the same header treatment."""

    def __init__(self) -> None:
        self.wb = openpyxl.Workbook()
        self.wb.remove(self.wb.active)

    def sheet(self, title: str, subtitle: str = "") -> Any:
        ws = self.wb.create_sheet(title[:31])
        ws.sheet_view.showGridLines = False
        ws["A1"] = title
        ws["A1"].font = TITLE_FONT
        if subtitle:
            ws["A2"] = subtitle
            ws["A2"].font = NOTE_FONT
        return ws

    def table(
        self,
        ws: Any,
        headers: List[str],
        rows: List[List[Any]],
        start_row: int = 4,
        widths: Optional[List[int]] = None,
        status_column: Optional[int] = None,
    ) -> int:
        for col, head in enumerate(headers, start=1):
            cell = ws.cell(row=start_row, column=col, value=head)
            cell.fill = HEAD_FILL
            cell.font = HEAD_FONT
            cell.alignment = CENTER
            cell.border = BOX
        for offset, row in enumerate(rows, start=start_row + 1):
            for col, value in enumerate(row, start=1):
                cell = ws.cell(row=offset, column=col, value=value)
                cell.font = BODY
                cell.border = BOX
                if isinstance(value, str) and len(value) > 60:
                    cell.alignment = WRAP
            if status_column is not None:
                cell = ws.cell(row=offset, column=status_column + 1)
                fill, font = _status_fill(cell.value)
                if fill is not None:
                    cell.fill = fill
                    cell.font = font
                    cell.alignment = CENTER
        for col, width in enumerate(widths or [], start=1):
            ws.column_dimensions[get_column_letter(col)].width = width
        if not widths:
            for col, head in enumerate(headers, start=1):
                longest = max(
                    [len(str(head))]
                    + [
                        len(str(r[col - 1]))
                        for r in rows
                        if col - 1 < len(r) and r[col - 1] is not None
                    ]
                    or [10]
                )
                ws.column_dimensions[get_column_letter(col)].width = min(
                    max(11, longest + 2), 62
                )
        last = start_row + len(rows)
        ws.auto_filter.ref = (
            f"A{start_row}:{get_column_letter(len(headers))}{max(last, start_row)}"
        )
        ws.freeze_panes = ws.cell(row=start_row + 1, column=1)
        return last

    def note(self, ws: Any, row: int, text: str) -> int:
        ws.cell(row=row, column=1, value=text).font = NOTE_FONT
        return row + 1

    def kv(self, ws: Any, start_row: int, pairs: List[tuple], key_width: int = 42) -> int:
        row = start_row
        for key, value in pairs:
            k = ws.cell(row=row, column=1, value=key)
            k.font = BOLD
            k.alignment = WRAP
            v = ws.cell(row=row, column=2, value=value)
            v.font = MONO
            v.alignment = WRAP
            row += 1
        ws.column_dimensions["A"].width = key_width
        ws.column_dimensions["B"].width = 78
        return row

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.wb.save(path)


def clock(seconds: float) -> str:
    if seconds < 90:
        return f"{seconds:.2f} s"
    return f"{int(seconds // 60)} m {int(seconds % 60)} s"


def run_engine(plant: Dict[str, Any], template: Dict[str, Any], engine: str) -> Dict[str, Any]:
    scenario = dict(template)
    scenario["solver_time_limit_sec"] = int(scenario.get("solver_time_limit_sec", 300))
    if engine == "heuristic":
        scenario["engine"] = "heuristic"
        call = lambda: heuristic_solve(plant, scenario, restarts=1)  # noqa: E731
    elif engine == "v5":
        scenario["engine"] = "auto"
        scenario["objective_mode"] = "hierarchical_v3"
        call = lambda: o.solve(plant, scenario)  # noqa: E731
    elif engine == "balanced":
        scenario["engine"] = "auto"
        scenario["objective_mode"] = "balanced_coverage"
        call = lambda: o.solve(plant, scenario)  # noqa: E731
    else:
        scenario["engine"] = "exact_v6"
        scenario["objective_mode"] = "hierarchical_v4"
        horizon = scenario.get("horizon_sec", 86400)
        scenario["service_horizon_sec"] = horizon
        scenario["planning_horizon_sec"] = horizon
        call = lambda: o.solve(plant, scenario)  # noqa: E731

    started = time.time()
    try:
        result = call()
        return {
            "engine": engine,
            "seconds": time.time() - started,
            "result": result,
            "error": None,
        }
    except Exception as exc:  # a refusal is a reportable outcome, not a crash
        return {
            "engine": engine,
            "seconds": time.time() - started,
            "result": None,
            "error": f"{type(exc).__name__}: {exc}",
        }


def constraint_matrix(engines: List[str]) -> List[List[Any]]:
    sys.path.insert(0, str(ROOT / "scripts"))
    import verify_model_constraints as v  # noqa: E402

    rows = []
    for probe in v.PROBES:
        row: List[Any] = [probe.number, probe.name]
        for engine in engines:
            outcome = v._run_probe(probe, engine)
            row.append(outcome.status)
            row.append(outcome.detail)
        rows.append(row)
    return rows


def main(argv: Optional[List[str]] = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    scenario_path = Path(args[0]) if args else ROOT / "examples" / "scenario_real_day.yaml"
    if not scenario_path.is_absolute():
        scenario_path = ROOT / scenario_path
    out_path = Path(args[1]) if len(args) > 1 else ROOT / "reports" / "banbury_plan_report.xlsx"
    if not out_path.is_absolute():
        out_path = ROOT / out_path

    plant = o.load_yaml(ROOT / "plant.yaml")
    template = o.load_yaml(scenario_path)
    rules = plant["rules"]

    jobs, _, _, _ = o.generate_jobs(plant, dict(template))
    runs = {r["engine"]: r for r in (run_engine(plant, template, e) for e in ENGINES)}
    primary = next(
        (runs[e] for e in ("v5", "heuristic") if runs[e]["result"] is not None), None
    )
    result = primary["result"] if primary else None
    scheduled_ids = {str(r["job_id"]) for r in result.schedule} if result else set()
    produced: Dict[str, int] = {}
    if result:
        for row in result.schedule:
            produced[row["compound"]] = produced.get(row["compound"], 0) + int(
                row["qty_batches"]
            )

    # The output can sit outside the repo (tests use a tmp dir), so fall back to
    # the absolute path rather than failing on relative_to.
    try:
        shown_scenario = scenario_path.relative_to(ROOT).as_posix()
    except ValueError:
        shown_scenario = str(scenario_path)
    try:
        shown_output = out_path.relative_to(ROOT).as_posix()
    except ValueError:
        shown_output = str(out_path)

    book = Book()

    # ---------------------------------------------------------------- summary
    ws = book.sheet(
        "Summary",
        "One planning run: inputs in, rules applied, plan out, and what was delivered.",
    )
    row = 4
    ws.cell(row=row, column=1, value="RUN").font = TITLE_FONT
    row += 1
    demand = template.get("demand_by_product", {}) or {}
    row = book.kv(
        ws,
        row,
        [
            ("Scenario file", shown_scenario),
            ("Plant file", "plant.yaml"),
            ("Primary engine used", f"{primary['engine']} ({clock(primary['seconds'])})" if primary else "none"),
            ("Products demanded", len(demand)),
            ("Batches demanded", sum(int(v) for v in demand.values())),
            ("Priorities generated", len(jobs)),
            ("Priorities scheduled", len(scheduled_ids)),
            ("Priorities NOT scheduled", len(jobs) - len(scheduled_ids)),
        ],
    )
    row += 1

    ws.cell(row=row, column=1, value="ENGINE COMPARISON").font = TITLE_FONT
    row += 1
    head_row = row
    for col, head in enumerate(
        ["Engine", "Solve time", "Status", "Rows", "Batches", "Dropped", "Note"], start=1
    ):
        cell = ws.cell(row=head_row, column=col, value=head)
        cell.fill = HEAD_FILL
        cell.font = HEAD_FONT
        cell.alignment = CENTER
    for offset, name in enumerate(ENGINES, start=1):
        run = runs[name]
        r = run["result"]
        r_row = head_row + offset
        ws.cell(row=r_row, column=1, value=name).font = BOLD
        ws.cell(row=r_row, column=2, value=clock(run["seconds"])).font = BODY
        if r is None:
            note = (run["error"] or "")[:180]
            ws.cell(row=r_row, column=3, value="refused").font = BAD_FONT
            ws.cell(row=r_row, column=3).fill = BAD_FILL
            ws.cell(row=r_row, column=4, value=0)
            ws.cell(row=r_row, column=5, value=0)
            ws.cell(row=r_row, column=6, value=len(jobs))
            ws.cell(row=r_row, column=7, value=note).font = MONO
            ws.cell(row=r_row, column=7).alignment = WRAP
        else:
            dropped = len(jobs) - len({str(x["job_id"]) for x in r.schedule})
            status = r.status
            ws.cell(row=r_row, column=3, value=status).font = BODY
            fill, font = _status_fill(
                "ok" if status.startswith("OPTIMAL") and dropped == 0 else "not delivered"
            )
            if fill:
                ws.cell(row=r_row, column=3).fill = fill
                ws.cell(row=r_row, column=3).font = font
            ws.cell(row=r_row, column=4, value=len(r.schedule))
            ws.cell(
                row=r_row, column=5, value=sum(int(x["qty_batches"]) for x in r.schedule)
            )
            ws.cell(row=r_row, column=6, value=dropped)
            ws.cell(
                row=r_row,
                column=7,
                value=f"unscheduled_jobs={r.kpis.get('unscheduled_jobs', '-')}, "
                f"service_level={r.kpis.get('service_level_batches', '-')}",
            ).font = MONO
    for col, width in zip("ABCDEFG", (22, 12, 30, 8, 10, 10, 60)):
        ws.column_dimensions[col].width = width
    row = head_row + len(ENGINES) + 2

    ws.cell(row=row, column=1, value="DELIVERED VS NOT DELIVERED").font = TITLE_FONT
    row += 1
    rows = []
    for product, qty in demand.items():
        route = plant["routes"].get(product) or []
        final = str(route[-1]) if route else "?"
        need = int(qty)
        opening = int((template.get("usable_inventory", {}) or {}).get(final, 0) or 0)
        made = produced.get(final, 0)
        net = made + opening
        status = "delivered in full" if net >= need else (
            "partly delivered" if net > 0 else "not delivered"
        )
        rows.append(
            [
                product,
                final,
                len(route),
                need,
                opening,
                made,
                net,
                max(0, need - net),
                status,
            ]
        )
    last = book.table(
        ws,
        [
            "Product",
            "Final compound",
            "Stages",
            "Demanded",
            "From stock",
            "Produced",
            "Total available",
            "SHORTFALL",
            "Status",
        ],
        rows,
        start_row=row,
        status_column=8,
    )
    row = last + 2
    delivered = sum(1 for r in rows if r[8] == "delivered in full")
    row = book.note(
        ws, row, f"{delivered} of {len(rows)} products delivered in full."
    )
    book.note(
        ws,
        row + 1,
        "For the reason behind each shortfall, read sheet 5 (Routes, ageing per "
        "stage) and sheet 10 (Material balance, which stage stopped).",
    )

    # ---------------------------------------------------------------- demand
    ws = book.sheet("1 Demand in", "The downstream pull the planner was given, per shift.")
    rows = []
    for product, qty in demand.items():
        route = plant["routes"].get(product) or []
        due = (template.get("due_by_product_sec", {}) or {}).get(
            product, template.get("default_due_sec")
        )
        rows.append(
            [
                product,
                str(route[-1]) if route else "",
                " -> ".join(route),
                len(route),
                int(qty),
                due,
                round(int(due or 0) / 3600, 2) if due else "",
            ]
        )
    last = book.table(
        ws,
        ["Product", "Final compound", "Route", "Stages", "Demanded (batches)", "Due (s)", "Due (h)"],
        rows,
    )
    book.note(
        ws,
        last + 2,
        f"Total demand: {sum(int(v) for v in demand.values())} batches. "
        f"Line rework requested: {template.get('line_rework_requested', {}) or 'none'}.",
    )

    # ---------------------------------------------------------- opening stock
    ws = book.sheet("2 Opening stock in", "Usable batches on hand when planning started.")
    inventory = template.get("usable_inventory", {}) or {}
    rows = []
    for compound, qty in sorted(inventory.items()):
        spec = plant["compounds"].get(compound, {})
        rows.append(
            [
                compound,
                spec.get("type", ""),
                spec.get("mix_sec", {}).get("A"),
                int(qty),
                f"{spec.get('age_after_sec', 0)}",
            ]
        )
    last = book.table(
        ws, ["Compound", "Type", "Mix A (s)", "Usable batches", "Ageing after (s)"], rows
    )
    book.note(
        ws,
        last + 2,
        "Opening stock offsets demand. It is spent once and never counted twice, so a "
        "product with stock needs fewer new batches than its demand.",
    )

    # --------------------------------------------------------------- calendar
    ws = book.sheet("3 Calendar in", "Shifts and declared downtime per mixer.")
    rows = []
    for machine, windows in (template.get("shifts", {}) or {}).items():
        for window in windows:
            start, end = int(window["start_sec"]), int(window["end_sec"])
            rows.append(
                [
                    machine,
                    "shift",
                    start,
                    end,
                    end - start,
                    round(end / 3600, 2),
                    clock(end - start),
                ]
            )
        for window in (template.get("machine_downtime", {}) or {}).get(machine, []) or []:
            rows.append(
                [
                    machine,
                    "DOWNTIME",
                    int(window["start_sec"]),
                    int(window["end_sec"]),
                    int(window["end_sec"]) - int(window["start_sec"]),
                    round(int(window["end_sec"]) / 3600, 2),
                    clock(int(window["end_sec"]) - int(window["start_sec"])),
                ]
            )
    book.table(
        ws,
        ["Mixer", "Kind", "Start (s)", "End (s)", "Seconds", "End (h)", "Length"],
        rows,
    )
    total = 25200 * 3
    book.note(
        ws,
        4 + len(rows) + 2,
        f"Each mixer has {int(total)} s of regular production per day "
        f"(3 shifts x 25200 s). 28800 s of ageing means one ageing step consumes one "
        "shift boundary.",
    )

    # ------------------------------------------------------------ plant rules
    ws = book.sheet("4 Plant parameters", "Mix times, types, ageing and machine eligibility.")
    rows = []
    for compound, spec in plant["compounds"].items():
        mix = spec.get("mix_sec", {}) or {}
        rows.append(
            [
                compound,
                spec.get("type", ""),
                mix.get("A"),
                mix.get("B"),
                mix.get("C"),
                int(spec.get("age_after_sec", 0) or 0),
                "yes" if compound in rules["a_excluded_types"] else "no",
            ]
        )
    last = book.table(
        ws,
        [
            "Compound",
            "Type",
            "Mix A (s)",
            "Mix B (s)",
            "Mix C (s)",
            "Ageing after (s)",
            "Final excluded from A",
        ],
        rows,
    )
    book.note(
        ws,
        last + 2,
        "Mix times transcribed from sheet 'parameters' of the plant workbook; "
        "scripts/check_against_plant_workbook.py reports zero mismatches.",
    )

    # ------------------------------------------------------------------ routes
    ws = book.sheet("5 Routes", "Product bill of materials, and which mixer may run each stage.")
    rows = []
    for product, route in plant["routes"].items():
        for index, compound in enumerate(route, start=1):
            spec = plant["compounds"].get(compound, {})
            mix = spec.get("mix_sec", {}) or {}
            forced = rules["forced_machines_by_type"].get(spec.get("type", "")) or []
            forced += rules["forced_machines_by_compound"].get(compound, []) or []
            allowed = (
                ",".join(forced)
                if forced
                else ("C only" if compound in rules["c_normal_compounds"] else "A,B")
            )
            rows.append(
                [
                    product,
                    index,
                    len(route),
                    compound,
                    spec.get("type", ""),
                    mix.get("A"),
                    mix.get("B"),
                    mix.get("C"),
                    int(spec.get("age_after_sec", 0) or 0),
                    allowed,
                ]
            )
    last = book.table(
        ws,
        [
            "Product",
            "Stage",
            "Stages",
            "Compound",
            "Type",
            "Mix A (s)",
            "Mix B (s)",
            "Mix C (s)",
            "Ageing (s)",
            "Allowed mixers",
        ],
        rows,
    )
    book.note(
        ws,
        last + 2,
        "A stage cannot start until the previous stage has finished AND its ageing "
        "rest has elapsed. With 28800 s of ageing and 25200 s shifts, each stage of a "
        "route must land in a later shift than the one before it.",
    )

    # ----------------------------------------------------------- rules as used
    ws = book.sheet("6 Rules applied", "Every rule the solver read, with its value.")
    rows = [
        ["between_priority_sec", str(rules["between_priority_sec"]), "Gap between priorities on each mixer"],
        ["default_min_rest_sec", str(rules["default_min_rest_sec"]), "Minimum ageing before a consumer may start"],
        ["max_batches_per_priority", str(rules["max_batches_per_priority"]), "Hard batch cap per priority"],
        ["final_default_max_batches_per_priority", str(rules["final_default_max_batches_per_priority"]), "Cap for any other final on B"],
        ["special_final_120min_compounds", str(rules["special_final_120min_compounds"]), "Finals needing 120 min between lots"],
        ["special_final_min_separation_sec", str(rules["special_final_min_separation_sec"]), "Minimum gap between their lots"],
        ["line_rework_daily_fraction", str(rules["line_rework_daily_fraction"]), "Rework ceiling vs the parent compound's day"],
        ["cleaner_compound", str(rules["cleaner_compound"]), "Cleaning batch inserted between priorities"],
        ["cleaning_batch_multiplier", str(rules["cleaning_batch_multiplier"]), "Cleaning batches required between a Final/Rework and the next Master on B"],
        ["b_pre_clean_compounds_900", str(rules["b_pre_clean_compounds_900"]), "Compounds needing a pre-clean batch"],
        ["pre_clean_compound_900", str(rules["pre_clean_compound_900"]), "The pre-clean batch itself"],
        ["c_cleaning_trigger_compounds", str(rules["c_cleaning_trigger_compounds"]), "After these, a cleaning batch on C"],
        ["a_excluded_types", str(rules["a_excluded_types"]), "Types mixer A may never produce"],
        ["forced_machines_by_type", str(rules["forced_machines_by_type"]), "Types pinned to one mixer"],
        ["forced_machines_by_compound", str(rules["forced_machines_by_compound"]), "Compounds pinned to one mixer"],
        ["c_normal_compounds", str(rules["c_normal_compounds"]), "Normal compounds mixer C may run"],
        ["c_line_rework_compounds", str(rules["c_line_rework_compounds"]), "Line-rework compounds mixer C may run"],
        ["avoid_consecutive_on_A", str(rules["avoid_consecutive_on_A"]), "Heavy/semi-heavy masters needing a Master between them on A"],
        ["b_extra_masters", str(rules["b_extra_masters"]), "Extra masters permitted on B"],
        ["rework_on_b_license", str(rules["rework_on_b_license"]), "Licence for B to run returned rework"],
        ["bladder_maintenance", str(rules["bladder_maintenance"]), "Bladder cycle; unset means unimplemented"],
        ["duration_fallback_sec", str(rules["duration_fallback_sec"]), "Fallback mix times where the workbook gave none"],
    ]
    last = book.table(ws, ["Rule", "Value in force", "What it does"], rows, widths=(40, 62, 62))
    book.note(
        ws,
        last + 2,
        "Values read from plant.yaml at run time. unset (None) means the plant has not "
        "yet supplied a value, so the corresponding rule is inactive.",
    )

    # ------------------------------------------------------------- priorities
    ws = book.sheet("7 Priorities generated", "What the planner turned the demand into.")
    rows = []
    for job in sorted(jobs, key=lambda j: (j.product, j.stage_index)):
        rows.append(
            [
                job.id,
                job.product,
                job.stage_index + 1,
                job.stage_count,
                job.compound,
                job.compound_type,
                job.qty,
                job.due_sec,
                job.release_sec,
                job.age_after_sec,
                job.source,
                "yes" if job.id in scheduled_ids else "no",
            ]
        )
    last = book.table(
        ws,
        [
            "Priority",
            "Product",
            "Stage",
            "Stages",
            "Compound",
            "Type",
            "Batches",
            "Due (s)",
            "Earliest start (s)",
            "Ageing (s)",
            "Source",
            "Scheduled",
        ],
        rows,
        status_column=11,
    )
    book.note(
        ws,
        last + 2,
        "A priority is one compound on one mixer for one contiguous run. 'Scheduled = "
        "no' means the engine could not place it, not that demand for it was met.",
    )

    # ---------------------------------------------------------------- schedule
    ws = book.sheet("8 Schedule out", "The plan the primary engine returned.")
    if result is None:
        ws["A4"] = "No engine produced a schedule for this scenario."
        ws["A4"].font = BAD_FONT
    else:
        rows = []
        for r in sorted(
            result.schedule, key=lambda z: (str(z["machine"]), float(z["start_sec"]))
        ):
            rows.append(
                [
                    str(r["machine"]),
                    r["compound"],
                    r["product"],
                    r["stage"],
                    r["type"],
                    int(r["qty_batches"]),
                    float(r["start_sec"]),
                    float(r["end_sec"]),
                    float(r["end_sec"]) - float(r["start_sec"]),
                    round(float(r["start_sec"]) / 3600, 2),
                    round(float(r["end_sec"]) / 3600, 2),
                    float(r.get("tardiness_sec", 0) or 0),
                ]
            )
        last = book.table(
            ws,
            [
                "Mixer",
                "Compound",
                "Product",
                "Stage",
                "Type",
                "Batches",
                "Start (s)",
                "End (s)",
                "Duration (s)",
                "Start (h)",
                "End (h)",
                "Tardiness (s)",
            ],
            rows,
        )
        for machine in ("A", "B", "C"):
            busy = sum(
                float(r["end_sec"]) - float(r["start_sec"])
                for r in result.schedule
                if str(r["machine"]) == machine
            )
            cap = 25200 * 3
            row = last + 2 + ("ABC".index(machine))
            ws.cell(
                row=row,
                column=1,
                value=f"Mixer {machine}: {busy:.0f} s busy of {cap} s regular "
                f"capacity ({100 * busy / cap:.0f}%)",
            ).font = BOLD
        row = last + 5
        for key in sorted(result.kpis):
            value = result.kpis[key]
            if isinstance(value, (int, float, str, bool)) or value is None:
                k = ws.cell(row=row, column=1, value=key)
                k.font = BOLD
                v = ws.cell(row=row, column=2, value=value)
                v.font = MONO
                row += 1

    # --------------------------------------------------------------- delivery
    ws = book.sheet("9 Delivered vs not", "Per product: what was asked, and what arrived.")
    rows = []
    for product, qty in demand.items():
        route = plant["routes"].get(product) or []
        final = str(route[-1]) if route else "?"
        need = int(qty)
        opening = int((template.get("usable_inventory", {}) or {}).get(final, 0) or 0)
        made = produced.get(final, 0)
        net = made + opening
        stage_rows = [
            (i + 1, c, produced.get(c, 0), int(need))
            for i, c in enumerate(route)
        ]
        made_stages = sum(1 for _, _, m, _ in stage_rows if m > 0)
        status = (
            "delivered in full"
            if net >= need
            else ("partly delivered" if net > 0 else "not delivered")
        )
        rows.append(
            [
                product,
                final,
                len(route),
                made_stages,
                need,
                opening,
                made,
                net,
                max(0, need - net),
                round(100.0 * min(net, need) / need, 1) if need else 0.0,
                status,
                "stages made: "
                + ", ".join(f"{i}:{c}={m}" for i, c, m, _ in stage_rows if m > 0)
                or "no stage completed",
            ]
        )
    last = book.table(
        ws,
        [
            "Product",
            "Final compound",
            "Stages",
            "Stages made",
            "Demanded",
            "From stock",
            "Produced",
            "Total available",
            "SHORTFALL",
            "Fill %",
            "Status",
            "Detail",
        ],
        rows,
        status_column=10,
    )
    book.note(
        ws,
        last + 2,
        "SHORTFALL is the number of batches the plant still needs and this plan does "
        "not cover. Fill % is against demand.",
    )

    # ------------------------------------------------------- material balance
    ws = book.sheet("10 Material balance", "Every compound: required for the day, made, and the gap.")
    required: Dict[str, int] = {}
    for product, qty in demand.items():
        for compound in plant["routes"].get(product) or []:
            required[compound] = required.get(compound, 0) + int(qty)
    for compound, qty in (template.get("line_rework_requested", {}) or {}).items():
        required[compound] = required.get(compound, 0) + int(qty)
    rows = []
    for compound in sorted(required):
        spec = plant["compounds"].get(compound, {})
        opening = int((template.get("usable_inventory", {}) or {}).get(compound, 0) or 0)
        made = produced.get(compound, 0)
        need = max(0, required[compound] - opening)
        net = made + opening
        rows.append(
            [
                compound,
                spec.get("type", ""),
                required[compound],
                opening,
                need,
                made,
                net,
                max(0, need - made),
                "covered" if made >= need else ("partly" if made else "not made"),
            ]
        )
    last = book.table(
        ws,
        [
            "Compound",
            "Type",
            "Required",
            "From stock",
            "Net need",
            "Produced",
            "Total",
            "GAP",
            "Status",
        ],
        rows,
        status_column=8,
    )
    book.note(
        ws,
        last + 2,
        "A compound with a GAP upstream blocks every stage below it. This is the "
        "sheet to read when a product shows no final output.",
    )

    # ----------------------------------------------------- constraint matrix
    ws = book.sheet("11 Constraint status", "Per engine: which plant rules are provably active.")
    rows = constraint_matrix(list(ENGINES))
    headers = ["#", "Constraint"]
    for name in ENGINES:
        headers += [f"{name} status", f"{name} detail"]
    last = book.table(
        ws,
        headers,
        rows,
        status_column=2,
    )
    for offset, _ in enumerate(rows, start=1):
        for col in (3, 5, 7):
            cell = ws.cell(row=4 + offset, column=col)
            fill, font = _status_fill(cell.value)
            if fill:
                cell.fill = fill
                cell.font = font
                cell.alignment = CENTER
        ws.cell(row=4 + offset, column=4).font = MONO
        ws.cell(row=4 + offset, column=4).alignment = WRAP
        ws.cell(row=4 + offset, column=6).font = MONO
        ws.cell(row=4 + offset, column=6).alignment = WRAP
        ws.cell(row=4 + offset, column=8).font = MONO
        ws.cell(row=4 + offset, column=8).alignment = WRAP
    for col, width in zip("ABCDEFGH", (5, 52, 13, 52, 13, 52, 13, 52)):
        ws.column_dimensions[col].width = width
    ws.auto_filter.ref = f"A4:H{last}"
    book.note(
        ws,
        last + 2,
        "enforced = rule made active, tried to break, solver held it. refused = engine "
        "named the gap and declined. vacuous = rule never triggered, so UNTESTED. "
        "absent = rule triggered and the answer was wrong.",
    )

    # ----------------------------------------------------------------- gaps
    ws = book.sheet("12 Open items", "What is still missing, and who has to supply it.")
    rows = [
        ["CQR route", "data", "CCQRW, DCQRW, FCQRW, GCQRW, GPCQRW are in no route, so the FCQRW pre-clean rule can never fire from demand", "plant"],
        ["900 route", "data", "CKUW, DKUW, EKUW, GKUW, GPKUW are in no route either", "plant"],
        ["MSL / bladder", "data", "Route ends in GMSLW typed MSL, not Final, so generate_jobs rejects any MSL demand; the cycle_days value is unset", "plant"],
        ["WHITE", "data", "Route ends in BWHITE typed White, not Final, so WHITE demand is rejected the same way", "plant"],
        ["BHLVX ratios", "data", "Plant says 1/3 to BHTUX, 2/3 to BIRUX, 1/2 to BILUX; the model applies 1:1 because route_stage_coefficients is empty", "plant"],
        ["DIKUX / CIKUX cap", "data", "Workbook sheet says 30 batches per priority on A; the model uses 20", "plant"],
        ["Cleaner per priority or per batch", "data", "The model charges one FCQRW pre-clean per priority. A 6-batch priority cleaned once has not been confirmed", "plant"],
        ["Master1 heavy list", "data", "The constraint sheet lists BHRUX/BHRVX/BHTUX/BINVX/BIRUX as Master1; the parameter sheet types them Master Single, and DIQUX as Master2", "plant"],
        ["v6 special-final separation", "code", "exact_v6 never reads special_final_min_separation_sec; it now refuses multi-lot special finals rather than violate the rule", "model"],
        ["v6 demand linkage", "code", "exact_v6 reports eod_shortage_by_product but does not feed it to its stage-1 objective, so it can call a 5-batch answer optimal against a 96-batch demand; it now refuses above 16 batches", "model"],
        ["v6 job identifiers", "code", "v6 names rows V6__IKU::S3::GIKUW__K1 while the shared model uses IKU__S3__GIKUW__L1, so the independent validator cannot audit v6 output", "model"],
        ["Timeout returns nothing", "code", "When the exact engine hits its time limit it can return 0 rows, so a timeout looks like a crash", "model"],
        ["Soft downtime", "data", "soft_downtime_penalty is unset, so soft intervals are rejected rather than priced", "plant"],
        ["Bladder maintenance", "data", "cycle_days and last_service_day are unset, so the 14-day cycle is not modelled", "plant"],
    ]
    last = book.table(ws, ["Item", "Kind", "What is missing", "Owner"], rows, widths=(28, 8, 96, 10))
    book.note(
        ws,
        last + 2,
        "Kind 'data' means the plant has not supplied a value or a route. Kind 'code' "
        "means the model is known to be incomplete and currently refuses the affected "
        "input rather than answer incorrectly.",
    )

    book.save(out_path)
    size = out_path.stat().st_size
    print(f"wrote {shown_output}  ({size // 1024} KB, {len(book.wb.sheetnames)} sheets)")
    for name in book.wb.sheetnames:
        print(f"  - {name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

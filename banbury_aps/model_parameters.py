"""Provenance-tagged parameter registry for the reviewed model.

Every model parameter is declared here exactly once, mapped to its configuration
key, typed, and given a default that is explicitly labelled as *provisional* unless
the plant has signed the value off. Nothing in this module invents a number
silently: a missing key resolves to the declared default and is reported as
provisional in :func:`provisional_report`, so an operational sign-off sheet can be
produced from the code itself.

Three provenance levels:

``confirmed``
    Taken from a plant-signed source document. Changing it changes the model.
``provisional``
    A placeholder that reproduces today's behaviour. It is a real number, but the
    plant has not confirmed it. It must be replaced before the model is claimed
    exact.
``unset``
    The model symbol exists but the plant has supplied no value and no safe
    placeholder exists. The corresponding constraint is switched off, and this is
    a modelling gap rather than a data gap.

The registry is the single place where a fallback number may be introduced. If a
parameter is not listed here, it does not exist.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import Enum
from collections.abc import Mapping, Sequence
from typing import Any, Dict, List, Optional, Tuple


class Provenance(str, Enum):
    CONFIRMED = "confirmed"
    PROVISIONAL = "provisional"
    UNSET = "unset"


@dataclass(frozen=True)
class Parameter:
    """One declared model parameter.

    ``symbol`` is the mathematical symbol from the model document. ``key`` is the
    dotted configuration path. ``default`` is what a missing key resolves to and
    is only used when ``provenance`` is ``PROVISIONAL``; a ``CONFIRMED`` parameter
    must be present in the configuration and a missing one is a validation error.
    """

    symbol: str
    key: str
    description: str
    provenance: Provenance
    default: Any = None
    section: str = "general"

    @property
    def is_placeholder(self) -> bool:
        return self.provenance is not Provenance.CONFIRMED


_CONFIRMED = Provenance.CONFIRMED
_PROVISIONAL = Provenance.PROVISIONAL
_UNSET = Provenance.UNSET


# ---------------------------------------------------------------------------
# Time base. Confirmed by the plant constraints document.
# ---------------------------------------------------------------------------

DAY_SECONDS = Parameter(
    "D",
    "rules.day_seconds",
    "Seconds in one day; the demand deadline is the end of this day.",
    _CONFIRMED,
    86400,
    "time",
)

HOUR_SECONDS = Parameter(
    "1h",
    "rules.hour_seconds",
    "Seconds in one hour, used to express ageing and lead times in readable units.",
    _CONFIRMED,
    3600,
    "time",
)


# ---------------------------------------------------------------------------
# Ageing and expiry.
# ---------------------------------------------------------------------------

AGE_MIN_DEFAULT_SECONDS = Parameter(
    "a_c^min",
    "rules.default_min_rest_sec",
    "Minimum rest between the end of a priority and the start of its consumer.",
    _CONFIRMED,
    28800,
    "aging",
)

AGE_MAX_DEFAULT_SECONDS = Parameter(
    "a_c^max",
    "rules.default_max_rest_sec",
    (
        "Maximum rest before material expires. QA has not signed this value, so "
        "null leaves the expiry constraint switched off rather than guessing."
    ),
    _UNSET,
    None,
    "aging",
)

AGE_MEASURED_FROM = Parameter(
    "aging_reference",
    "rules.ageing_reference",
    "Whether ageing is measured from the end of production or from priority start.",
    _CONFIRMED,
    "priority_end",
    "aging",
)

AGEING_REFERENCE_VALUES = ("priority_end", "priority_start")

CLEANING_AS_OPERATION_VALUES = (False, True)

HORIZON_FLAG_VALUES = (False, True)


# ---------------------------------------------------------------------------
# Setup. g_uvm is pairwise, g_0vm is the initial machine state.
# ---------------------------------------------------------------------------

SETUP_BASE_SECONDS = Parameter(
    "g_m",
    "rules.between_priority_sec",
    "Base changeover gap between two consecutive priorities on a machine.",
    _CONFIRMED,
    {"A": 120, "B": 120, "C": 300},
    "setup",
)

SETUP_PAIRWISE = Parameter(
    "g_uvm",
    "rules.setup_sec_by_transition",
    (
        "Pairwise changeover from compound u to compound v on machine m. An "
        "explicit pair is the complete setup for that transition; a missing pair "
        "falls back to g_m and the legacy cleaning rules."
    ),
    _PROVISIONAL,
    {},
    "setup",
)

SETUP_INITIAL = Parameter(
    "g_0vm",
    "rules.initial_setup_sec",
    "Changeover from the machine's starting state to the first priority on it.",
    _UNSET,
    None,
    "setup",
)

SETUP_FIRST_PRIORITY = Parameter(
    "g_im^0",
    "rules.first_priority_setup_sec",
    "Separate preparation time for the first priority of a machine.",
    _UNSET,
    None,
    "setup",
)

CLEANING_MULTIPLIER = Parameter(
    "m_clean",
    "rules.cleaning_batch_multiplier",
    (
        "How many cleaner batches one cleaning event consumes. The plant wording "
        "is 'at least two batches'; 2 reproduces the current runtime exactly."
    ),
    _PROVISIONAL,
    2,
    "cleaning",
)

CLEANING_AS_OPERATION = Parameter(
    "c_i",
    "rules.cleaning_as_real_operation",
    (
        "Whether the cleaner runs as its own priority in the machine sequence. "
        "false keeps the current duration-injection behaviour; true needs the "
        "contamination state chain, which is not implemented yet."
    ),
    _PROVISIONAL,
    False,
    "cleaning",
)

CLEANING_DEBT_CARRY = Parameter(
    "b_mcarry",
    "rules.cleaning_debt_carry",
    "Whether an unpaid cleaning obligation may carry into the next plan.",
    _UNSET,
    None,
    "cleaning",
)

CLEANER_COMPOUND = Parameter(
    "c_CL",
    "rules.cleaner_compound",
    "Compound that performs cleaning on a machine.",
    _CONFIRMED,
    "ZFLAP",
    "cleaning",
)

PRE_CLEAN_COMPOUNDS_B = Parameter(
    "P_B",
    "rules.b_cleaning_predecessor_compounds",
    "Compound types on B that oblige a cleaning event before the next Master.",
    _CONFIRMED,
    ["Final", "Rework"],
    "cleaning",
)

PRE_CLEAN_COMPOUNDS_C = Parameter(
    "P_C",
    "rules.c_cleaning_trigger_compounds",
    "Compounds on C that oblige a ZFLAP cleaning afterwards.",
    _PROVISIONAL,
    ["AHSUW", "AHTUW"],
    "cleaning",
)

C_ZFLAP_CLEAN_SECONDS = Parameter(
    "phi_{AHSUW,C}",
    "rules.c_zflap_clean_sec",
    "Cleaning time charged on C after a trigger compound. A placeholder: no "
    "C-specific ZFLAP timing sheet has been supplied.",
    _PROVISIONAL,
    180,
    "cleaning",
)

C_INITIAL_CONTAMINATION = Parameter(
    "d_B0",
    "scenario.initial_b_contamination",
    "Whether machine B starts the plan already contaminated.",
    _UNSET,
    None,
    "cleaning",
)

FCQRW_BEFORE_START = Parameter(
    "f_A0",
    "scenario.fcqrw_before_start",
    "Whether an FCQRW cleaning completed immediately before the plan started.",
    _UNSET,
    None,
    "cleaning",
)

PRE_CLEAN_COMPOUNDS_B_900 = Parameter(
    "P_B900",
    "rules.b_pre_clean_compounds_900",
    "B compounds that require an FCQRW cleaning immediately before them.",
    _CONFIRMED,
    ["CCQRW", "CKUW"],
    "cleaning",
)

FCQRW_COMPOUND = Parameter(
    "c_FCQRW",
    "rules.pre_clean_compound_900",
    "Compound that performs the 900/CQR chain cleaning on B.",
    _CONFIRMED,
    "FCQRW",
    "cleaning",
)


# ---------------------------------------------------------------------------
# Processing time.
# ---------------------------------------------------------------------------

MIX_TIME = Parameter(
    "tau_ri",
    "compounds[].mix_sec",
    "Mix time for one batch of compound r on machine m. null means not eligible.",
    _CONFIRMED,
    None,
    "processing",
)

LOAD_UNLOAD_SECONDS = Parameter(
    "lambda_ri",
    "rules.load_unload_sec",
    "Load/unload time per batch, per compound and machine.",
    _PROVISIONAL,
    {},
    "processing",
)

LOAD_UNLOAD_COUNTS = Parameter(
    "n_lambda",
    "rules.load_unload_counts_per_batch",
    (
        "Whether load/unload time is charged on every batch or only between "
        "batches, i.e. (q) times versus (q-1) times."
    ),
    _PROVISIONAL,
    "between_batches",
    "processing",
)

LOAD_UNLOAD_COUNTS_VALUES = ("between_batches", "every_batch")

FIXED_INSIDE_PRIORITY = Parameter(
    "phi_ri",
    "rules.fixed_inside_priority_sec",
    "Fixed time consumed inside one priority regardless of batch count.",
    _PROVISIONAL,
    {},
    "processing",
)

INTER_BATCH_GAP_SECONDS = Parameter(
    "delta_ri",
    "rules.default_inter_batch_gap_sec",
    "Gap between two consecutive batches of the same compound.",
    _CONFIRMED,
    0,
    "processing",
)


# ---------------------------------------------------------------------------
# Priority size and eligibility.
# ---------------------------------------------------------------------------

MAX_BATCHES_BY_COMPOUND = Parameter(
    "U_cm",
    "rules.max_batches_per_priority",
    "Hard batch cap per compound; a machine-specific entry overrides it.",
    _CONFIRMED,
    {},
    "limits",
)

MAX_BATCHES_BY_COMPOUND_MACHINE = Parameter(
    "U_cm^m",
    "rules.max_batches_per_compound_machine",
    "Machine-specific batch cap, taking precedence over the compound cap.",
    _PROVISIONAL,
    {},
    "limits",
)

MAX_BATCHES_DEFAULT = Parameter(
    "U_default",
    "rules.default_max_batches_per_priority",
    "Batch cap for a compound with no specific rule.",
    _CONFIRMED,
    999999,
    "limits",
)

MAX_BATCHES_FINAL = Parameter(
    "U_F",
    "rules.final_default_max_batches_per_priority",
    "Batch cap for Final compounds with no specific rule.",
    _CONFIRMED,
    60,
    "limits",
)

MAX_BATCHES_LINE_REWORK = Parameter(
    "U_LR",
    "rules.line_rework_max_batches_per_priority",
    "Batch cap for Line Rework compounds with no specific rule.",
    _CONFIRMED,
    30,
    "limits",
)

MIN_BATCHES_DEFAULT = Parameter(
    "L_i^min",
    "rules.default_min_batches_per_priority",
    "Minimum batches in one priority when lot sizing is enabled.",
    _PROVISIONAL,
    1,
    "limits",
)

ELIGIBILITY_BY_TYPE = Parameter(
    "e_cm^T",
    "rules.eligible_machines_by_type",
    "Which machines a compound type may run on, derived from the type taxonomy.",
    _PROVISIONAL,
    {},
    "eligibility",
)

TYPES_EXCLUDED_FROM_A = Parameter(
    "T_!A",
    "rules.a_excluded_types",
    (
        "Compound types that never run on A. Final compounds are mixed on B, and "
        "the CQR/900/MSL/White families are not Banbury operations at all."
    ),
    _PROVISIONAL,
    ["Final", "CQR", "900", "MSL", "White"],
    "eligibility",
)

TYPES_INCLUDED_ON_B = Parameter(
    "T_B",
    "rules.b_included_types",
    (
        "Compound types that B runs by default. A Final or an auxiliary family "
        "reaches B through this set; every other type needs b_extra_masters or "
        "b_permissive_master_mode."
    ),
    _PROVISIONAL,
    ["Final", "CQR", "900", "MSL", "White"],
    "eligibility",
)

FORCED_MACHINES_BY_TYPE = Parameter(
    "e_cm^forced",
    "rules.forced_machines_by_type",
    "Compound types restricted to a single machine, overriding every other rule.",
    _PROVISIONAL,
    {"Process Rework": ["A"], "CQR": ["B"], "900": ["B"]},
    "eligibility",
)

FORCED_MACHINES_BY_COMPOUND = Parameter(
    "e_cm^forced_compound",
    "rules.forced_machines_by_compound",
    "Individual compounds restricted to a single machine.",
    _PROVISIONAL,
    {"BHLVX": ["A"]},
    "eligibility",
)

B_EXTRA_MASTERS = Parameter(
    "b_extra",
    "rules.b_extra_masters",
    "Master compounds B may run even though the general type rule excludes them.",
    _CONFIRMED,
    ["DJKUW", "DHSUW"],
    "eligibility",
)

C_NORMAL_COMPOUNDS = Parameter(
    "C_normal",
    "rules.c_normal_compounds",
    "Compounds C may run outside the line-rework family.",
    _CONFIRMED,
    ["CHSUX", "CJKUX", "DHSUW", "DJKUW"],
    "eligibility",
)

C_LINE_REWORK_COMPOUNDS = Parameter(
    "C_LR",
    "rules.c_line_rework_compounds",
    "Line-rework compounds C may run.",
    _CONFIRMED,
    ["AHSUW", "AHTUW", "ZJKUW", "ZJKVW"],
    "eligibility",
)

EMERGENCY_ON_C_COMPOUNDS = Parameter(
    "b_emerg,C",
    "rules.emergency_on_c_compounds",
    "Compounds C may run only under an explicit emergency licence.",
    _CONFIRMED,
    ["BINVX"],
    "eligibility",
)

EMERGENCY_ON_B_COMPOUNDS = Parameter(
    "b_emerg,B",
    "rules.emergency_on_b_compounds",
    "Line-rework compounds B may run only under an explicit emergency licence.",
    _PROVISIONAL,
    [],
    "eligibility",
)

ELIGIBILITY_OVERRIDES = Parameter(
    "e_cm^override",
    "rules.eligibility_overrides",
    "Explicit per-compound machine list, overriding every type-derived rule.",
    _CONFIRMED,
    {},
    "eligibility",
)

BLOCKED_COMPOUNDS = Parameter(
    "e_cm^blocked",
    "scenario.blocked_compounds",
    "Compounds excluded from scheduling in this scenario.",
    _CONFIRMED,
    [],
    "eligibility",
)


# ---------------------------------------------------------------------------
# Line rework coverage.
# ---------------------------------------------------------------------------

LINE_REWORK_FRACTION = Parameter(
    "rho_LR",
    "rules.line_rework_daily_fraction",
    (
        "Maximum line-rework batches per day as a fraction of the parent "
        "compound's reference quantity. The plant text says 30% but the worked "
        "example is 20 of 60, so the denominator is not yet agreed."
    ),
    _PROVISIONAL,
    0.30,
    "line_rework",
)

LINE_REWORK_BASE = Parameter(
    "Q_p^base",
    "scenario.line_rework_base_by_compound",
    (
        "Explicit reference quantity for the line-rework cap, by parent compound. "
        "Absent means the cap uses usable inventory plus planned batches."
    ),
    _UNSET,
    None,
    "line_rework",
)

LINE_REWORK_ITEMS = Parameter(
    "L_p",
    "rules.line_rework_items_by_parent",
    (
        "Line-rework items belonging to each parent final compound, so the cap is "
        "applied per parent instead of per requested item."
    ),
    _PROVISIONAL,
    {},
    "line_rework",

)


# ---------------------------------------------------------------------------
# Special finals and their separation.
# ---------------------------------------------------------------------------

SPECIAL_FINAL_COMPOUNDS = Parameter(
    "C_B8",
    "rules.special_final_120min_compounds",
    "Final compounds with a special batch cap and a minimum separation.",
    _CONFIRMED,
    ["GIKUW", "GILUW", "GJKVW"],
    "special_final",
)

SPECIAL_FINAL_SEPARATION = Parameter(
    "tau_sep",
    "rules.special_final_min_separation_sec",
    "Minimum time between two lots of the same special final compound.",
    _CONFIRMED,
    7200,
    "special_final",
)

SPECIAL_FINAL_APPLIES_ACROSS_MACHINES = Parameter(
    "tau_sep^m",
    "rules.special_final_separation_ignores_machine",
    (
        "Whether the separation still holds when the two lots run on different "
        "machines. The plant wording says it is independent of adjacency."
    ),
    _PROVISIONAL,
    True,
    "special_final",
)


# ---------------------------------------------------------------------------
# Heavy masters and weighing.
# ---------------------------------------------------------------------------

HEAVY_MASTERS = Parameter(
    "H_A",
    "rules.weighing_heavy_masters",
    "Heavy Master compounds that influence the spacing rule on A.",
    _PROVISIONAL,
    [],
    "weighing",
)

SEMI_HEAVY_MASTERS = Parameter(
    "H_A^semi",
    "rules.weighing_semi_heavy_masters",
    "Semi-heavy compounds. They do not count as relief for the spacing rule.",
    _PROVISIONAL,
    [],
    "weighing",
)

HEAVY_MASTER_MACHINES = Parameter(
    "H^m",
    "rules.heavy_master_machines",
    "Machines on which the heavy-master spacing rule applies.",
    _PROVISIONAL,
    ["A"],
    "weighing",
)

WEIGHING_RELEASE_SECONDS = Parameter(
    "R_i^prep",
    "scenario.weighing_lead_sec",
    "Preparation lead applied to a heavy Master1 that has not been weighed yet.",
    _CONFIRMED,
    7200,
    "weighing",
)

WEIGHING_RELEASE_TYPES = Parameter(
    "T_prep",
    "scenario.weighing_release_types",
    "Compound types the weighing lead applies to.",
    _CONFIRMED,
    ["Master 1"],
    "weighing",

)


# ---------------------------------------------------------------------------
# Calendar, capacity tiers and downtime.
# ---------------------------------------------------------------------------

SHIFT_OPTION_SELECTION = Parameter(
    "t_o",
    "shift_extension_policy.selection",
    (
        "How a shift option is chosen: a decision variable inside the MILP, or a "
        "fixed calendar. Only a fixed calendar is implemented, so 'milp_decision' "
        "is rejected rather than treated as the fixed calendar."
    ),
    _PROVISIONAL,
    "fixed_calendar",
    "calendar",
)

SHIFT_OPTION_SELECTION_VALUES = ("fixed_calendar",)

SHIFT_OPTION_COST = Parameter(
    "kappa_mo",
    "shift_extension_policy.tiers[].cost",
    "Cost of one shift option; the regular option must be free.",
    _PROVISIONAL,
    0.0,
    "calendar",
)

SHIFT_OPTION_EXTRA = Parameter(
    "omega_o",
    "shift_extension_policy.tiers[].extra_sec",
    "Extra productive seconds bought by one shift option.",
    _PROVISIONAL,
    0,
    "calendar",
)

SOFT_DOWNTIME_PENALTY = Parameter(
    "pi_mw",
    "rules.soft_downtime_penalty",
    (
        "Cost per second of producing inside a soft outage window. Declared by the "
        "model but not built: a soft interval is rejected at validation instead of "
        "being silently treated as hard."
    ),
    _UNSET,
    None,
    "calendar",
)

DOWNTIME_KIND = Parameter(
    "k_mw",
    "machine_downtime[].kind",
    (
        "Whether an outage interval is hard (never producible) or soft "
        "(penalised). Only hard is implemented, so a soft interval fails fast."
    ),
    _UNSET,
    None,
    "calendar",
)

DOWNTIME_KIND_VALUES = ("hard",)


# ---------------------------------------------------------------------------
# Replanning.
# ---------------------------------------------------------------------------

REPLAN_TIME = Parameter(
    "t_0",
    "scenario.replan_time_sec",
    "Wall-clock offset of the replanning instant inside the horizon.",
    _PROVISIONAL,
    0,
    "replanning",
)

FREEZE_HORIZON = Parameter(
    "tau_freeze",
    "scenario.freeze_until_sec",
    "Work committed before this time is not rescheduled.",
    _PROVISIONAL,
    None,
    "replanning",
)

FREEZE_SCOPE = Parameter(
    "I_fr",
    "scenario.freeze_scope",
    (
        "Per machine, which compound types are frozen in the first hours after "
        "replanning."
    ),
    _CONFIRMED,
    {
        "A": ["Master 1", "Master 2"],
        "B": ["Final", "Master 2"],
        "C": ["all"],
    },
    "replanning",
)

FREEZE_SCOPE_MACHINES = Parameter(
    "m_fr",
    "rules.freeze_scope_machines",
    (
        "Machines that participate in the two-hour replanning freeze. null means "
        "every machine the plant defines."
    ),
    _UNSET,
    None,
    "replanning",
)

BASELINE_ASSIGNMENT = Parameter(
    "x_im^base",
    "scenario.baseline_schedule",
    "Prior committed assignment used as the reference plan for stability.",
    _PROVISIONAL,
    {},
    "replanning",
)


# ---------------------------------------------------------------------------
# Emergent permissions.
# ---------------------------------------------------------------------------

REWORK_ON_B_LICENSE = Parameter(
    "b_BRW",
    "rules.rework_on_b_license",
    (
        "Whether rework may run on B when C has been unavailable for longer than "
        "the trigger. 0 denies, 1 permits, null leaves the licence with QA."
    ),
    _UNSET,
    None,
    "permission",
)

REWORK_ON_B_TRIGGER_SECONDS = Parameter(
    "theta_C",
    "rules.rework_on_b_trigger_sec",
    "How long C must be unavailable before the B rework licence activates.",
    _PROVISIONAL,
    86400,
    "permission",
)

EMERGENCY_BINVX_ON_C = Parameter(
    "b_BINVX,C",
    "scenario.allow_emergency_binvx_on_c",
    "Emergency eligibility exception for BINVX on C.",
    _CONFIRMED,
    False,
    "permission",
)

EMERGENCY_LINE_REWORK_ON_B = Parameter(
    "b_LR,B",
    "scenario.allow_emergency_line_rework_on_b",
    "Emergency eligibility exception for line rework on B.",
    _CONFIRMED,
    False,
    "permission",
)

B_PERMISSIVE_MASTER_MODE = Parameter(
    "b_BM",
    "rules.b_permissive_master_mode",
    "Whether B may routinely run every Master type.",
    _CONFIRMED,
    False,
    "permission",
)


# ---------------------------------------------------------------------------
# Maintenance.
# ---------------------------------------------------------------------------

BLADDER_CYCLE_DAYS = Parameter(
    "T_bladder",
    "rules.bladder_maintenance.cycle_days",
    (
        "Days between bladder maintenance stops. Active only once maintenance "
        "confirms the cycle and the equipment scope."
    ),
    _UNSET,
    None,
    "maintenance",
)

BLADDER_LAST_SERVICE = Parameter(
    "t_bladder",
    "rules.bladder_maintenance.last_service_day",
    "Day index of the last completed bladder service.",
    _UNSET,
    None,
    "maintenance",
)

BLADDER_SINGLE_BATCH = Parameter(
    "q_bladder",
    "rules.bladder_maintenance.single_batch_compounds",
    "Compounds produced one batch per maintenance cycle.",
    _PROVISIONAL,
    [],
    "maintenance",
)


# ---------------------------------------------------------------------------
# Time bounds.
# ---------------------------------------------------------------------------

LATEST_END_BY_COMPOUND = Parameter(
    "E_i^max",
    "scenario.latest_end_sec_by_compound",
    "Explicit latest completion bound per compound, in horizon seconds.",
    _UNSET,
    None,
    "bounds",
)

EARLIEST_START_BY_COMPOUND = Parameter(
    "S_i^min",
    "scenario.earliest_start_sec_by_compound",
    "Explicit earliest start bound per compound, in horizon seconds.",
    _PROVISIONAL,
    {},
    "bounds",
)

HORIZON_EXTENDS_BEYOND_DUE = Parameter(
    "H>D",
    "scenario.allow_horizon_beyond_due",
    (
        "Whether the planning horizon may extend past the demand deadline so "
        "late demand is still scheduled."
    ),
    _CONFIRMED,
    True,
    "bounds",
)


# ---------------------------------------------------------------------------
# Objective.
# ---------------------------------------------------------------------------

OBJECTIVE_LEXICOGRAPHIC = Parameter(
    "min_lex",
    "scenario.objective_levels",
    (
        "Ordered objective terms. The model proposes shortage, end-shortfall, "
        "weighted lateness, shift-option cost, heavy-master spacing violation."
    ),
    _PROVISIONAL,
    [
        "unmet_demand",
        "horizon_shortage",
        "weighted_lateness",
        "shift_option_cost",
        "heavy_master_spacing",
    ],
    "objective",
)

OBJECTIVE_STAGE_ORDERS = Parameter(
    "min_lex^engine",
    "objective_stage_order",
    "Explicit lexicographic stage order per engine and objective policy version.",
    _PROVISIONAL,
    {},
    "objective",
)

SHORT_TERM_WEIGHT = Parameter(
    "L",
    "scenario.short_term_weight",
    "Weight applied to weighted lateness in the objective.",
    _PROVISIONAL,
    1.0,
    "objective",
)

SPACING_VIOLATION_WEIGHT = Parameter(
    "nu",
    "scenario.spacing_violation_weight",
    (
        "Weight of the heavy-master spacing violation. Zero makes the rule hard "
        "instead of penalised."
    ),
    _PROVISIONAL,
    1.0,
    "objective",
)


# ---------------------------------------------------------------------------
# Service and inventory.
# ---------------------------------------------------------------------------

DUE_SECONDS = Parameter(
    "D_i",
    "scenario.due_by_product_sec",
    "Per-product delivery deadline in horizon seconds.",
    _CONFIRMED,
    {},
    "service",
)

DEFAULT_DUE_SECONDS = Parameter(
    "D_i^default",
    "scenario.default_due_sec",
    "Deadline used for a product with no explicit due date.",
    _CONFIRMED,
    86400,
    "service",
)

DEMAND_BY_PRODUCT = Parameter(
    "d_c",
    "scenario.demand_by_product",
    "Final demand per product.",
    _CONFIRMED,
    {},
    "service",
)

OPENING_INVENTORY = Parameter(
    "Q_l",
    "scenario.opening_inventory_lots",
    (
        "Opening stock as discrete lots with quantity, release time and optional "
        "expiry, instead of one scalar per compound."
    ),
    _UNSET,
    None,
    "service",
)

OPENING_LOT_EXPIRY = Parameter(
    "d_l",
    "scenario.opening_inventory_lots[].expiry_sec",
    "Expiry of one opening lot, in horizon seconds.",
    _UNSET,
    None,
    "service",
)

HARD_DUE_DATES = Parameter(
    "hard_due",
    "scenario.hard_due_dates",
    "Whether delivery deadlines are feasibility constraints instead of penalties.",
    _CONFIRMED,
    False,
    "service",
)


REGISTRY: Tuple[Parameter, ...] = (
    DAY_SECONDS,
    HOUR_SECONDS,
    AGE_MIN_DEFAULT_SECONDS,
    AGE_MAX_DEFAULT_SECONDS,
    AGE_MEASURED_FROM,
    SETUP_BASE_SECONDS,
    SETUP_PAIRWISE,
    SETUP_INITIAL,
    SETUP_FIRST_PRIORITY,
    CLEANING_MULTIPLIER,
    CLEANING_AS_OPERATION,
    CLEANING_DEBT_CARRY,
    CLEANER_COMPOUND,
    PRE_CLEAN_COMPOUNDS_B,
    PRE_CLEAN_COMPOUNDS_C,
    C_ZFLAP_CLEAN_SECONDS,
    C_INITIAL_CONTAMINATION,
    FCQRW_BEFORE_START,
    PRE_CLEAN_COMPOUNDS_B_900,
    FCQRW_COMPOUND,
    MIX_TIME,
    LOAD_UNLOAD_SECONDS,
    LOAD_UNLOAD_COUNTS,
    FIXED_INSIDE_PRIORITY,
    INTER_BATCH_GAP_SECONDS,
    MAX_BATCHES_BY_COMPOUND,
    MAX_BATCHES_BY_COMPOUND_MACHINE,
    MAX_BATCHES_DEFAULT,
    MAX_BATCHES_FINAL,
    MAX_BATCHES_LINE_REWORK,
    MIN_BATCHES_DEFAULT,
    ELIGIBILITY_BY_TYPE,
    TYPES_EXCLUDED_FROM_A,
    TYPES_INCLUDED_ON_B,
    FORCED_MACHINES_BY_TYPE,
    FORCED_MACHINES_BY_COMPOUND,
    B_EXTRA_MASTERS,
    C_NORMAL_COMPOUNDS,
    C_LINE_REWORK_COMPOUNDS,
    EMERGENCY_ON_C_COMPOUNDS,
    EMERGENCY_ON_B_COMPOUNDS,
    ELIGIBILITY_OVERRIDES,
    BLOCKED_COMPOUNDS,
    LINE_REWORK_FRACTION,
    LINE_REWORK_BASE,
    LINE_REWORK_ITEMS,
    SPECIAL_FINAL_COMPOUNDS,
    SPECIAL_FINAL_SEPARATION,
    SPECIAL_FINAL_APPLIES_ACROSS_MACHINES,
    HEAVY_MASTERS,
    SEMI_HEAVY_MASTERS,
    HEAVY_MASTER_MACHINES,
    WEIGHING_RELEASE_SECONDS,
    WEIGHING_RELEASE_TYPES,
    SHIFT_OPTION_SELECTION,
    SHIFT_OPTION_COST,
    SHIFT_OPTION_EXTRA,
    SOFT_DOWNTIME_PENALTY,
    DOWNTIME_KIND,
    REPLAN_TIME,
    FREEZE_HORIZON,
    FREEZE_SCOPE,
    FREEZE_SCOPE_MACHINES,
    BASELINE_ASSIGNMENT,
    REWORK_ON_B_LICENSE,
    REWORK_ON_B_TRIGGER_SECONDS,
    EMERGENCY_BINVX_ON_C,
    EMERGENCY_LINE_REWORK_ON_B,
    B_PERMISSIVE_MASTER_MODE,
    BLADDER_CYCLE_DAYS,
    BLADDER_LAST_SERVICE,
    BLADDER_SINGLE_BATCH,
    LATEST_END_BY_COMPOUND,
    EARLIEST_START_BY_COMPOUND,
    HORIZON_EXTENDS_BEYOND_DUE,
    OBJECTIVE_LEXICOGRAPHIC,
    OBJECTIVE_STAGE_ORDERS,
    SHORT_TERM_WEIGHT,
    SPACING_VIOLATION_WEIGHT,
    DUE_SECONDS,
    DEFAULT_DUE_SECONDS,
    DEMAND_BY_PRODUCT,
    OPENING_INVENTORY,
    OPENING_LOT_EXPIRY,
    HARD_DUE_DATES,
)

BY_SYMBOL: Dict[str, Parameter] = {}
BY_KEY: Dict[str, Parameter] = {}
for _parameter in REGISTRY:
    if _parameter.symbol in BY_SYMBOL:
        raise RuntimeError(
            f"duplicate model symbol in registry: {_parameter.symbol}"
        )
    if _parameter.key in BY_KEY:
        raise RuntimeError(
            f"duplicate configuration key in registry: {_parameter.key}"
        )
    BY_SYMBOL[_parameter.symbol] = _parameter
    BY_KEY[_parameter.key] = _parameter


def _dotted(container: Any, path: str) -> Tuple[bool, Any]:
    """Walk a dotted path, reporting whether the leaf key was present."""
    parts = path.split(".")
    cursor: Any = container
    for part in parts[:-1]:
        if not isinstance(cursor, Mapping):
            return False, None
        if part not in cursor:
            return False, None
        cursor = cursor[part]
    if not isinstance(cursor, Mapping):
        return False, None
    leaf = parts[-1]
    if leaf not in cursor:
        return False, None
    return True, cursor[leaf]


_SCENARIO_PREFIX = "scenario."
_PLANT_PREFIX = "plant."


def lookup(
    key: str, plant: Mapping[str, Any], scenario: Mapping[str, Any]
) -> Tuple[bool, Any]:
    """Find a configuration value by registry key.

    A ``scenario.`` or ``plant.`` prefix names the owning document and is stripped
    before the path is walked. An unprefixed key is searched in the plant first,
    because plant parameters outnumber scenario parameters and several names such
    as ``objective_stage_order`` could legitimately live in either file.
    """
    if key.startswith(_SCENARIO_PREFIX):
        return _dotted(scenario, key[len(_SCENARIO_PREFIX) :])
    if key.startswith(_PLANT_PREFIX):
        return _dotted(plant, key[len(_PLANT_PREFIX) :])

    plant_hit = _dotted(plant, key)
    if plant_hit[0]:
        return plant_hit
    return _dotted(scenario, key)


def resolve(
    parameter: Parameter,
    plant: Mapping[str, Any],
    scenario: Mapping[str, Any],
) -> Tuple[Any, Provenance]:
    """Return ``(value, provenance)`` for one parameter.

    A key present in the configuration always wins over the registered default.
    An explicit ``null`` withdraws the default: the result becomes ``UNSET`` so
    the matching constraint switches off instead of using an unconfirmed number.
    """
    present, value = lookup(parameter.key, plant, scenario)
    if present:
        if value is None:
            return None, Provenance.UNSET
        return value, parameter.provenance
    return parameter.default, parameter.provenance


def provisional_report(
    plant: Mapping[str, Any],
    scenario: Mapping[str, Any],
) -> List[Dict[str, Any]]:
    """List every parameter that is not backed by a signed plant value.

    The result is sorted by section so it can be pasted into a sign-off sheet.
    """
    rows: List[Dict[str, Any]] = []
    for parameter in sorted(REGISTRY, key=lambda p: (p.section, p.symbol)):
        if parameter.provenance is Provenance.CONFIRMED:
            continue
        present, _ = lookup(parameter.key, plant, scenario)
        rows.append(
            {
                "symbol": parameter.symbol,
                "key": parameter.key,
                "section": parameter.section,
                "state": parameter.provenance.value,
                "configured": present,
                "default": parameter.default,
                "description": parameter.description,
            }
        )
    return rows


# ---------------------------------------------------------------------------
# Validated typed accessors. These are the only sanctioned way for solver code
# to read a parameter, so a bad value fails at the boundary with the key in the
# message instead of deep inside a solve.
# ---------------------------------------------------------------------------


def strict_bool(value: Any, key: str) -> bool:
    if isinstance(value, bool):
        return value
    raise ValueError(f"{key} must be a boolean, got {value!r}")


def nonnegative_seconds(value: Any, key: str) -> int:
    if isinstance(value, bool):
        raise ValueError(f"{key} must be a non-negative integer number of seconds")
    try:
        parsed = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"{key} must be numeric, got {value!r}") from exc
    if not math.isfinite(parsed) or parsed < 0:
        raise ValueError(f"{key} must be finite and non-negative, got {value!r}")
    if abs(parsed - round(parsed)) > 1e-9:
        raise ValueError(f"{key} must be integer seconds, got {value!r}")
    return int(round(parsed))


def positive_seconds(value: Any, key: str) -> int:
    parsed = nonnegative_seconds(value, key)
    if parsed <= 0:
        raise ValueError(f"{key} must be a positive number of seconds")
    return parsed


def positive_int(value: Any, key: str) -> int:
    parsed = nonnegative_seconds(value, key)
    if parsed <= 0:
        raise ValueError(f"{key} must be a positive integer")
    return parsed


def unit_fraction(value: Any, key: str) -> float:
    try:
        parsed = float(value)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f"{key} must be numeric, got {value!r}") from exc
    if not math.isfinite(parsed) or not (0.0 <= parsed <= 1.0):
        raise ValueError(f"{key} must be between 0 and 1, got {value!r}")
    return parsed


def compound_set(value: Any, key: str) -> Tuple[str, ...]:
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
        raise ValueError(f"{key} must be a list of compound codes")
    return tuple(str(item) for item in value)


def compound_map(value: Any, key: str) -> Dict[str, Any]:
    if not isinstance(value, Mapping):
        raise ValueError(f"{key} must be a mapping keyed by compound code")
    return {str(name): item for name, item in value.items()}


def machine_map(value: Any, key: str) -> Dict[str, Any]:
    if not isinstance(value, Mapping):
        raise ValueError(f"{key} must be a mapping keyed by machine")
    return {str(name): item for name, item in value.items()}


def enum_value(
    value: Any, key: str, allowed: Sequence[Any], *, default: Optional[str] = None
) -> str:
    text = str(value).strip()
    if text not in [str(item) for item in allowed]:
        listed = ", ".join(str(item) for item in allowed)
        fallback = "" if default is None else f"; default {default!r}"
        raise ValueError(
            f"{key}={text!r} is not implemented; supported value(s): "
            + listed
            + fallback
        )
    return text


def nested_seconds_map(
    value: Any, key: str, known_compounds: Optional[set] = None
) -> Dict[str, Dict[str, int]]:
    if not isinstance(value, Mapping):
        raise ValueError(f"{key} must be a mapping of compound to machine to seconds")
    out: Dict[str, Dict[str, int]] = {}
    for compound, row in value.items():
        name = str(compound)
        if known_compounds is not None and name not in known_compounds:
            raise ValueError(f"{key} references unknown compound {name!r}")
        if not isinstance(row, Mapping):
            raise ValueError(f"{key}[{name!r}] must be a mapping of machine to seconds")
        out[name] = {
            str(machine): nonnegative_seconds(
                seconds, f"{key}[{name!r}][{machine!r}]"
            )
            for machine, seconds in row.items()
        }
    return out


def validate_parameter_contract(
    plant: Mapping[str, Any],
    scenario: Mapping[str, Any],
) -> List[Dict[str, Any]]:
    """Structural validation of the parameter surface.

    Returns preflight-shaped error rows so this can be merged into the existing
    report instead of raising on the first problem.
    """
    errors: List[Dict[str, Any]] = []

    def add(rule: str, detail: str, **context: Any) -> None:
        errors.append({"rule": rule, "detail": detail, **context})

    compounds = plant.get("compounds", {})
    known_compounds = (
        {str(name) for name in compounds} if isinstance(compounds, Mapping) else set()
    )
    machines = plant.get("machines", {})
    known_machines = (
        {str(name) for name in machines} if isinstance(machines, Mapping) else set()
    )

    rules = plant.get("rules", {})
    if not isinstance(rules, Mapping):
        add("parameter_rules", "plant.rules must be a mapping")
        rules = {}

    for parameter, allowed in (
        (AGE_MEASURED_FROM, AGEING_REFERENCE_VALUES),
        (LOAD_UNLOAD_COUNTS, LOAD_UNLOAD_COUNTS_VALUES),
        (SHIFT_OPTION_SELECTION, SHIFT_OPTION_SELECTION_VALUES),
    ):
        default = parameter.default
        if default is not None and default not in allowed:
            add(
                "parameter_default",
                f"registered default {default!r} for {parameter.key} is not one of "
                + ", ".join(allowed),
                key=parameter.key,
            )

    def read(parameter: Parameter) -> Any:
        present, value = lookup(parameter.key, plant, scenario)
        if present:
            return value
        return parameter.default

    def is_configured(parameter: Parameter) -> bool:
        return lookup(parameter.key, plant, scenario)[0]

    def check(rule: str, parameter: Parameter, parser) -> None:
        """Validate one parameter, telling the parser whether it was configured.

        Machine-name checks only make sense for a value the user wrote. A
        registered default such as ``between_priority_sec {A,B,C}`` names the
        production plant and must not be rejected for a plant that defines one
        mixer, so the configured flag is passed through to the parser.
        """
        try:
            parser(read(parameter), parameter.key, is_configured(parameter))
        except ValueError as exc:
            add(rule, str(exc), key=parameter.key)

    def value_only(parser):
        def call(value: Any, key: str, _configured: bool) -> Any:
            return parser(value, key)

        return call

    def machine_seconds(value: Any, key: str, configured: bool) -> None:
        return _validate_machine_seconds(value, key, known_machines, configured)

    def machine_names(value: Any, key: str, configured: bool) -> None:
        return _validate_machine_names(value, key, known_machines, configured)

    check("parameter_seconds", AGE_MIN_DEFAULT_SECONDS, value_only(nonnegative_seconds))
    check("parameter_fraction", LINE_REWORK_FRACTION, value_only(unit_fraction))
    check(
        "parameter_seconds",
        C_ZFLAP_CLEAN_SECONDS,
        value_only(nonnegative_seconds),
    )
    check("parameter_integer", CLEANING_MULTIPLIER, value_only(positive_int))
    check("parameter_integer", MAX_BATCHES_FINAL, value_only(positive_int))
    check(
        "parameter_integer", MAX_BATCHES_LINE_REWORK, value_only(positive_int)
    )
    check("parameter_integer", MAX_BATCHES_DEFAULT, value_only(positive_int))
    check("parameter_integer", MIN_BATCHES_DEFAULT, value_only(positive_int))
    check(
        "parameter_seconds",
        WEIGHING_RELEASE_SECONDS,
        value_only(nonnegative_seconds),
    )
    check(
        "parameter_seconds",
        REWORK_ON_B_TRIGGER_SECONDS,
        value_only(nonnegative_seconds),
    )
    check("parameter_integer", DAY_SECONDS, value_only(positive_int))
    check("parameter_integer", HOUR_SECONDS, value_only(positive_int))
    check(
        "parameter_seconds",
        SPECIAL_FINAL_SEPARATION,
        value_only(nonnegative_seconds),
    )
    check("parameter_seconds", SETUP_BASE_SECONDS, machine_seconds)
    check("parameter_machine_set", HEAVY_MASTER_MACHINES, machine_names)

    for parameter in (
        SPECIAL_FINAL_COMPOUNDS,
        PRE_CLEAN_COMPOUNDS_B,
        PRE_CLEAN_COMPOUNDS_C,
        PRE_CLEAN_COMPOUNDS_B_900,
        HEAVY_MASTERS,
        SEMI_HEAVY_MASTERS,
        WEIGHING_RELEASE_TYPES,
        BLADDER_SINGLE_BATCH,
        B_EXTRA_MASTERS,
        C_NORMAL_COMPOUNDS,
        C_LINE_REWORK_COMPOUNDS,
        EMERGENCY_ON_C_COMPOUNDS,
        EMERGENCY_ON_B_COMPOUNDS,
        TYPES_EXCLUDED_FROM_A,
        TYPES_INCLUDED_ON_B,
        BLOCKED_COMPOUNDS,
    ):
        try:
            compound_set(read(parameter), parameter.key)
        except ValueError as exc:
            add("parameter_compound_set", str(exc), key=parameter.key)

    for parameter in (LOAD_UNLOAD_SECONDS, FIXED_INSIDE_PRIORITY):
        try:
            nested_seconds_map(read(parameter), parameter.key, known_compounds)
        except ValueError as exc:
            add("parameter_seconds_map", str(exc), key=parameter.key)

    for parameter in (MAX_BATCHES_BY_COMPOUND, LINE_REWORK_ITEMS):
        try:
            compound_map(read(parameter), parameter.key)
        except ValueError as exc:
            add("parameter_compound_map", str(exc), key=parameter.key)

    try:
        compound_map(read(MAX_BATCHES_BY_COMPOUND), MAX_BATCHES_BY_COMPOUND.key)
    except ValueError:
        pass
    else:
        for compound, cap in compound_map(
            read(MAX_BATCHES_BY_COMPOUND), MAX_BATCHES_BY_COMPOUND.key
        ).items():
            if compound not in known_compounds:
                add(
                    "parameter_compound_map",
                    f"{MAX_BATCHES_BY_COMPOUND.key} references unknown compound "
                    f"{compound!r}",
                    key=MAX_BATCHES_BY_COMPOUND.key,
                    compound=compound,
                )
            try:
                positive_int(cap, f"{MAX_BATCHES_BY_COMPOUND.key}[{compound!r}]")
            except ValueError as exc:
                add("parameter_batch_cap", str(exc), key=MAX_BATCHES_BY_COMPOUND.key)

    for parameter, allowed in (
        (AGE_MEASURED_FROM, AGEING_REFERENCE_VALUES),
        (LOAD_UNLOAD_COUNTS, LOAD_UNLOAD_COUNTS_VALUES),
        (SHIFT_OPTION_SELECTION, SHIFT_OPTION_SELECTION_VALUES),
        (CLEANING_AS_OPERATION, CLEANING_AS_OPERATION_VALUES),
        (HORIZON_EXTENDS_BEYOND_DUE, HORIZON_FLAG_VALUES),
        (SPECIAL_FINAL_APPLIES_ACROSS_MACHINES, HORIZON_FLAG_VALUES),
        (B_PERMISSIVE_MASTER_MODE, HORIZON_FLAG_VALUES),
        (EMERGENCY_BINVX_ON_C, HORIZON_FLAG_VALUES),
        (EMERGENCY_LINE_REWORK_ON_B, HORIZON_FLAG_VALUES),
        (HARD_DUE_DATES, HORIZON_FLAG_VALUES),
    ):
        try:
            enum_value(read(parameter), parameter.key, allowed)
        except ValueError as exc:
            add("parameter_enum", str(exc), key=parameter.key)

    for parameter in (CLEANING_DEBT_CARRY, REWORK_ON_B_LICENSE):
        raw = read(parameter)
        if raw is not None and raw not in (0, 1, True, False):
            add(
                "parameter_flag",
                f"{parameter.key} must be 0/1, true/false or null, got {raw!r}",
                key=parameter.key,
            )

    for parameter in (DOWNTIME_KIND,):
        rows = scenario.get("machine_downtime") or {}
        if isinstance(rows, Mapping):
            for machine, intervals in rows.items():
                if not isinstance(intervals, (list, tuple)):
                    continue
                for index, interval in enumerate(intervals):
                    if not isinstance(interval, Mapping):
                        continue
                    kind = interval.get("kind")
                    if kind is not None and str(kind) not in DOWNTIME_KIND_VALUES:
                        add(
                            "parameter_enum",
                            f"machine_downtime[{machine}][{index}].kind={kind!r} "
                            "is not implemented; supported value(s): "
                            + ", ".join(DOWNTIME_KIND_VALUES),
                            key=parameter.key,
                            machine=str(machine),
                        )

    try:
        _validate_transition_setup(rules, known_compounds, known_machines, add)
    except ValueError as exc:
        add("parameter_setup_matrix", str(exc))

    try:
        _validate_freeze_scope(
            read(FREEZE_SCOPE), known_machines, add, is_configured(FREEZE_SCOPE)
        )
    except ValueError as exc:
        add("parameter_freeze_scope", str(exc))

    return errors


def _validate_machine_names(
    value: Any, key: str, known_machines: set, configured: bool
) -> None:
    for machine in compound_set(value, key):
        if configured and machine not in known_machines:
            raise ValueError(f"{key} references unknown machine {machine!r}")


def _validate_machine_seconds(
    value: Any, key: str, known_machines: set, configured: bool = True
) -> None:
    if not isinstance(value, Mapping):
        raise ValueError(f"{key} must be a mapping of machine to seconds")
    for machine, seconds in value.items():
        if configured and str(machine) not in known_machines:
            raise ValueError(
                f"{key} references unknown machine {str(machine)!r}"
            )
        nonnegative_seconds(seconds, f"{key}[{str(machine)!r}]")


def _validate_transition_setup(
    rules: Mapping[str, Any],
    known_compounds: set,
    known_machines: set,
    add,
) -> None:
    matrix = rules.get("setup_sec_by_transition")
    if matrix is None:
        return
    if not isinstance(matrix, Mapping):
        raise ValueError("rules.setup_sec_by_transition must be a mapping")
    for machine, rows in matrix.items():
        if str(machine) not in known_machines:
            add(
                "parameter_setup_matrix",
                "setup_sec_by_transition references unknown machine",
                machine=str(machine),
            )
            continue
        if not isinstance(rows, Mapping):
            add(
                "parameter_setup_matrix",
                "transition setup rows must map a compound to its targets",
                machine=str(machine),
            )
            continue
        for previous, targets in rows.items():
            if str(previous) not in known_compounds:
                add(
                    "parameter_setup_matrix",
                    "transition setup references unknown predecessor compound",
                    machine=str(machine),
                    compound=str(previous),
                )
            if not isinstance(targets, Mapping):
                add(
                    "parameter_setup_matrix",
                    "transition setup row must map the next compound to seconds",
                    machine=str(machine),
                    compound=str(previous),
                )
                continue
            for following, seconds in targets.items():
                if str(following) not in known_compounds:
                    add(
                        "parameter_setup_matrix",
                        "transition setup references unknown target compound",
                        machine=str(machine),
                        compound=str(following),
                    )
                try:
                    nonnegative_seconds(
                        seconds,
                        "setup_sec_by_transition"
                        f"[{machine}][{previous}][{following}]",
                    )
                except ValueError as exc:
                    add("parameter_setup_matrix", str(exc))


def _validate_freeze_scope(
    value: Any, known_machines: set, add, configured: bool = True
) -> None:
    if not isinstance(value, Mapping):
        raise ValueError("scenario.freeze_scope must be a mapping of machine to types")
    for machine, types in value.items():
        # The registered default names the production plant's own machines, so it
        # is only meaningful to check machine names against a value the user wrote.
        if configured and str(machine) not in known_machines:
            add(
                "parameter_freeze_scope",
                "freeze_scope references unknown machine",
                machine=str(machine),
            )
            continue
        compound_set(types, f"scenario.freeze_scope[{str(machine)!r}]")
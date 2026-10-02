"""Resolved plant rules consumed by the scheduling code.

:mod:`banbury_aps.model_parameters` declares what each model parameter means and
how trustworthy its current value is. This module turns that declaration into a
validated value object, so solver code never reaches for a literal: it asks for
``rules.setup.pairwise_sec(...)`` instead of hard-coding a transition table.

Every field here reproduces the behaviour that existed before parameterization
when its configuration key is absent, so adding this layer is not a semantic
change on its own.
"""

from __future__ import annotations

from dataclasses import dataclass
from collections.abc import Mapping
from typing import Any, Dict, Optional, Tuple

from .model_parameters import (
    B_EXTRA_MASTERS,
    B_PERMISSIVE_MASTER_MODE,
    BLOCKED_COMPOUNDS,
    C_LINE_REWORK_COMPOUNDS,
    C_NORMAL_COMPOUNDS,
    CLEANING_MULTIPLIER,
    CLEANER_COMPOUND,
    C_ZFLAP_CLEAN_SECONDS,
    ELIGIBILITY_BY_TYPE,
    ELIGIBILITY_OVERRIDES,
    EMERGENCY_BINVX_ON_C,
    EMERGENCY_LINE_REWORK_ON_B,
    EMERGENCY_ON_B_COMPOUNDS,
    EMERGENCY_ON_C_COMPOUNDS,
    FCQRW_COMPOUND,
    FIXED_INSIDE_PRIORITY,
    FORCED_MACHINES_BY_COMPOUND,
    FORCED_MACHINES_BY_TYPE,
    HEAVY_MASTER_MACHINES,
    HEAVY_MASTERS,
    INTER_BATCH_GAP_SECONDS,
    LINE_REWORK_FRACTION,
    LOAD_UNLOAD_COUNTS,
    LOAD_UNLOAD_COUNTS_VALUES,
    LOAD_UNLOAD_SECONDS,
    MAX_BATCHES_BY_COMPOUND,
    MAX_BATCHES_BY_COMPOUND_MACHINE,
    MAX_BATCHES_DEFAULT,
    MAX_BATCHES_FINAL,
    MAX_BATCHES_LINE_REWORK,
    MIN_BATCHES_DEFAULT,
    PRE_CLEAN_COMPOUNDS_B,
    PRE_CLEAN_COMPOUNDS_B_900,
    PRE_CLEAN_COMPOUNDS_C,
    SEMI_HEAVY_MASTERS,
    SETUP_BASE_SECONDS,
    SETUP_FIRST_PRIORITY,
    SETUP_INITIAL,
    SETUP_PAIRWISE,
    SPECIAL_FINAL_APPLIES_ACROSS_MACHINES,
    SPECIAL_FINAL_COMPOUNDS,
    SPECIAL_FINAL_SEPARATION,
    TYPES_EXCLUDED_FROM_A,
    TYPES_INCLUDED_ON_B,
    Parameter,
    compound_map,
    compound_set,
    enum_value,
    machine_map,
    nested_seconds_map,
    nonnegative_seconds,
    positive_int,
    resolve,
    strict_bool,
    unit_fraction,
)


@dataclass(frozen=True)
class ProcessingRules:
    """Duration components of one priority, model symbols tau, lambda, phi."""

    inter_batch_gap_default_sec: int
    inter_batch_gap_by_compound: Dict[str, int]
    load_unload_sec: Dict[str, Dict[str, int]]
    load_unload_counts: str
    fixed_inside_priority_sec: Dict[str, Dict[str, int]]

    def inter_batch_gap_sec(self, compound: str) -> int:
        return int(
            self.inter_batch_gap_by_compound.get(
                compound, self.inter_batch_gap_default_sec
            )
        )

    def gap_instances(self, quantity: int) -> int:
        """How many inter-batch gaps one priority of ``quantity`` batches contains."""
        if self.load_unload_counts == "every_batch":
            return max(0, int(quantity))
        return max(0, int(quantity) - 1)

    def gap_total_sec(self, compound: str, quantity: int) -> int:
        return self.inter_batch_gap_sec(compound) * self.gap_instances(quantity)

    def load_unload_total_sec(
        self, compound: str, machine: str, quantity: int
    ) -> int:
        per_gap = self.load_unload_sec.get(compound, {}).get(machine)
        if per_gap is None:
            return 0
        return int(per_gap) * self.gap_instances(quantity)

    def fixed_inside_priority_total_sec(
        self, compound: str, machine: str, quantity: int
    ) -> int:
        if quantity <= 0:
            return 0
        return int(self.fixed_inside_priority_sec.get(compound, {}).get(machine, 0))


@dataclass(frozen=True)
class SetupRules:
    """Changeover model, symbols g_m, g_uvm, g_0vm and the cleaning rules."""

    base_sec_by_machine: Dict[str, int]
    pairwise_sec_by_machine: Dict[str, Dict[str, Dict[str, int]]]
    initial_sec_by_machine: Dict[str, int]
    first_priority_sec_by_machine: Dict[str, int]
    cleaning_batch_multiplier: int
    cleaner_compound: str
    b_cleaning_predecessor_types: Tuple[str, ...]
    c_cleaning_trigger_compounds: Tuple[str, ...]
    b_pre_clean_compounds: Tuple[str, ...]
    pre_clean_compound: str
    c_cleaning_trigger_sec: int

    def base_sec(self, machine: str) -> int:
        return int(self.base_sec_by_machine.get(str(machine), 0))

    def pairwise_sec(
        self, machine: str, previous_compound: str, next_compound: str
    ) -> Optional[int]:
        value = (
            self.pairwise_sec_by_machine.get(str(machine), {})
            .get(str(previous_compound), {})
            .get(str(next_compound))
        )
        return None if value is None else int(value)

    def initial_sec(self, machine: str) -> int:
        return int(self.initial_sec_by_machine.get(str(machine), 0))

    def first_priority_sec(self, machine: str) -> int:
        return int(self.first_priority_sec_by_machine.get(str(machine), 0))

    def cleaning_batches(self) -> int:
        return max(0, int(self.cleaning_batch_multiplier))

    def requires_pre_clean(self, machine: str, compound: str) -> bool:
        return str(machine) == "B" and str(compound) in self.b_pre_clean_compounds

    def pre_clean_sec(self, plant: Mapping[str, Any], machine: str) -> int:
        compounds = plant.get("compounds", {})
        if not isinstance(compounds, Mapping):
            return 0
        spec = compounds.get(self.pre_clean_compound)
        if not isinstance(spec, Mapping):
            return 0
        mix = spec.get("mix_sec", {})
        if not isinstance(mix, Mapping):
            return 0
        raw = mix.get(str(machine))
        if raw is None:
            return 0
        return nonnegative_seconds(
            raw, f"compounds[{self.pre_clean_compound}].mix_sec[{machine}]"
        )

    def requires_b_cleaning(
        self, machine: str, previous_type: str, next_type: str
    ) -> bool:
        """Whether the legacy B cleaning rule fires for this type transition.

        Kept for compatibility only: once the cleaner runs as a real priority the
        rule is expressed by ``cleaning_as_real_operation`` and the contamination
        state chain instead of a duration surcharge.
        """
        if str(machine) != "B":
            return False
        if "master" not in str(next_type).lower():
            return False
        previous = str(previous_type).lower()
        return "final" in previous or "rework" in previous

    def requires_c_cleaning(self, machine: str, compound: str) -> bool:
        return (
            str(machine) == "C"
            and str(compound) in self.c_cleaning_trigger_compounds
        )


@dataclass(frozen=True)
class BatchCapRules:
    """Model symbol U_cm and its per-type defaults."""

    default_max: int
    final_max: int
    line_rework_max: int
    min_default: int
    by_compound: Dict[str, int]
    by_compound_machine: Dict[str, Dict[str, int]]

    def cap(
        self,
        compound: str,
        compound_type: str,
        machine: str,
    ) -> int:
        per_machine = self.by_compound_machine.get(compound, {}).get(str(machine))
        if per_machine is not None:
            return int(per_machine)
        explicit = self.by_compound.get(compound)
        if explicit is not None:
            return int(explicit)
        if compound_type == "Final":
            return int(self.final_max)
        if compound_type == "Line Rework":
            return int(self.line_rework_max)
        return int(self.default_max)


@dataclass(frozen=True)
class EligibilityRules:
    """Model symbol e_cm, resolved from the type taxonomy plus explicit overrides."""

    types_excluded_from_a: Tuple[str, ...]
    types_included_on_b: Tuple[str, ...]
    forced_by_type: Dict[str, Tuple[str, ...]]
    forced_by_compound: Dict[str, Tuple[str, ...]]
    b_extra_masters: Tuple[str, ...]
    b_permissive_master_mode: bool
    c_normal_compounds: Tuple[str, ...]
    c_line_rework_compounds: Tuple[str, ...]
    emergency_on_c: Tuple[str, ...]
    emergency_on_b: Tuple[str, ...]
    allow_emergency_on_c: bool
    allow_emergency_on_b: bool
    overrides: Dict[str, Tuple[str, ...]]
    blocked: Tuple[str, ...]


@dataclass(frozen=True)
class PlantRules:
    processing: ProcessingRules
    setup: SetupRules
    caps: BatchCapRules
    eligibility: EligibilityRules
    line_rework_fraction: float
    special_final_compounds: Tuple[str, ...]
    special_final_separation_sec: int
    special_final_separation_ignores_machine: bool
    heavy_masters: Tuple[str, ...]
    semi_heavy_masters: Tuple[str, ...]
    heavy_master_machines: Tuple[str, ...]


def _read(
    parameter: Parameter, plant: Mapping[str, Any], scenario: Mapping[str, Any]
) -> Any:
    value, _ = resolve(parameter, plant, scenario)
    return value


_SCENARIO_RULE_KEYS = (
    "allow_emergency_binvx_on_c",
    "allow_emergency_line_rework_on_b",
    "blocked_compounds",
)

_NO_SCENARIO: Mapping[str, Any] = {}
_RULES_CACHE: Dict[Tuple[Any, ...], Tuple[Any, ...]] = {}
_RULES_CACHE_LIMIT = 64


def _hashable(value: Any) -> Any:
    """Reduce a scenario guard value to something usable as a dict key."""
    if isinstance(value, Mapping):
        return tuple(sorted((str(k), _hashable(v)) for k, v in value.items()))
    if isinstance(value, (list, tuple, set, frozenset)):
        return tuple(_hashable(item) for item in value)
    return value


def resolved_plant_rules(
    plant: Mapping[str, Any], scenario: Optional[Mapping[str, Any]] = None
) -> PlantRules:
    """Return the resolved rules, reusing a snapshot while the inputs are intact.

    The machine-sequencing loops ask for durations and setups millions of times,
    which is far too often to re-validate every parameter table. The cache is
    keyed on the identity of ``plant.rules`` plus the content of the scenario keys
    that feed it, and re-checked with plain ``dict`` equality against the snapshot
    taken at resolve time. Keying on the rules mapping rather than on the plant
    keeps a shallow plant copy on the cache path, which the local-search and
    policy-audit loops create on every candidate evaluation.
    """
    if scenario is None:
        scenario = _NO_SCENARIO
    rules = plant.get("rules")
    scenario_guard = tuple(
        (key, _hashable(scenario.get(key))) for key in _SCENARIO_RULE_KEYS
    )
    cache_key = (id(rules), scenario_guard)

    cached = _RULES_CACHE.get(cache_key)
    if cached is not None:
        plant_ref, rules_snapshot, resolved = cached
        if rules_snapshot == rules:
            return resolved

    resolved = resolve_plant_rules(plant, scenario)
    if len(_RULES_CACHE) >= _RULES_CACHE_LIMIT:
        _RULES_CACHE.clear()
    # The strong reference keeps the rules mapping alive, so a recycled id can
    # never be mistaken for a cache hit.
    _RULES_CACHE[cache_key] = (
        plant,
        dict(rules) if isinstance(rules, Mapping) else rules,
        resolved,
    )
    return resolved


def _optional_machine_seconds(
    value: Any, key: str
) -> Dict[str, int]:
    if value is None:
        return {}
    return {
        str(machine): nonnegative_seconds(seconds, f"{key}[{machine!r}]")
        for machine, seconds in machine_map(value, key).items()
    }


def _pairwise_setup(value: Any, key: str) -> Dict[str, Dict[str, Dict[str, int]]]:
    if value is None:
        return {}
    if not isinstance(value, Mapping):
        raise ValueError(f"{key} must be a mapping")
    out: Dict[str, Dict[str, Dict[str, int]]] = {}
    for machine, rows in value.items():
        if not isinstance(rows, Mapping):
            raise ValueError(f"{key}[{machine!r}] must be a mapping")
        by_previous: Dict[str, Dict[str, int]] = {}
        for previous, targets in rows.items():
            if not isinstance(targets, Mapping):
                raise ValueError(
                    f"{key}[{machine!r}][{previous!r}] must map the next compound "
                    "to seconds"
                )
            by_previous[str(previous)] = {
                str(following): nonnegative_seconds(
                    seconds,
                    f"{key}[{machine!r}][{previous!r}][{following!r}]",
                )
                for following, seconds in targets.items()
            }
        out[str(machine)] = by_previous
    return out


def _name_to_list_map(value: Any, key: str) -> Dict[str, Tuple[str, ...]]:
    if not isinstance(value, Mapping):
        raise ValueError(f"{key} must be a mapping of name to a list")
    return {
        str(name): tuple(str(item) for item in value_items)
        for name, value_items in (
            (name, compound_set(items, f"{key}[{name!r}]"))
            for name, items in value.items()
        )
    }


def _nested_cap_map(value: Any) -> Dict[str, Dict[str, int]]:
    key = MAX_BATCHES_BY_COMPOUND_MACHINE.key
    if value is None:
        return {}
    if not isinstance(value, Mapping):
        raise ValueError(f"{key} must be a mapping of compound to machine to cap")
    out: Dict[str, Dict[str, int]] = {}
    for compound, row in value.items():
        if not isinstance(row, Mapping):
            raise ValueError(
                f"{key}[{compound!r}] must be a mapping of machine to cap"
            )
        out[str(compound)] = {
            str(machine): positive_int(
                cap, f"{key}[{compound!r}][{machine!r}]"
            )
            for machine, cap in row.items()
        }
    return out


def resolve_plant_rules(
    plant: Mapping[str, Any], scenario: Optional[Mapping[str, Any]] = None
) -> PlantRules:
    """Resolve and validate every operational plant parameter in one pass."""
    scenario = scenario or {}

    if not isinstance(plant.get("rules", {}), Mapping):
        raise ValueError("plant.rules must be a mapping")
    compounds = plant.get("compounds", {})
    if not isinstance(compounds, Mapping):
        raise ValueError("plant.compounds must be a mapping")

    def value(parameter: Parameter) -> Any:
        return _read(parameter, plant, scenario)

    gap_by_compound: Dict[str, int] = {}
    for compound, spec in compounds.items():
        if isinstance(spec, Mapping) and spec.get("inter_batch_gap_sec") is not None:
            gap_by_compound[str(compound)] = nonnegative_seconds(
                spec.get("inter_batch_gap_sec"),
                f"compounds[{compound}].inter_batch_gap_sec",
            )

    processing = ProcessingRules(
        inter_batch_gap_default_sec=nonnegative_seconds(
            value(INTER_BATCH_GAP_SECONDS), INTER_BATCH_GAP_SECONDS.key
        ),
        inter_batch_gap_by_compound=gap_by_compound,
        load_unload_sec=nested_seconds_map(
            value(LOAD_UNLOAD_SECONDS), LOAD_UNLOAD_SECONDS.key
        ),
        load_unload_counts=enum_value(
            value(LOAD_UNLOAD_COUNTS),
            LOAD_UNLOAD_COUNTS.key,
            LOAD_UNLOAD_COUNTS_VALUES,
            default=LOAD_UNLOAD_COUNTS.default,
        ),
        fixed_inside_priority_sec=nested_seconds_map(
            value(FIXED_INSIDE_PRIORITY), FIXED_INSIDE_PRIORITY.key
        ),
    )

    setup = SetupRules(
        base_sec_by_machine={
            str(machine): nonnegative_seconds(
                seconds, f"{SETUP_BASE_SECONDS.key}[{machine!r}]"
            )
            for machine, seconds in machine_map(
                value(SETUP_BASE_SECONDS), SETUP_BASE_SECONDS.key
            ).items()
        },
        pairwise_sec_by_machine=_pairwise_setup(
            value(SETUP_PAIRWISE), SETUP_PAIRWISE.key
        ),
        initial_sec_by_machine=_optional_machine_seconds(
            value(SETUP_INITIAL), "rules.initial_setup_sec"
        ),
        first_priority_sec_by_machine=_optional_machine_seconds(
            value(SETUP_FIRST_PRIORITY), "rules.first_priority_setup_sec"
        ),
        cleaning_batch_multiplier=positive_int(
            value(CLEANING_MULTIPLIER), CLEANING_MULTIPLIER.key
        ),
        cleaner_compound=str(value(CLEANER_COMPOUND)),
        b_cleaning_predecessor_types=compound_set(
            value(PRE_CLEAN_COMPOUNDS_B), PRE_CLEAN_COMPOUNDS_B.key
        ),
        c_cleaning_trigger_compounds=compound_set(
            value(PRE_CLEAN_COMPOUNDS_C), PRE_CLEAN_COMPOUNDS_C.key
        ),
        b_pre_clean_compounds=compound_set(
            value(PRE_CLEAN_COMPOUNDS_B_900), PRE_CLEAN_COMPOUNDS_B_900.key
        ),
        pre_clean_compound=str(value(FCQRW_COMPOUND)),
        c_cleaning_trigger_sec=nonnegative_seconds(
            value(C_ZFLAP_CLEAN_SECONDS), C_ZFLAP_CLEAN_SECONDS.key
        ),
    )

    caps = BatchCapRules(
        default_max=positive_int(
            value(MAX_BATCHES_DEFAULT), MAX_BATCHES_DEFAULT.key
        ),
        final_max=positive_int(value(MAX_BATCHES_FINAL), MAX_BATCHES_FINAL.key),
        line_rework_max=positive_int(
            value(MAX_BATCHES_LINE_REWORK), MAX_BATCHES_LINE_REWORK.key
        ),
        min_default=positive_int(value(MIN_BATCHES_DEFAULT), MIN_BATCHES_DEFAULT.key),
        by_compound={
            compound: positive_int(
                raw, f"{MAX_BATCHES_BY_COMPOUND.key}[{compound!r}]"
            )
            for compound, raw in compound_map(
                value(MAX_BATCHES_BY_COMPOUND), MAX_BATCHES_BY_COMPOUND.key
            ).items()
        },
        by_compound_machine=_nested_cap_map(value(MAX_BATCHES_BY_COMPOUND_MACHINE)),
    )

    eligibility = EligibilityRules(
        types_excluded_from_a=compound_set(
            value(TYPES_EXCLUDED_FROM_A), TYPES_EXCLUDED_FROM_A.key
        ),
        types_included_on_b=compound_set(
            value(TYPES_INCLUDED_ON_B), TYPES_INCLUDED_ON_B.key
        ),
        forced_by_type=_name_to_list_map(
            value(FORCED_MACHINES_BY_TYPE), FORCED_MACHINES_BY_TYPE.key
        ),
        forced_by_compound=_name_to_list_map(
            value(FORCED_MACHINES_BY_COMPOUND), FORCED_MACHINES_BY_COMPOUND.key
        ),
        b_extra_masters=compound_set(value(B_EXTRA_MASTERS), B_EXTRA_MASTERS.key),
        b_permissive_master_mode=strict_bool(
            value(B_PERMISSIVE_MASTER_MODE), B_PERMISSIVE_MASTER_MODE.key
        ),
        c_normal_compounds=compound_set(
            value(C_NORMAL_COMPOUNDS), C_NORMAL_COMPOUNDS.key
        ),
        c_line_rework_compounds=compound_set(
            value(C_LINE_REWORK_COMPOUNDS), C_LINE_REWORK_COMPOUNDS.key
        ),
        emergency_on_c=compound_set(
            value(EMERGENCY_ON_C_COMPOUNDS), EMERGENCY_ON_C_COMPOUNDS.key
        ),
        emergency_on_b=compound_set(
            value(EMERGENCY_ON_B_COMPOUNDS), EMERGENCY_ON_B_COMPOUNDS.key
        ),
        allow_emergency_on_c=strict_bool(
            value(EMERGENCY_BINVX_ON_C), EMERGENCY_BINVX_ON_C.key
        ),
        allow_emergency_on_b=strict_bool(
            value(EMERGENCY_LINE_REWORK_ON_B), EMERGENCY_LINE_REWORK_ON_B.key
        ),
        overrides={
            compound: tuple(str(machine) for machine in machines)
            for compound, machines in compound_map(
                value(ELIGIBILITY_OVERRIDES), ELIGIBILITY_OVERRIDES.key
            ).items()
        },
        blocked=compound_set(value(BLOCKED_COMPOUNDS), BLOCKED_COMPOUNDS.key),
    )

    return PlantRules(
        processing=processing,
        setup=setup,
        caps=caps,
        eligibility=eligibility,
        line_rework_fraction=unit_fraction(
            value(LINE_REWORK_FRACTION), LINE_REWORK_FRACTION.key
        ),
        special_final_compounds=compound_set(
            value(SPECIAL_FINAL_COMPOUNDS), SPECIAL_FINAL_COMPOUNDS.key
        ),
        special_final_separation_sec=nonnegative_seconds(
            value(SPECIAL_FINAL_SEPARATION), SPECIAL_FINAL_SEPARATION.key
        ),
        special_final_separation_ignores_machine=strict_bool(
            value(SPECIAL_FINAL_APPLIES_ACROSS_MACHINES),
            SPECIAL_FINAL_APPLIES_ACROSS_MACHINES.key,
        ),
        heavy_masters=compound_set(value(HEAVY_MASTERS), HEAVY_MASTERS.key),
        semi_heavy_masters=compound_set(
            value(SEMI_HEAVY_MASTERS), SEMI_HEAVY_MASTERS.key
        ),
        heavy_master_machines=compound_set(
            value(HEAVY_MASTER_MACHINES), HEAVY_MASTER_MACHINES.key
        ),
    )

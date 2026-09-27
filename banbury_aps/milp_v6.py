from __future__ import annotations

import math
import time
from typing import Any, Dict, Mapping, Tuple

import numpy as np
from scipy.optimize import milp

from .core import SolveResult, eligible_machines
from .final_inventory_milp import add_final_inventory_allocation_model
from .final_service_split_milp import (
    add_final_service_split_model,
    bind_final_service_to_material_outflow,
)
from .joint_checkpoint_milp import add_joint_checkpoint_service_model
from .joint_fixed_milp import add_joint_fixed_slot_model
from .joint_policy_milp import add_joint_policy_objective_model
from .joint_quantity_milp import add_joint_quantity_model
from .joint_stability_milp import add_joint_baseline_stability_model
from .joint_surplus_milp import add_joint_surplus_utility_model
from .lot_sizing import lot_size_bounds
from .machine_sequence_milp import add_machine_sequence_model
from .material_flow_milp import add_material_flow_model
from .material_provenance_milp import (
    DownstreamMaterialLot,
    InventoryMaterialLot,
    MaterialRequirement,
    ProducedMaterialLot,
    add_material_provenance_model,
)
from .milp_v4 import Builder
from .model_vnext import build_route_graph, resolve_horizon_policy
from .shift_extension_milp import add_shift_extension_model
from .v6_contract_policy import resolve_v6_contract_policy
from .v6_slot_requirements import minimum_v6_slots_by_operation
from .v6_stage_policy import exact_v6_stages


_SUPPORTED_MODES = {"hierarchical_v4", "lexicographic_v4"}
_SUPPORTED_ENGINES = {"exact_v6", "milp_v6", "checkpoint_milp_v6"}
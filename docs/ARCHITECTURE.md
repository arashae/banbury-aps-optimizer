# Architecture

## Code layout

- `banbury_aps/core.py` — domain objects, route expansion, inventory netting, lot sizing, eligibility, processing/setup policy.
- `banbury_aps/milp.py` — sparse exact MILP formulation and SciPy/HiGHS solve path.
- `banbury_aps/heuristic.py` — precedence-aware multi-start scheduler for larger instances.
- `banbury_aps/validation.py` — independent post-solve constraint audit.
- `optimizer.py` — stable public facade, engine selection, exports, and CLI.

The implementation is intentionally compact so the mathematical logic remains auditable.

## Components

### 1. Configuration layer
`plant.yaml` contains slow-changing plant/process rules. Scenario YAML contains day-specific state and solver parameters.

### 2. Job generation
`generate_jobs(...)` converts product-level demand into priorities by following routes, applying stage coefficients, netting usable inventory, splitting large requirements, assigning release/due information, and generating inter-stage precedence links.

### 3. Eligibility and processing policy
`eligible_machines(...)` centralizes machine policy. Explicit overrides take precedence over defaults. This matters because some timing-table combinations conflict with narrative operating restrictions.

### 4. Exact solver
The exact path builds a sparse mixed-integer linear program and calls `scipy.optimize.milp`/HiGHS. It is intended for smaller instances and formulation benchmarking.

### 5. Hybrid scheduler
The large-instance path uses a multi-start feasible scheduler. It scores ready jobs and machine placements, honors release/precedence/aging/calendar constraints, fills avoidable idle windows, and keeps the best candidate across restarts.

### 6. Independent validator
Every output is re-checked after solving/construction so feasibility is not trusted merely because a solver path returned a schedule.

### 7. Export layer
The CLI exports schedule, unmet work, summary KPIs, and validation diagnostics in CSV/JSON.

## Design principles

- **Policy outside code:** uncertain plant rules live in YAML whenever possible.
- **No hidden assumptions:** fallbacks are named and documented.
- **Feasibility before optimality:** large operational cases should return a validated schedule quickly.
- **Exact mode remains available:** small/medium cases can be solved by MILP for benchmarking.
- **Replanning-friendly:** fixed jobs and calendars represent committed work and unavailable capacity.

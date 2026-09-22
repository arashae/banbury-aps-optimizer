# Service-accounting API contract

Operational service accounting is canonical only when the generated job universe and plant route data are available.

## Schedule-aware calls

Any `service_shortage(...)` call that supplies `schedule` must also supply both:

- `jobs_by_id` — the canonical generated jobs;
- `plant` — routes and route-stage coefficients.

This is required because output rows alone cannot safely reconstruct:

- which rows are route-Final work;
- how shared usable Final inventory was allocated during generation;
- non-unit Final-stage coefficients;
- canonical quantities if an output payload is malformed or incomplete.

A schedule-aware call without canonical context now fails fast instead of returning a plausible but potentially wrong shortage number.

Supplying only one of `jobs_by_id` or `plant` is also rejected as incomplete canonical context.

## Legacy unscheduled-only mode

For backward-compatible standalone diagnostics, callers may omit `schedule`, `jobs_by_id`, and `plant`. In that mode the helper only infers routed shortage from rows explicitly marked `is_service_job` and keeps the old direct/rework row conventions.

That compatibility mode is not a substitute for operational final-equivalent accounting and does not claim to reconstruct shared inventory or scheduled Final output.

## Operational path

`hierarchical_objective(...)`, exact/hybrid policy evaluation, and normal solver auditing supply canonical jobs and plant data and therefore continue to use the full final-equivalent accounting path.
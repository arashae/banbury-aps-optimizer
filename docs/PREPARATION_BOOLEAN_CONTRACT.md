# Preparation-sensitive boolean and structure contract

Several scenario transformations happen before the ordinary public preflight. Therefore any boolean flag that changes those transformations must be a real YAML/Python boolean before it is interpreted.

The preparation boundary rejects non-boolean values for:

- `allow_unmet`;
- `continuous_capacity_windows`;
- `production_utility_policy.enabled`;
- `shift_extension_policy.enabled`.

For example, this is invalid:

```yaml
production_utility_policy:
  enabled: "false"
```

The string `"false"` is truthy in Python. Accepting it could expand the production target before later validation, even though the user intended the policy to be disabled. The same issue applies to continuous-window merging and extension preparation.

Use actual YAML booleans:

```yaml
production_utility_policy:
  enabled: false
continuous_capacity_windows: true
shift_extension_policy:
  enabled: false
allow_unmet: true
```

## Direct preprocessing API

`effective_shifts(...)` and `normalized_scenario(...)` are exported helpers and can be called without first going through `prepare_operational_scenario(...)`. They therefore enforce the same relevant contract themselves.

Direct preprocessing rejects:

- non-boolean `continuous_capacity_windows`;
- non-boolean `shift_extension_policy.enabled`;
- non-mapping `shifts`, `machine_downtime`, or extension policy;
- non-list per-machine shift/downtime collections;
- non-mapping `fixed_jobs`;
- malformed priority/due maps used by deterministic shared-inventory ordering.

This is defensive parity between public entry points. It does not change behavior for valid scenarios.
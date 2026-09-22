# Preparation-sensitive boolean contract

Several scenario transformations happen before the ordinary public preflight. Therefore any boolean flag that changes those transformations must be a real YAML/Python boolean before it is interpreted.

The preparation boundary now rejects non-boolean values for:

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

This is an input-contract hardening change only. It does not alter behavior for valid boolean scenarios.
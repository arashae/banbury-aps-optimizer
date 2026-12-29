# Shift-extension nominal-calendar input contract

This document records the calendar contract enforced before 420/440/460/480-style shift-extension expansion.

## Why validation must happen before ordinary preflight

Operational scenario preparation expands priced shift capacity before the general solver preflight runs. Extension logic needs the start of the *next nominal shift* in order to cap the current shift's extended endpoint. Therefore the raw regular calendar cannot be silently reordered or repaired after expansion.

If the input nominal shifts are unsorted, overlapping, malformed, or extend beyond the planning horizon, deriving `next_start` from the raw list can create the wrong capacity endpoint. In the worst case a bad calendar could be transformed into an apparently valid expanded calendar before later validation sees it.

The same early-preparation rule applies to the enable flag and horizon: a truthy string such as `"false"` must not temporarily enable expansion, and a missing/non-positive horizon must not be used to derive zero/negative capacity before later preflight.

## Contract when `shift_extension_policy` is present

`shift_extension_policy.enabled` must be a real boolean. Strings/numbers are rejected rather than interpreted through Python truthiness.

When `enabled: true`:

- `horizon_sec` must be a positive integer number of seconds;
- for every machine, the underlying regular shift list must satisfy all of the following before expansion:
  1. `shifts` / `_regular_shifts` is a mapping by machine;
  2. each machine value is a list of interval mappings;
  3. `start_sec` and `end_sec` are finite integer seconds;
  4. `0 <= start_sec < end_sec`;
  5. each interval ends inside `horizon_sec`;
  6. intervals are listed in nondecreasing chronological `start_sec` order;
  7. nominal intervals do not overlap.

Invalid input raises `ValueError` before extension capacity is materialized.

Already-prepared scenarios carrying `_regular_shifts` are revalidated on subsequent preparation/accounting calls. This prevents mutation of internal prepared state from bypassing the nominal-calendar contract.

## Expansion rule

For nominal shift `s`:

```text
capacity_end_s = min(
    regular_end_s + max_configured_extension,
    next_nominal_shift_start,
    horizon
)
```

Example with a 3600-second maximum extension:

```text
regular shift 1 = [0, 25200]
regular shift 2 = [28800, 54000]

expanded shift 1 = [0, 28800]
expanded shift 2 = [28800, 57600]
```

The first shift cannot extend past `28800`; more generally, extension is always capped at the next nominal start so two nominal shifts never receive overlapping capacity from extension.

## Relationship to continuous capacity

This validation does not change the existing v2.5 design choice:

- with priced extension **disabled**, touching/overlapping available intervals may be merged after downtime subtraction into maximal continuous capacity blocks;
- with priced extension **enabled**, nominal ownership boundaries are preserved for tier accounting.

A future fully continuous, usage-based overtime formulation remains a separate model redesign item. This input-contract fix only prevents incorrect capacity derivation from malformed nominal calendars.
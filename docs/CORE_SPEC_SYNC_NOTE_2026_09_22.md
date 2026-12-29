# Core spec synchronization — 2026-09-22

This note records the documentation-only synchronization performed on the current `v2.5.0-dev` line.

Authoritative runtime documents updated together:

- `MODEL.md`
- `MODEL_FA.md`
- `CONFIGURATION.md`

The synchronized scope includes:

- continuous availability block semantics;
- bounded adaptive min/max lot sizing before scheduling;
- explicit architectural boundary between current fixed generated quantities and the proposed future joint `Q[r,k,m]` formulation;
- surplus + shared-intermediate safety guard;
- policy-native explicit hierarchical heuristic restart selection;
- strict public lot-policy preflight and output bound validation;
- current daily/end-of-day demand boundary;
- current running-WIP and overtime-accounting limitations;
- current CI evidence rule.

This synchronization does not change runtime model behavior and does not freeze the proposed future Sets / Indices / Parameters / Decision Variables. Those decisions remain tracked in issue #13 and the meeting pack.
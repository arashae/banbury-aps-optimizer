# Contributing

This is currently an owner-controlled industrial/research repository.

For any model change:

1. Document the plant rule or source that motivates the change.
2. Prefer a configuration parameter over a hidden constant.
3. Add or update a regression test.
4. Run `pytest`.
5. Run at least one CLI smoke test.
6. Update `docs/DATA_ISSUES.md` if the change resolves or introduces an ambiguity.
7. Do not claim optimality for heuristic schedules.

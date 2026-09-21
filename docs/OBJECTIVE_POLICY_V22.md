# Objective Policy v3 — Service, Balanced Shortage and Useful Capacity

## Operational policy

The operational solver ranks valid schedules lexicographically:

1. total customer-facing Final shortage;
2. maximum normalized shortage across products;
3. negative production utility (so more useful output is better);
4. tardiness;
5. 420/440/460/480-minute shift-extension cost;
6. emergency routing;
7. C-contamination use;
8. weighing-relief violations;
9. direct heavy-to-heavy adjacency;
10. replanning changes, setup/cleaning, then makespan.

A lower component never compensates a worse earlier component.

## Piecewise-linear production utility

For product p, let q_p be scheduled Final output, d_p promised demand, and
s_p=max(0,q_p-d_p) surplus. Let k_p be the approved surplus target.

U_p(q_p) = q_p for q_p <= d_p; otherwise
d_p + alpha * min(s_p,k_p) + beta * max(0,s_p-k_p),

where 0 < beta < alpha < 1. The template uses alpha=0.25 and beta=0.05,
pending plant calibration.

Service and shortage fairness are kept ahead of surplus utility. Thus the
linear economic preference for output never causes the solver to choose
surplus instead of serving a missing compound.

## Route-safe surplus

When production_utility_policy.enabled is true, the scenario retains original
customer demand in _service_demand_by_product and expands only the production
target to a finite cap. Standard route generation then creates every required
upstream Master, aging and precedence relation. It therefore avoids the
physically invalid shortcut of adding Final-only surplus lots.

max_production_multiplier or max_production_by_product supplies that finite cap.
target_surplus_by_product defines k_p.

## Shortage balance

r_p = max(0,d_p-q_p) / max(1,d_p).

After minimizing total shortage, the model minimizes max_p r_p. This prevents
one compound from absorbing a disproportionate fraction of shortage.

## Soft operational rules

- Heavy Masters: BHRUX, BHRVX, CHSUX, DIQUX, DIOVX, CJKUX, CIOVX.
- Semi-heavy Masters: BHTUX, CIKUX, BINVX, BIRUX, CIQUX.
- A second heavy Master without an intervening Master 2 produces a
  weighing_relief_violation; immediate heavy-to-heavy is also reported.
- C normally produces DHSUW, CHSUX, DJKUW, CJKUX. Emergency BINVX-on-C is
  feasible only when explicitly enabled and adds emergency and contamination
  metrics, so A/B remains preferred.

## Replanning

Replanning is not another model. The caller sends the normal solver an updated
scenario containing remaining demand, live availability/downtime/material state,
the previous baseline_schedule, and freeze_until_sec (or fixed rows). The same
generator, objective, solver and independent validator are used for the first
plan and every replan.

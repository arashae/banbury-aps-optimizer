# Literature Basis and Relevance to the Banbury APS Model

This document summarizes the research papers reviewed during model development and explains what each contributes to the project. It is not a claim that the current repository reproduces every method in these papers.

The literature is used for **algorithm/modeling context**. Plant-specific rules, timings and routes come from the supplied factory/project material.

---

## 1. Kuo, Yanney & Tsai (1985) — multistage/multiprocessor rubber flow-shop scheduling

### Problem relevance

Early work on rubber-compound production scheduling in a multistage, multiprocessor environment. The study models practical production features rather than a simple textbook flow shop.

### Main ideas observed

- multiple processing stages/machines;
- sequencing heuristics;
- simulation/GPSS-style evaluation;
- operational constraints such as WIP/storage/machine preferences;
- quality-related restrictions;
- comparison of dispatch/sequencing strategies.

The reported study found a Shortest-Processing-Time/interlacing-type strategy improved mean flow time relative to the compared practice in that environment.

### Relevance here

Supports the view that Banbury planning is a **constraint-rich scheduling problem** in which dispatch rules and simulation can be useful, not only a static assignment MILP.

It also motivates the future event-driven simulator/agent direction documented in `SIMULATOR_AGENT_ROADMAP_FA.md`.

---

## 2. Yanney & Kuo (1989) — pragmatic scheduling heuristic for Banbury production

### Main ideas observed

The work extends practical heuristic scheduling to include real production considerations such as:

- current WIP;
- bin/container state;
- machine breakdowns;
- machine preferences;
- cleaning/recipe-chain behavior;
- compound characteristics.

### Relevance here

Strongly aligns with the repository philosophy:

- represent real plant state explicitly;
- use fast operational heuristics when a perfect global proof is not practical;
- keep breakdown/replanning and machine preferences visible.

---

## 3. Rajamani & Adil (1998) — assignment plus simulated annealing sequencing

### Main ideas observed

The study separates the scheduling problem into:

1. assignment/allocation across non-identical mixers;
2. sequencing with sequence-dependent cleaning/speed cost;
3. metaheuristic improvement using simulated annealing.

The paper reports a cost improvement over the company schedule in its test case.

### Relevance here

This decomposition is conceptually close to the current repository's separation of:

- machine eligibility/assignment;
- sequence-dependent setup;
- exact/heuristic search;
- post-optimization neighborhoods.

It is also evidence that sequence-dependent costs can materially affect rubber-mixing schedules and should not be ignored.

---

## 4. Amonkar & Kittur (2019) — DMAIC/time-study improvement

### Focus

Process/time-study and DMAIC-style operational improvement rather than a complete scheduling algorithm.

### Relevance here

Useful mainly for process-improvement context and for emphasizing that scheduling parameters should be calibrated from observed operations. It is not a direct algorithmic baseline for this repository.

---

## 5. Chaihanit et al. (2022) — worker-skill scheduling around Banbury operations

### Focus

Worker-skill/manpower scheduling associated with Banbury production.

### Relevance here

Shows that labor/skill can be a real capacity dimension. The current repository does **not** yet model operator skills as a hard resource because authoritative staffing data were not supplied.

This remains a future extension point in `DATA_REQUIREMENTS_FA.md`/`MODEL.md`.

---

## 6. Butrat & Supsomboon (2023) — modified RCPS with aging/pallet constraints

### Main ideas observed

The study treats Banbury production as a resource-constrained scheduling problem with features including:

- aging/waiting requirements;
- pallet constraints;
- sequencing/resource interactions;
- reduction of idle time through scheduling decisions.

### Relevance here

Highly relevant to two future extensions:

- explicit aging-floor/pallet capacity;
- resource-constrained modeling beyond mixer capacity.

The current repository enforces aging time but does not yet constrain pallet/aging-floor inventory because reliable capacity/state data were not supplied.

---

## 7. Nueasri et al. (2025) — predictive maintenance for Banbury machinery

### Focus

Machine-condition/predictive-maintenance modeling using machine-learning methods such as SVM, random forest and neural networks.

### Relevance here

Not a scheduling baseline, but relevant to future stochastic/dynamic replanning:

- predicted breakdown probability could become a state/risk input;
- expected downtime could influence simulator/agent decisions;
- maintenance windows could be injected into the effective calendar.

The current model treats downtime as known scenario input rather than predicted uncertainty.

---

## 8. Yıldırım & Denizhan (2025) — unrelated parallel mixers and metaheuristics

### Main ideas observed

A recent study considers a much larger rubber-mixing assignment/sequencing setting with multiple non-identical mixers and many compounds/production units. It compares company practice with metaheuristic methods such as ADAM/GWO/GA in the reported case.

The paper reports notable makespan/production-time improvement in its experimental setting.

### Relevance here

Useful as a modern large-instance benchmark perspective:

- unrelated/heterogeneous mixers matter;
- assignment + sequencing at industrial scale is combinatorial;
- metaheuristics can be operationally competitive when exact proof is expensive.

However, reported improvements in another plant/data/model should **not** be transferred as expected savings for this project. Differences in constraints, data quality, objective and baseline practice matter.

---

# 9. What the literature collectively suggests

Across the reviewed work, recurring themes are:

- Banbury/rubber mixing is not adequately represented as a simple identical-parallel-machine problem;
- machine eligibility and heterogeneous processing times matter;
- sequence/cleaning effects matter;
- WIP/inventory/aging/storage resources matter;
- breakdowns and operational disruptions matter;
- practical heuristics/metaheuristics/simulation are common and useful;
- exact optimization is valuable for smaller/decomposed cases and benchmarking;
- realistic state modeling is as important as solver sophistication.

These themes support the repository's hybrid architecture:

- exact MILP for smaller/reference cases;
- fast operational construction + local search for larger cases;
- independent validation;
- future event-driven simulation/agent layer.

---

# 10. Research gaps relevant to this project

The project can add value by combining, in one auditable framework:

- detailed plant-specific eligibility;
- multistage aging routes;
- shared intermediate inventory;
- rolling-horizon freeze/replanning;
- explicit service/fairness objective hierarchy;
- shift-capacity tiers;
- exact benchmark + fast operational search;
- independent validator;
- future event-driven policy/agent benchmarking.

A strong project contribution would not be merely "we used another heuristic". It would be a carefully validated **decision framework** that preserves real plant semantics across exact optimization, fast replanning and simulation/learning policies.

---

# 11. How literature should be used in future work

For each future algorithm (MILP v5, CP-SAT, MCTS, RL, etc.):

1. compare on the same frozen scenarios;
2. keep plant constraints identical;
3. report service/fairness and feasibility before runtime/objective headlines;
4. separate synthetic/historical/factory evidence;
5. avoid claiming literature-reported savings transfer to this plant;
6. document parameter tuning and compute budget.

The benchmark methodology should remain more important than the name of the algorithm.
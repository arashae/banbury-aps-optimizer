# Banbury APS Optimizer

A parameter-driven Advanced Planning & Scheduling (APS) engine for Banbury compound mixing on three mixers (A/B/C), built from the supplied plant constraints, process routes, timing tables, and Banbury scheduling literature.

> **Status:** v1.0 research/industrial prototype. Small instances can be solved to MILP optimality with HiGHS; large instances use a fast multi-start hybrid scheduler and are independently validated. The large-instance mode does **not** claim global optimality.

Repository initialization commit. Full source, model documentation, plant-data requirements, tests, examples and CI are added in the following commit.

# نقشه توسعه Simulator / Agent / RL برای Banbury APS — current v2.5 context

این سند future roadmap است. Simulator/RL نباید قبل از تثبیت مدل پایه، state contract و objective semantics جایگزین APS فعلی شود.

## 1. نقش معماری فعلی

هسته فعلی سه نقش مهم برای simulator آینده دارد:

- plant/domain rules؛
- exact/hybrid baselines و oracleهای کوچک؛
- independent validator.

Objective مرجع فعلی `hierarchical_v3` است، نه `hierarchical_v2` تاریخی.

پیشنهاد redesign متغیرها و priority-slotها در:

`docs/MODEL_FOUNDATION_DRAFT_FA.md`

ثبت شده است. Simulator باید بعداً همان قرارداد operation/lot/state را reuse کند و implementation موازی و ناسازگار نسازد.

## 2. State پیشنهادی

### Mixer state

برای هر mixer:

- free / busy / down؛
- current operation/priority؛
- quantity remaining؛
- remaining processing time؛
- previous compound؛
- current availability block؛
- extension usage؛
- future downtime؛
- committed/frozen state.

### Inventory/WIP state

برای هر physical/logical lot:

- compound؛
- quantity؛
- product/stage provenance؛
- age remaining / usable-after time؛
- QC/hold/rejected state؛
- reserved/free quantity؛
- expiry/max-wait if applicable.

### Demand state

برای هر product/order/checkpoint:

- remaining quantity؛
- due/checkpoint time؛
- service class/business priority؛
- current shortage؛
- target coverage if approved.

### Resource state

وقتی داده وجود داشته باشد:

- weighing capacity/readiness؛
- pallet/bin/storage؛
- operator/skill؛
- raw material/BOM؛
- QC resource.

## 3. Decision events

Event-driven، نه second-by-second:

- mixer becomes free؛
- priority/batch block completes؛
- aging completes؛
- material/QC releases؛
- downtime begins/ends؛
- demand checkpoint arrives؛
- resource becomes available؛
- freeze/commitment boundary changes.

## 4. Action space

بعد از joint lot-sizing redesign، action طبیعی:

```text
(mixer m, operation r, quantity q)
```

با operation مثل `(product,stage)`، نه فقط compound؛ چون shared compound ممکن است provenance متفاوت داشته باشد.

Candidate quantityها می‌توانند از این مجموعه ساخته شوند:

- minimum lot؛
- remaining service quantity؛
- remaining checkpoint need؛
- max feasible lot؛
- quantity تا پرکردن availability block؛
- quantity تا coverage target در صورت فعال بودن.

## 5. Action masking

Hard rules باید قبل از policy فیلتر شوند:

- eligibility؛
- min/max lot؛
- material flow/availability؛
- WIP provenance؛
- aging؛
- downtime/calendar؛
- fixed/running work؛
- hard due در صورت فعال بودن؛
- resource capacity؛
- emergency enable/limits.

Agent نباید مجبور شود violation hard constraint را با trial-and-error یاد بگیرد.

## 6. Objective / reward

Reward weighted-sum ساده نباید جای contract عملیاتی را بگیرد.

Current software policy `hierarchical_v3` است، ولی ترتیب نهایی stageها هنوز نیاز به planner sign-off دارد. بنابراین RL فقط بعد از objective freeze شروع شود.

گزینه‌های آینده:

1. constrained/lexicographic policy optimization؛
2. terminal ranking با full policy key؛
3. multi-objective search با feasibility-first acceptance.

## 7. چرا Simulator برای replanning مهم است

مشکلاتی که APS فعلی هنوز aggregate می‌کند — running WIP، partial quantity، dynamic downtime، QC/aging event — در simulator می‌توانند state صریح باشند.

اما simulator **جای خالی مدل درست را پر نمی‌کند**. اگر material flow یا policy ambiguity غلط باشد، RL فقط همان خطا را سریع‌تر optimize می‌کند.

## 8. Development order

### Gate 0 — model contract

قبل از simulator:

- Sets/Indices/Parameters/Variables freeze؛
- joint lot/material semantics تصمیم‌گیری شود؛
- WIP identity contract مشخص شود؛
- objective hierarchy plant-approved شود.

### Phase 1 — deterministic event simulator

بدون RL؛ فقط state transition قابل تست.

### Phase 2 — explainable greedy baseline

score/action rule قابل audit.

### Phase 3 — beam/look-ahead

short rollout روی simulator.

### Phase 4 — MCTS / deeper rollout

اگر branching manageable باشد.

### Phase 5 — RL

فقط بعد از deterministic parity و throughput benchmark.

## 9. Mandatory parity tests

Simulator باید با APS core در tiny scenarios parity داشته باشد:

- processing duration؛
- eligibility؛
- setup؛
- min/max lot؛
- route/material conservation؛
- aging؛
- calendar/downtime؛
- fixed/running semantics؛
- inventory conservation؛
- service accounting؛
- end-state validator.

## 10. Benchmark suite

هر policy روی یک frozen suite:

1. tiny exact instances؛
2. current small/stress fixtures؛
3. synthetic disruptions؛
4. real historical days؛
5. replan incidents with WIP.

KPIs:

- service shortage by checkpoint؛
- fairness؛
- tardiness؛
- overtime؛
- emergency/contamination؛
- setup؛
- makespan؛
- schedule stability؛
- runtime؛
- invalid-action leakage؛
- validator errors.

## 11. RL start condition

RL شروع نشود تا:

- state contract frozen؛
- action contract frozen؛
- deterministic transition tests executed؛
- objective contract frozen؛
- greedy baseline موجود؛
- tiny cases با exact model مقایسه شده؛
- environment throughput benchmark شده؛
- real/synthetic scenario split برای train/validation/test مشخص شده.

## 12. Current recommended path

```text
v2.5 audit
-> freeze model foundation
-> joint variable lot/material model
-> explicit WIP/resource state
-> objective freeze
-> deterministic simulator
-> greedy
-> beam/MCTS
-> RL
```

نه:

```text
RL first -> بعد تلاش برای تشخیص اینکه environment/objective غلط بوده یا نه
```

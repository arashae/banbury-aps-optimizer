# نقشه توسعه Simulator / Agent / RL برای مسئله بنبوری

این سند مسیر توسعه پیشنهادی برای تبدیل APS فعلی به یک Decision Engine رویدادمحور را ثبت می‌کند. هدف این نیست که MILP/Hybrid حذف شوند؛ آن‌ها به Benchmark/Oracle و Validator برای محیط جدید تبدیل می‌شوند.

---

## 1. ایده اصلی

به‌جای اینکه فقط یک برنامه کامل از ابتدا تا انتهای افق تولید کنیم، سیستم یک State جاری از کارخانه نگه می‌دارد و در هر Decision Event مجموعه عملیات مجاز را می‌سازد.

سپس یک Policy/Agent انتخاب می‌کند:

`کدام عملیات + روی کدام Mixer + با چند Batch`

بعد Simulator تا Event بعدی جلو می‌رود و State جدید ساخته می‌شود.

```text
State(t)
   |
   v
Feasible Action Generator
   |
   v
Policy / Agent
   |
   v
Apply Action + Simulate
   |
   v
Next Decision Event -> State(t+1)
```

---

## 2. چرا این معماری برای Replanning مناسب است

خرابی، تأخیر مواد، Aging، پایان Priority یا تغییر Shift همگی فقط Event هستند.

مثلاً اگر B برای دو ساعت خراب شود:

`B unavailable until t + 2h`

State تغییر می‌کند و در Decision Event بعدی Actionهای غیرمجاز دیگر تولید نمی‌شوند.

بنابراین Replanning از نظر معماری همان Planning از یک State جدید است، نه یک الگوریتم جدا.

---

## 3. State پیشنهادی

### Mixer State

برای A/B/C:

- free/busy/down؛
- current compound/job؛
- remaining processing time؛
- previous compound؛
- remaining shift capacity؛
- current extension tier؛
- known future downtime؛
- frozen/committed work.

### Inventory State

برای هر Compound/Lot:

- quantity؛
- usable quantity؛
- age remaining؛
- QC/hold status؛
- expiry؛
- stage/product provenance؛
- reserved quantity.

### Demand State

برای هر Product:

- remaining demand؛
- due time؛
- business priority؛
- current shortage ratio؛
- current/target coverage.

### Material State

- raw material readiness؛
- weighing readiness؛
- release times؛
- blocked material/compound؛
- pallet/storage availability when data exists.

### Schedule State

- completed work؛
- in-progress work؛
- frozen future commitments؛
- flexible future commitments؛
- baseline schedule for stability metrics.

---

## 4. Decision Events

Simulator باید Event-driven باشد؛ نه اینکه ثانیه‌به‌ثانیه جلو برود.

نمونه Eventها:

- Mixer آزاد شد؛
- Job تمام شد؛
- Aging یک Lot کامل شد؛
- Material آماده شد؛
- Downtime شروع/تمام شد؛
- Shift/Tier capacity تغییر کرد؛
- Frozen commitment به نقطه اجرا رسید؛
- Demand checkpoint رسید؛
- pallet/storage resource آزاد شد.

این رویکرد State Transition را کوچک‌تر و سرعت Simulation/Training را بیشتر می‌کند.

---

## 5. Action Space

Action پایه:

`a_t = (mixer, compound_or_job, quantity)`

نمونه:

- CJKUX روی C با 30 batch؛
- BHLVX روی A با 11 batch؛
- GIKUW روی B با 8 batch؛
- Wait until next event؛
- Extend shift to next tier (در صورت اجازه).

### Action Masking

Agent نباید مجبور شود Hard Constraint را یاد بگیرد.

Action Generator فقط Actionهای feasible را ارائه می‌کند.

یعنی موارد زیر قبل از Agent فیلتر می‌شوند:

- machine ineligible؛
- material unavailable؛
- batch limit violation؛
- fixed/frozen conflict؛
- insufficient capacity/window؛
- precedence/aging impossible؛
- disabled emergency routing.

این موضوع برای RL بسیار مهم است.

---

## 6. مقدار Batch به‌عنوان Decision

برای هر `(mixer, compound/job)`، Action Generator باید حداکثر quantity feasible را محاسبه کند.

به‌جای Action Space بسیار بزرگ می‌توان quantity را discretize کرد:

- min lot؛
- 25% max؛
- 50% max؛
- 75% max؛
- max feasible؛

یا Candidate quantityهای معنادار مثل:

- remaining demand؛
- lot cap؛
- quantity لازم تا Coverage target؛
- quantity لازم تا پرکردن Shift.

این انتخاب باید با Benchmark بررسی شود.

---

## 7. Reward / Objective

Reward نباید یک weighted sum ساده باشد که Shortage را با KPIهای پایین‌تر قابل جبران کند.

Policy باید semantics فعلی `hierarchical_v2` را حفظ کند.

پیشنهاد برای RL:

### روش A — Reward shaping با Priority بسیار شدید

ممکن است حساس و سخت‌کالیبره شود.

### روش B — Constrained / lexicographic RL

ترجیح داده می‌شود اگر ابزار/پیاده‌سازی اجازه دهد.

### روش C — Terminal ranking

Episodeها با همان lexicographic policy key فعلی رتبه‌بندی شوند و Agent از ranking/advantage مناسب یاد بگیرد.

در هر صورت Demand Shortage و Fairness باید قبل از Coverage/Setup/Makespan باشند.

---

## 8. Coverage در Simulator

Simulator بهترین محل برای اضافه‌کردن Coverage است، چون State inventory و route flow را صریح نگه می‌دارد.

Coverage reward باید فقط پس از کنترل Demand shortage فعال شود.

پیشنهاد:

- تا Demand: Utility زیاد؛
- Demand تا Target Coverage: Utility مثبت ولی کوچک؛
- بالاتر از Target: صفر یا penalty.

ولی تولید surplus باید تمام upstream route و material/aging/storage را رعایت کند.

---

## 9. Policyهای توسعه به‌ترتیب

### Phase 1 — Deterministic Greedy

یک score قابل توضیح برای Actionها:

- shortage urgency؛
- due slack؛
- downstream starvation؛
- setup؛
- aging effect؛
- emergency use؛
- overtime؛
- fairness.

### Phase 2 — Look-ahead / Beam Search

چند Action اول را explore می‌کنیم و rollout کوتاه انجام می‌دهیم.

### Phase 3 — MCTS / Rollout Search

مناسب برای State/Action event-driven؛ به‌خصوص اگر Branching manageable باشد.

### Phase 4 — RL

پس از تثبیت Environment و Reward/Objective.

### Phase 5 — Hybrid RL + Search

Agent candidate می‌دهد و Search/Validator اصلاح/بررسی می‌کند.

---

## 10. Benchmark Strategy

هر Policy باید روی یک Suite ثابت مقایسه شود:

1. instanceهای کوچک که MILP exact جواب می‌دهد؛
2. stress benchmark فعلی؛
3. 42-day synthetic suite؛
4. disruption/replanning suite؛
5. historical plant replay وقتی داده آماده شد.

KPIها:

- shortage batches؛
- max shortage ratio؛
- tardiness؛
- overtime tier؛
- emergency routing؛
- heavy adjacency؛
- setup؛
- makespan؛
- schedule stability؛
- runtime؛
- invalid action attempts؛
- validator errors.

---

## 11. نقش مدل فعلی در معماری جدید

### `core.py`
Plant/domain logic.

### Eligibility / duration / setup
برای Action Masking و Transition استفاده می‌شوند.

### MILP
Oracle/benchmark روی instance کوچک.

### Hybrid
Baseline policy برای instance بزرگ.

### Validator
Safety net مستقل برای Episode/Schedule خروجی.

### Synthetic suite
Training/validation workload اولیه.

در نتیجه توسعه Simulator نباید duplicate implementation از قوانین کارخانه بسازد.

---

## 12. Interface پیشنهادی کد

```text
banbury_aps/simulator/
  state.py
  events.py
  actions.py
  environment.py
  transition.py
  policies/
    greedy.py
    beam.py
    mcts.py
    rl_adapter.py
```

Interface پایه:

```python
state = env.reset(scenario)
actions = env.feasible_actions()
action = policy.select(state, actions)
state, reward_info, done = env.step(action)
```

`reward_info` بهتر است تمام KPI components را جدا نگه دارد و فقط یک scalar مبهم برنگرداند.

---

## 13. تست‌های لازم برای Simulator

قبل از RL:

- deterministic replay؛
- no invalid action leakage؛
- same duration as APS core؛
- same eligibility؛
- same setup؛
- same aging؛
- same fixed/freeze semantics؛
- downtime events؛
- inventory conservation؛
- route conservation؛
- end-of-episode validator pass؛
- comparison with MILP on tiny instances.

---

## 14. شرط شروع RL

RL نباید شروع شود تا:

- State contract freeze شود؛
- Action contract freeze شود؛
- Transition deterministic tests پاس شوند؛
- hierarchical objective semantics freeze شود؛
- greedy baseline وجود داشته باشد؛
- small instances با MILP compare شوند؛
- environment throughput برای training کافی باشد.

در غیر این صورت رفتار بد Agent قابل نسبت‌دادن به Environment/Reward/Training نخواهد بود.

---

## 15. نتیجه

ایده Simulator/Agent برای این پروژه مناسب است، مخصوصاً برای Replanning، اما ارزش اصلی آن زمانی ایجاد می‌شود که قوانین کارخانه و Objective semantics در هسته فعلی ثابت باشند.

مسیر توصیه‌شده:

`APS v2.2 semantics -> Simulator -> Greedy -> Look-ahead/Beam -> MCTS -> RL`

نه:

`RL first -> سپس تلاش برای فهمیدن اینکه Reward و Environment درست بوده‌اند یا نه`.
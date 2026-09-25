# Runtime اجرایی hierarchical_v4 — بازنگری جلسه 2026-09-25

این سند مرز بین **مدل هدف vNext**، **runtime اجرایی فعلی v4** و **زیرساخت exact-v6** را روشن می‌کند.

## 1. چرا runtime جدا ساخته شد؟

`hierarchical_v3` و exact MILP v5 برای reproducibility حفظ شده‌اند. بازخورد جدید جلسه semantics متفاوتی اضافه می‌کند:

1. تعهد مشتری در `H_service` سنجیده می‌شود؛
2. schedule تا `H_plan >= H_service` می‌تواند ادامه یابد؛
3. Finalی که بعد از `H_service` usable می‌شود، on-time نیست؛
4. بین دو برنامه با shortage یکسان در EOD، برنامه‌ای بهتر است که shortage را زودتر جبران کند؛
5. setup ممکن است تابع `(previous compound, next compound, machine)` باشد؛
6. 2h weighing lead فقط برای Heavy Master1 و فقط وقتی weighing هنوز تمام نشده اعمال می‌شود.

MILP v5 فعلی مورد 3 و 4 را در service balance خود ندارد. بنابراین v4 روی آن backend با برچسب «exact» route نشده است.

---

## 2. entry point

Python API:

```python
from banbury_aps import solve_v4_heuristic

result = solve_v4_heuristic(plant, scenario)
```

CLI:

```bash
python optimizer_v4.py \
  --plant plant.yaml \
  --scenario examples/scenario_v4_recovery.yaml \
  --out outputs/v4
```

خروجی:

- `schedule.csv`
- `unscheduled.csv`
- `summary.json`
- `validation.json`

برای v4 از `optimizer_v4.py` استفاده کنید. `optimizer.py` خط پایدار v3/legacy است و عمداً semantics جدید را بی‌صدا فعال نمی‌کند.

---

## 3. Horizon contract

نمونه:

```yaml
horizon_sec: 86400
service_horizon_sec: 86400
planning_horizon_sec: 115200
recovery_checkpoints_sec: [93600, 100800, 108000, 115200]
```

در runtime v4:

```text
working horizon_sec = planning_horizon_sec
```

ولی اگر `default_due_sec` داده نشده باشد:

```text
default_due_sec = service_horizon_sec
```

می‌شود.

این distinction ضروری است. اگر `horizon_sec` را فقط به 32h افزایش بدهیم ولی due را نیز ناخواسته 32h کنیم، مدل دیگر shortage ساعت 24 را به‌درستی نمی‌بیند.

این preparation در `banbury_aps/v4_scenario.py` متمرکز است و API مستقیم، CLI و portfolio همگی از یک قرارداد استفاده می‌کنند.

---

## 4. معیار recovery

Audit/ranking v4 از metric دقیق زیر استفاده می‌کند:

```text
RECOVERY_AREA_f
 = integral from H_service to H_plan of SHORT_f(t) dt
```

واحد:

```text
final-equivalent batch-second
```

اگر 10 batch shortage در EOD وجود داشته باشد و همه آن‌ها 2 ساعت بعد usable شوند:

```text
RECOVERY_AREA = 10 * 2h
```

و اگر همان 10 batch چهار ساعت بعد برسند، area دو برابر است.

`recovery_checkpoints_sec` همچنان برای گزارش و exact-v6 مفید است؛ ranking heuristic اصلی audit به checkpoint resolution وابسته نیست.

برای سنجش خطای discretization، audit اکنون دو مقدار دیگر هم می‌دهد:

```text
RIGHT_ENDPOINT_AREA <= CONTINUOUS_AREA <= LEFT_ENDPOINT_AREA
```

برای shortage نزولی:

- right endpoint یک lower bound خوش‌بینانه است؛
- left endpoint یک upper bound محافظه‌کارانه است؛
- فاصله‌ی این دو، envelope خطای checkpointهاست.

---

## 5. Objective order فعلی v4

Candidateها lexicographically مقایسه می‌شوند:

1. total service shortage در `H_service`؛
2. max normalized shortage در `H_service`؛
3. exact recovery area بعد از EOD؛
4. negative production utility؛
5. total tardiness؛
6. shift-extension cost؛
7. emergency batches؛
8. C contamination؛
9. weighing-relief violations؛
10. heavy adjacency؛
11. baseline machine changes؛
12. baseline start deviation؛
13. sequence setup؛
14. makespan.

Production utility فقط به Finalی اعتبار می‌دهد که تا `H_plan` **usable** شده باشد. اگر mixing قبل از `H_plan` تمام شود ولی aging بعد از `H_plan` تمام شود، surplus utility نمی‌گیرد.

ترتیب بالا **runtime proposal** است، نه plant-approved policy نهایی.

---

## 6. Weighing state

ورودی اختیاری:

```yaml
replan_time_sec: 36000
weighing_pending_compounds: [CHSUX]
weighing_lead_sec: 7200
```

یا remaining time صریح:

```yaml
weighing_remaining_sec_by_compound:
  CHSUX: 2700
```

قاعده:

```text
release(CHSUX)
 = max(base_release, replan_time + remaining_weighing)
```

فقط وقتی:

- compound در `rules.weighing_heavy_masters` باشد؛
- `plant.compounds[c].type == "Master 1"` باشد؛
- weighing برای آن compound pending باشد.

Master2 با همین flag دوباره 2h lead نمی‌گیرد.

Unknown compound، زمان منفی، non-finite یا مقدار non-integer در v4 runtime reject می‌شود.

---

## 7. Transition-dependent setup

Schema اختیاری:

```yaml
rules:
  setup_sec_by_transition:
    A:
      CHRUX:
        CIKUX: 420
        CJKUX: 600
```

معنی:

```text
setup_sec_by_transition[m][previous][next]
```

**کل setup لازم برای همان transition** است.

اگر pair صریح وجود نداشته باشد، runtime v4 به transition logic فعلی fallback می‌کند؛ این fallback شامل cleaning ویژه‌ی `B: Final/Rework -> Master` نیز هست و فقط `between_priority_sec` ساده نیست.

### وضعیت implementation فعلی

Transition matrix در سه سطح حضور دارد:

1. **constructor:** `banbury_aps/heuristic_v4.py` در gap insertion setup قبل و بعد candidate را با `transition_setup_v4` محاسبه می‌کند؛
2. **local search:** `banbury_aps/local_search_v4.py` هر sequence جدید را با همان transition setup بازسازی می‌کند؛
3. **validator مستقل:** بعد از انتخاب جواب، ترتیب هر mixer دوباره چک می‌شود:

```text
start(next) >= end(previous) + setup(previous,next,m)
```

پس setup matrix نه metric تزئینی است و نه warning post-hoc؛ construction، improvement و validation همگی آن را enforce می‌کنند.

---

## 8. Constructive و local-search v4

### Constructor

`banbury_aps/heuristic_v4.py` یک candidate اتمیک می‌سازد و این semantics را native دارد:

- route precedence و aging فعلی؛
- availability windows / downtime؛
- fixed/frozen jobs؛
- service-critical route protection؛
- Heavy Master1 release ناشی از weighing state؛
- pairwise transition setup در gap insertion؛
- current lot generation و current machine eligibility.

### Native local search

`banbury_aps/local_search_v4.py` relocation و cross-machine relocation را بررسی می‌کند. هر candidate از صفر تحت قیود زیر rebuild می‌شود:

- technology precedence؛
- aging lag؛
- release؛
- availability/downtime؛
- frozen/fixed state؛
- machine eligibility؛
- pairwise v4 setup.

حرکت فقط وقتی پذیرفته می‌شود که کلید کامل `hierarchical_v4` بهتر شود؛ legacy scalar اجازه‌ی trade-off روی service/recovery بالادستی را ندارد.

### Engine contract

```text
engine=heuristic   -> constructive portfolio only
engine=hybrid      -> constructive + v4 local relocation
engine=local       -> constructive + v4 local relocation
engine=auto        -> local phase if local_search_enabled=true
engine=matheuristic -> rejected for now
engine=milp         -> rejected for now
```

`matheuristic` تا وقتی repair MILP با semantics v4 ساخته نشده فعال نمی‌شود.

### Budget

constructorها و local phase یک monotonic phase-admission budget مشترک دارند. phaseای که قبل از deadline شروع شده می‌تواند اتمیک تمام شود؛ phase جدید بعد از deadline شروع نمی‌شود. overrun احتمالی صریحاً در KPI ثبت می‌شود.

این runtime همچنان heuristic/search است:

```text
exact_optimality_claimed = false
```

---

## 9. Shift reporting

بازه‌های مدیریتی از effective capacity جدا نگه داشته می‌شوند. ورودی می‌تواند برای هر shift این metadata را داشته باشد:

```yaml
- start_sec: 0
  end_sec: 25200
  label: Shift-1
  mode: normal
```

خروجی v4 می‌تواند شامل این‌ها باشد:

```text
shift_label
shift_mode
reporting_shift_labels
reporting_shift_modes
reporting_shift_count
```

اگر downtime subtraction یا continuous-window merge ساختار capacity solver را عوض کند، label مدیریتی اصلی از `reporting_shifts` حفظ می‌شود.

---

## 10. Exact-v6 Phase A — checkpoint service model

فایل اجرایی:

```text
banbury_aps/checkpoint_milp.py
```

وجود دارد. این فقط design doc نیست؛ یک formulation block قابل‌استفاده با Builder فعلی است.

متغیر اصلی checkpoint:

```text
B[i,h] = 1  iff Final i is usable by checkpoint h
```

با semantics:

```text
B[i,h]=1 => E_i + age_i <= H_h
present_i=1 and B[i,h]=0 => E_i + age_i >= H_h + epsilon
B[i,h] <= B[i,h+1]
```

سپس:

```text
SHORT[p,h] >= demand_p - final_inventory_p
             - sum_i final_equiv_i * B[i,h]
```

Phase A فعلی تولید می‌کند:

- `complete_by[i,h]`؛
- shortage در EOD و checkpointها؛
- fairness در EOD؛
- EOD total service expression شامل direct/rework missing؛
- monotone shortage؛
- right-endpoint recovery expression؛
- left-endpoint recovery bound.

تست‌های مرزی نوشته شده‌اند برای:

- usable دقیقاً در EOD؛
- usable یک ثانیه بعد از EOD؛
- aging که completion فیزیکی قبل EOD را به service-late تبدیل می‌کند؛
- monotone completion flags؛
- parity با audit مستقل v4.

### Naming/proof boundary

حتی بعد از اتصال این block به scheduling MILP:

```text
exact checkpoint formulation
```

با

```text
exact continuous recovery formulation
```

یکی نیست.

تا وقتی equivalence ثابت نشده باشد، proof checkpoint نباید به‌عنوان proof دقیق integral پیوسته معرفی شود. continuous audit و envelope right/left مرجع مستقل باقی می‌مانند.

---

## 11. Joint Q model boundary

runtime v4 هنوز generated-job architecture فعلی را اجرا می‌کند.

مدل هدف:

```text
Q[r,k,m]
F[i,j]
G[i,j]
```

و endogenous shared inventory/material flow هنوز solver runtime را جایگزین نکرده است.

`build_route_graph` فعلی عمداً این inputهای مبهم را رد می‌کند:

- route خالی؛
- compound تکراری در route وقتی coefficient source هنوز compound-keyed است؛
- coefficient برای compound خارج route؛
- coefficient صفر/منفی/non-finite.

برای repeated compound واقعی در یک route، schema بعدی باید coefficient را stage-indexed کند، نه اینکه دو stage را با یک key compound مخلوط کند.

### executable now

- two horizons؛
- checkpoint-aware service accounting؛
- exact continuous recovery-area audit؛
- heavy Master1 weighing release؛
- transition setup native در constructor و local search؛
- independent transition setup hard validation؛
- multi-start v4 candidate ranking؛
- native relocation/cross-machine improvement؛
- shift reporting metadata؛
- checkpoint-MILP Phase-A block؛
- CLI و Python API مستقل.

### target formulation

- joint lot size/assignment `Q[r,k,m]`؛
- endogenous material flow؛
- joint shared inventory allocation؛
- lot-level WIP/provenance؛
- pair-swap/LNS/matheuristic v4؛
- full exact v4/v6 scheduling MILP یا decomposition.

---

## 12. Test / CI boundary

تست‌های جدید/گسترش‌یافته شامل این‌ها هستند:

- `tests/test_model_vnext_contract.py`
- `tests/test_objective_policy_v4.py`
- `tests/test_service_accounting.py`
- `tests/test_v4_runtime.py`
- `tests/test_v4_transition_setup.py`
- `tests/test_heuristic_v4_setup_insertion.py`
- `tests/test_local_search_v4.py`
- `tests/test_v4_api_dispatch.py`
- `tests/test_v4_exact_boundary.py`
- `tests/test_checkpoint_milp.py`
- `tests/test_checkpoint_milp_parity.py`

GitHub Actions فعلی workflow استاندارد `ubuntu-latest` دارد، ولی job قبل از runner allocation تمام می‌شود:

```text
runner_id = 0
steps = []
```

بنابراین failure hosted فعلی evidence of code failure نیست؛ و در عین حال full-suite pass نیز ادعا نمی‌شود. PR تا اجرای regression معتبر Draft می‌ماند.

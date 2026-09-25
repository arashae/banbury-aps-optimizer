# Runtime اجرایی hierarchical_v4 — بازنگری جلسه 2026-09-25

این سند مرز بین **مدل هدف vNext** و **runtime اجرایی فعلی v4** را روشن می‌کند.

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

`recovery_checkpoints_sec` همچنان برای گزارش useful است؛ ranking اصلی audit به checkpoint resolution وابسته نیست.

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

Unknown compound، زمان منفی یا مقدار non-integer در v4 runtime reject می‌شود.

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

اگر pair صریح وجود نداشته باشد، runtime v4 به `transition_setup` فعلی fallback می‌کند تا backward compatibility حفظ شود.

### وضعیت implementation

Constructor فعلی هنوز transition matrix را native داخل insertion search استفاده نمی‌کند. برای جلوگیری از false feasibility:

1. candidate با scheduler فعلی ساخته می‌شود؛
2. v4 validator sequence را مستقل بازسازی می‌کند؛
3. setup واقعی pair را بررسی می‌کند؛
4. اگر `start(next) < end(prev) + setup(prev,next,m)` باشد، candidate قبل از ranking رد می‌شود.

پس matrix از نظر **feasibility سخت** enforce می‌شود، هرچند search هنوز از آن برای ساخت candidate استفاده نمی‌کند.

مرحله بعدی runtime این است که همین lookup داخل gap-insertion/local-search native شود تا rejection rate کاهش یابد.

---

## 8. Exact solver boundary

در v4:

```yaml
engine: milp
```

فعلاً عمداً reject می‌شود.

دلیل: MILP v5 فعلی service balance را با `present[Final]` می‌سازد و completion relative to `H_service` را به‌عنوان variable مستقل مدل نمی‌کند. وصل‌کردن v4 به همان backend بدون تغییر formulation، جواب مسئله دیگری را با label اشتباه «v4 exact» تولید می‌کند.

برای exact v4 حداقل این موارد لازم‌اند:

- completion/usable-by-service variables؛
- service balance در checkpoint EOD؛
- post-EOD recovery representation؛
- proof ledger برای recovery stage؛
- parity test بین exact objective و independent v4 audit.

تا آن زمان:

```text
exact_optimality_claimed = false
```

در KPI ثبت می‌شود.

---

## 9. Joint Q model boundary

runtime v4 هنوز generated-job architecture فعلی را اجرا می‌کند.

مدل هدف:

```text
Q[r,k,m]
F[i,j]
G[i,j]
```

و endogenous shared inventory/material flow هنوز solver runtime را جایگزین نکرده است.

بنابراین دو لایه را جدا نگه می‌داریم:

### executable now

- two horizons؛
- checkpoint-aware service accounting؛
- exact recovery-area audit؛
- heavy Master1 weighing release؛
- explicit transition setup hard validation؛
- multi-start v4 candidate ranking؛
- independent existing validator + v4 setup validator.

### target formulation

- joint lot size/assignment `Q[r,k,m]`؛
- endogenous material flow؛
- joint shared inventory allocation؛
- lot-level WIP/provenance؛
- exact v4 MILP / decomposition.

---

## 10. Test boundary

تست‌های جدید:

- `tests/test_model_vnext_contract.py`
- `tests/test_objective_policy_v4.py`
- `tests/test_service_accounting.py`
- `tests/test_v4_runtime.py`
- `tests/test_v4_transition_setup.py`

GitHub Actions فعلی قبل از اجرای stepها fail می‌شود (`steps=null`). بنابراین until runner infrastructure is restored، CI failure evidence of code failure نیست؛ و در عین حال full-suite pass نیز ادعا نمی‌شود.

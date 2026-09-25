# طرح MILP v6 برای Service Horizon + Recovery Checkpoints

> وضعیت: **Design specification — not implemented exact runtime yet**
>
> هدف این سند این است که مسیر exact بعدی را بدون ادعای نادرست درباره objective پیوسته‌ی v4 مشخص کند.

## 1. چرا MILP v5 را نمی‌توان مستقیم v4 نامید؟

در MILP v5 فعلی service quantity از `present[Final]` ناشی می‌شود. بنابراین اگر یک Final در افق 32h schedule شود ولی بعد از ساعت 24 usable شود، presence آن می‌تواند در balance نهایی دیده شود؛ در حالی که v4 باید آن را در `H_service=24h` shortage حساب کند.

پس حداقل به مفهوم زیر نیاز داریم:

```text
COMPLETE_BY[i,h] ∈ {0,1}
```

که بیان کند Final lot `i` تا checkpoint `h` **usable** شده است:

```text
end_i + age_i <= tau_h
```

نه صرفاً اینکه lot در کل planning horizon حضور دارد.

---

## 2. دو سطح exactness را جدا می‌کنیم

### 2.1 چیزی که MILP v6 می‌تواند exact باشد

برای checkpointهای از پیش تعریف‌شده:

- assignment؛
- sequencing؛
- setup؛
- precedence/aging؛
- completion-by-checkpoint؛
- shortage در هر checkpoint؛
- EOD shortage؛
- EOD fairness؛
- weighted/checkpoint recovery area؛
- بقیه soft policy levels؛

همه می‌توانند در یک MILP staged lexicographic دقیق حل شوند.

### 2.2 چیزی که checkpoint MILP به‌تنهایی exact نیست

Policy audit فعلی v4 تعریف می‌کند:

```text
RECOVERY_AREA_f
 = ∫[H_service,H_plan] SHORT_f(t) dt
```

با eventهای واقعی completion.

اگر MILP فقط checkpointهای 26h/28h/... را ببیند، دو completion در ساعت 25:05 و 25:55 ممکن است در objective checkpoint یکسان دیده شوند. پس:

```text
checkpoint-recovery optimum != guaranteed continuous-recovery optimum
```

مگر اینکه تمام eventهای ممکن یا formulation دقیق ordering/time-area وارد مدل شوند.

بنابراین نام صحیح backend پیشنهادی:

```text
MILP v6 — exact checkpoint lexicographic formulation
```

است، نه «exact continuous v4».

---

## 3. Sets

```text
J       generated candidate lots/jobs in transitional runtime
M       mixers
H       service/recovery checkpoints
H+      checkpoints strictly after H_service
F       demanded Final products
```

در migration نهایی joint-Q، `J` با `(r,k)` جایگزین می‌شود؛ ولی می‌توان checkpoint service را ابتدا روی generated-job architecture پیاده کرد.

---

## 4. Variables

### Existing v5

```text
present_i
start_i
end_i
assign_im
arc_ijm
...
```

### New checkpoint variables

برای Final lot `i` و checkpoint `h`:

```text
B_ih ∈ {0,1}
```

`B_ih=1` یعنی lot تا `tau_h` usable است.

برای محصول `f`:

```text
SHORT_fh >= 0
MAX_SHORT_RATIO >= 0
```

برای surplus در planning horizon همان v5 variables قابل استفاده‌اند، ولی service-stage balance باید از checkpoint completion جدا شود.

---

## 5. Linking completion to time

اگر lot present نباشد، completed-by-checkpoint هم نمی‌تواند 1 باشد:

```text
B_ih <= present_i
```

برای implication:

```text
B_ih = 1 => end_i + age_i <= tau_h
```

MILP:

```text
end_i + age_i <= tau_h + M_late_ih (1 - B_ih)
```

اما این به‌تنهایی اجازه می‌دهد یک lot زودتمام‌شده `B=0` بماند. چون stage shortage آن را reward می‌کند، برای checkpointهایی که shortage active است معمولاً optimizer آن را 1 می‌کند؛ با این حال برای یک semantics کاملاً canonical بهتر است reverse implication نیز مدل شود.

یک راه binary-complete:

```text
end_i + age_i >= tau_h + eps - M_early_ih B_ih - M_absent_i(1-present_i)
```

تا وقتی job present است:

```text
B_ih = 0 => ready_i > tau_h
```

با زمان integer-second می‌توان `eps=1 sec` گرفت؛ اگر continuous time واقعی باشد باید tolerance contract روشن باشد.

---

## 6. Monotonicity

اگر checkpointها مرتب باشند:

```text
B_i,h <= B_i,h+1
```

این symmetry و numerical ambiguity را کم می‌کند.

---

## 7. Service balance در checkpoint

برای Final product `f`:

```text
AVAILABLE_fh
 = allocated_initial_final_equiv_f
 + Σ_{i∈Final(f)} final_equiv_qty_i * B_ih
```

و:

```text
SHORT_fh >= D_f - AVAILABLE_fh
SHORT_fh >= 0
```

برای `h = H_service`، این shortage اصلی EOD است.

**توجه:** تا زمانی که shared inventory allocation endogenous نشده، `allocated_initial_final_equiv_f` همان allocation preprocessing فعلی است. این limitation باید در proof report بماند.

---

## 8. Fairness در EOD

برای هر `f`:

```text
MAX_SHORT_RATIO >= SHORT_f,Hservice / max(1,D_f)
```

این stage دقیقاً counterpart checkpoint-aware fairness است.

---

## 9. Recovery checkpoint objective

اگر checkpointها:

```text
h0 = H_service < h1 < ... < hn = H_plan
```

باشند، approximation ساده:

```text
RECOVERY_CP
 = Σ_f Σ_{k=1..n} (tau_hk - tau_h{k-1}) * SHORT_f,hk
```

است.

این right-endpoint approximation است. برای shortage غیرصعودی، معمولاً area واقعی را underestimate می‌کند چون recovery داخل interval را از ابتدای interval credit می‌دهد.

برای reporting دقیق باید بعد از solve، `objective_policy_v4.py` روی schedule نهایی اجرا شود و گزارش کند:

```text
recovery_checkpoint_batch_seconds
recovery_continuous_audit_batch_seconds
recovery_discretization_gap_batch_seconds
```

---

## 10. Conservative alternative

اگر بخواهیم checkpoint objective محافظه‌کار باشد:

```text
RECOVERY_CP_LEFT
 = Σ_f Σ_k Δ_k * SHORT_f,h{k-1}
```

این برای shortage غیرصعودی معمولاً overestimate است.

پس می‌توان هر دو bound را گزارش کرد:

```text
right_endpoint <= continuous_area <= left_endpoint
```

در شرایط monotone service accumulation.

این یک مزیت مهم برای v6 است: حتی اگر continuous optimum را ثابت نکنیم، کیفیت discretization قابل‌اندازه‌گیری می‌شود.

---

## 11. Lexicographic stages پیشنهادی v6

```text
1. EOD total service shortage
2. EOD max normalized shortage
3. checkpoint recovery area
4. negative production utility
5. tardiness
6. extension cost
7. emergency batches
8. C contamination
9. weighing-relief violations
10. heavy adjacency
11. baseline machine changes
12. baseline start deviation
13. sequence setup
14. makespan
```

این order مطابق runtime proposal فعلی است و هنوز plant-approved نهایی نیست.

---

## 12. Exact-proof naming

اگر همه staged MILPها با zero-gap proof بسته شوند، status مناسب:

```text
OPTIMAL_CHECKPOINT_LEXICOGRAPHIC
```

نه:

```text
OPTIMAL_CONTINUOUS_RECOVERY
```

KPI باید داشته باشد:

```json
{
  "exact_for_checkpoint_formulation": true,
  "exact_for_continuous_recovery_policy": false
}
```

مگر اینکه formulation آینده واقعاً continuous recovery area را exact کند.

---

## 13. Pairwise setup در v6

v6 باید setup را با همان contract v4 بگیرد:

```text
setup_sec_by_transition[m][previous][next]
```

اگر pair موجود نبود، legacy transition fallback قابل استفاده است.

اما برخلاف heuristic که post-validation هم دارد، exact model باید همان setup را داخل arc constraint استفاده کند:

```text
start_j >= end_i + setup_ijm - M_ijm(1-arc_ijm)
```

و `M_ijm` باید از bounds pair-specific ساخته شود.

---

## 14. Weighing در v6

تا وقتی weighing resource مستقل نداریم، release-time abstraction فعلی قابل انتقال است:

```text
release_i = max(base_release_i, replan_time + remaining_weigh_i)
```

فقط برای Heavy Master1 pending.

وقتی داده resource آماده شد، weighing باید task/capacity مستقل شود و release abstraction کنار برود یا به lower bound تبدیل شود.

---

## 15. Acceptance tests قبل از فعال‌کردن v6

حداقل test set:

1. Final قبل از EOD → `B_service=1`؛
2. Final یک ثانیه بعد از EOD → `B_service=0`؛
3. aging باعث عبور ready time از EOD شود → on-time credit ممنوع؛
4. monotonic `B_ih`؛
5. same EOD shortage, earlier checkpoint recovery wins؛
6. exact checkpoint objective با independent checkpoint audit برابر باشد؛
7. continuous audit gap گزارش شود؛
8. pairwise transition setup در exact arc constraint و validator parity داشته باشد؛
9. shared Final inventory double-count نشود؛
10. non-unit Final coefficient parity حفظ شود؛
11. hard due و service checkpoint با هم ناسازگار نشوند؛
12. v3 frozen fixtures بدون تغییر بمانند.

---

## 16. مسیر implementation پیشنهادی

```text
Phase A
v5 clone -> checkpoint service variables -> EOD shortage parity tests

Phase B
recovery checkpoints -> staged objective -> exact checkpoint proof ledger

Phase C
v4 continuous audit after solve -> discretization bound/gap reporting

Phase D
transition setup matrix native exact arcs

Phase E
migrate generated q_j architecture to joint Q[r,k,m] + material flow
```

این ترتیب اجازه می‌دهد exact service semantics زودتر وارد شود، بدون اینکه migration بزرگ joint-Q را با recovery formulation در یک تغییر پرریسک قاطی کنیم.

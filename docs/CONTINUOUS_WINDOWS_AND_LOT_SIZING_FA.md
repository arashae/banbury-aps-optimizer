# پنجره‌های ظرفیت پیوسته و اندازه‌گذاری تطبیقی Jobها

این سند مرجع فارسی تغییرات تقویم ظرفیت و اندازه Job در Banbury APS است. پیاده‌سازی متناظر در `banbury_aps/preprocess.py`، `banbury_aps/lot_sizing.py` و `banbury_aps/core.py` قرار دارد.

## 1. مسئله‌ای که اصلاح شد

دو محدودیت در مدل قبلی وجود داشت:

1. زمان شروع Jobها پیوسته بود، اما هر Job باید کامل داخل یک Window حل‌گر جا می‌شد؛ بنابراین حتی دو Window کاملاً چسبیده نیز مرز مصنوعی ایجاد می‌کردند.
2. Job Generation فقط از سقف تعداد Batch استفاده می‌کرد و Greedy بود؛ در نتیجه ممکن بود آخرین Job بسیار کوچک شود، مثلاً `22 -> 10,10,2`.

نسخه جدید این دو مسئله را بدون تغییر دادن ترتیب 13 سطحی `hierarchical_v3` حل می‌کند.

## 2. پنجره‌های ظرفیت پیوسته

با `continuous_capacity_windows: true`، بازه‌های ظرفیت چسبیده یا هم‌پوشان بعد از کسر Downtime به یک بلوک ظرفیت پیوسته تبدیل می‌شوند. مثال `[0,1000] + [1000,2000] -> [0,2000]`. Gap مثبت و Downtime همچنان Hard هستند و هیچ Jobی حق عبور از آن‌ها را ندارد.

وقتی `shift_extension_policy.enabled=true` باشد، مرز Shiftهای اسمی فعلاً حفظ می‌شود تا حسابداری هزینه Tierهای `420/440/460/480` در Exact MILP v5 مبهم نشود.

## 3. اندازه‌گذاری تطبیقی Jobها

```yaml
lot_sizing_policy:
  enabled: true
  default_min_batches_per_job: 3
  default_max_batches_per_job: 15
  by_compound:
    GHSUW: {min_batches_per_job: 4, max_batches_per_job: 10}
    GHTUW: {min_batches_per_job: 3, max_batches_per_job: 15}
```

برای مقدار کل `Q` و Bounds برابر `L,U`:

```text
sum_j q_j = Q
L <= q_j <= U
q_j integer
```

هدف اصلی کمینه‌کردن تعداد Jobهاست. Tie-break قطعی، Jobهای اول را تا حد ممکن بزرگ می‌کند ولی حداقل لازم برای Jobهای بعدی را نگه می‌دارد.

مثال‌ها:

```text
Q=22, L=5, U=10  =>  [10,7,5]
Q=27, L=4, U=10  =>  [10,10,7]
Q=23, L=3, U=15  =>  [15,8]
```

اگر Partition صحیح وجود نداشته باشد، مدل صریحاً خطا می‌دهد و Job خارج از Bounds تولید نمی‌کند.

## 4. محدودیت‌های کارخانه همچنان Hard هستند

حد بالای موثر Job از Tightest Limit به‌دست می‌آید:

```text
effective_max = min(
    plant max_batches_per_priority,
    type-specific max,
    calendar-fit max,
    configured lot-sizing max
)
```

پس Scenario نمی‌تواند سقف فنی کارخانه را شل کند؛ فقط می‌تواند آن را محدودتر کند.

## 5. تفکیک Lot Sizing از Scheduling

نسخه فعلی دو لایه دارد:

```text
Demand / Required Quantity
        ↓
Exact bounded integer lot-sizing
        ↓
Fixed generated Job quantities
        ↓
APS scheduling / MILP v5 / hierarchical hybrid
```

لایه Lot Sizing تعداد Job و تعداد Batch هر Job را تعیین می‌کند. لایه Scheduling سپس Machine، Start/End، Sequence، Setup، Tardiness، Extension، Emergency، Stability و سایر سطوح `hierarchical_v3` را بهینه می‌کند.

Variable کردن مستقیم `q_j` داخل MILP v5 به Reformulation کامل Route-flow، quantity-overlap، Aging، Precedence، Duration و Validator نیاز دارد؛ بنابراین فعلاً به‌صورت ناقص وارد MILP نشده است.

## 6. Replanning

Job IDها برای ورودی و Lot-sizing Policy ثابت deterministic هستند. تغییر Min/Max می‌تواند تعداد و اندازه Jobها و در نتیجه IDها را عوض کند؛ بنابراین Replan دارای Frozen Job باید از همان Policy برنامه پایه استفاده کند مگر تغییر Identity به‌صورت آگاهانه پذیرفته شود.

## 7. سازگاری عقب‌رو

```yaml
lot_sizing_policy:
  enabled: false
```

رفتار Max-only قبلی را برمی‌گرداند. همچنین `continuous_capacity_windows: false` Merge پنجره‌های چسبیده را غیرفعال می‌کند.

## 8. مسیر پیاده‌سازی

- `banbury_aps/preprocess.py`: `merge_contiguous_windows(...)` و `effective_shifts(...)`.
- `banbury_aps/lot_sizing.py`: `lot_size_bounds(...)` و `adaptive_split_qty(...)`.
- `banbury_aps/core.py`: استفاده از Lot Sizing برای Route Jobs، Direct Requirements و Line Rework.
- `scenario_template.yaml`: Configuration رسمی هر دو قابلیت.

## 9. Regression Coverage

`tests/test_continuous_windows_and_lot_sizing.py` این موارد را پوشش می‌دهد:

1. عبور Job از مرز دو Window چسبیده؛
2. حفظ Downtime به‌عنوان Hard Gap؛
3. Rebalance کردن remainder کوچک؛
4. Bounds مستقل برای Compoundهای مختلف؛
5. Fail صریح Partition ناممکن؛
6. حفظ Legacy Split در حالت غیرفعال بودن Policy.

Hosted CI برای Commit این قابلیت Run قابل‌استناد تولید نکرده بود؛ بنابراین وجود Regressionها با ادعای اجرای موفق Hosted Suite یکی نیست و Release Evidence باید از Runner واقعی ثبت شود.

## 10. محدودیت فعلی

نسخه فعلی **adaptive lot sizing exact** است، ولی **joint lot-size + schedule MILP** نیست. Joint formulation آینده باید Material/Route Flow، Stage Quantity Matching، Precedence، Duration Linearization، Service Accounting، Frozen-job identity و Independent Validator را همزمان بازطراحی کند.
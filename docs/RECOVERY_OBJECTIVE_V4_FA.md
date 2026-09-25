# قرارداد دقیق Late-Recovery در `hierarchical_v4`

این سند یک اصلاح review روی پیش‌نویس محدودیت‌هاست.

## مسئله

در نسخه اولیه، recovery با checkpointهای گسسته تقریب زده شده بود:

```text
sum_h Delta_h * SHORT[f,h]
```

این نمایش برای MILP time-phased و گزارش‌گیری مفید است، اما اگر یک Final در ساعت 25 و Final دیگری در ساعت 25:50 آماده شوند و اولین checkpoint ساعت 26 باشد، ممکن است هر دو در checkpoint بعدی shortage یکسانی داشته باشند. این برای نکته استاد — «دو ساعت دیرتر بهتر از چند ساعت دیرتر است» — به اندازه کافی دقیق نیست.

## قرارداد نهایی audit/ranking

برای هر محصول `f`:

```text
S_f(t) = max(0, D_f - AVAILABLE_f(t))
```

که availability فقط Final واقعاً قابل‌مصرف را شامل می‌شود؛ یعنی completion به‌علاوه aging/final release lag.

معیار recovery:

```text
RECOVERY_AREA_f
  = integral from H_service to H_plan of S_f(t) dt

RECOVERY_AREA
  = sum_f RECOVERY_AREA_f
```

واحد:

```text
final-equivalent batch * second
```

در schedule گسسته این انتگرال دقیقاً از eventهای `ready_after_age_sec` محاسبه می‌شود. بنابراین اگر 10 batch در EOD کم باشد:

- آماده‌شدن همه 10 batch، 2 ساعت بعد از EOD -> `10 * 7200` batch-seconds؛
- آماده‌شدن همان 10 batch، 4 ساعت بعد -> `10 * 14400` batch-seconds.

پس recovery زودتر همیشه بهتر رتبه می‌گیرد، حتی اگر هر دو completion بین دو checkpoint گزارش‌گیری قرار بگیرند.

## نقش checkpointها

`recovery_checkpoints_sec` حذف نمی‌شود. از آن برای:

- گزارش shortage در ساعت‌های مشخص؛
- dashboard؛
- و در صورت نیاز linearization تقریبی داخل یک MILP time-phased

استفاده می‌شود.

اما **معیار audit/ranking v4 به checkpoint resolution وابسته نیست**.

## اگر تا `H_plan` جبران نشود

کمبود باقی‌مانده تا انتهای `H_plan` زیر منحنی باقی می‌ماند. مثلاً اگر 10 batch از EOD تا انتهای یک look-ahead هشت‌ساعته همچنان نرسد:

```text
RECOVERY_AREA = 10 * 8h
```

این باعث می‌شود مدل بین «کمی دیر ولی داخل look-ahead» و «هنوز تحویل‌نشده در انتهای look-ahead» تمایز روشن داشته باشد.

## ترتیب پیشنهادی v4

تا زمان تصمیم جدید plant/planner، نسخه reviewed به شکل زیر تعریف می‌شود:

```text
1. total service shortage at H_service
2. max normalized shortage at H_service
3. exact RECOVERY_AREA
4. negative production utility
5. total tardiness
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

این ordering یک **software proposal reviewed** است و تصمیم کسب‌وکار نهایی کارخانه درباره جای fairness/recovery می‌تواند آن را تغییر دهد.

## پیاده‌سازی فعلی PR

- `scheduled_final_equivalents_by_checkpoint(...)` برای service snapshot؛
- `_exact_recovery_area(...)` در `objective_policy_v4.py` برای انتگرال event-based؛
- regression test که دو completion را **هر دو قبل از اولین recovery checkpoint** قرار می‌دهد و ثابت می‌کند زمان دقیق completion همچنان رتبه را تغییر می‌دهد.

`hierarchical_v3` دست‌نخورده می‌ماند. Exact MILP v5 فعلی هنوز v4 را solve نمی‌کند؛ برای exact solver، recovery باید بعداً با formulation سازگار با joint model وارد شود.

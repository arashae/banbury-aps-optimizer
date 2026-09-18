# پیگیری رفع ممیزی مدل و Solver — ۱۸ سپتامبر ۲۰۲۶

این سند پیوست گزارش [ممیزی مدل و Solver](AUDIT_MODEL_SOLVER_2026_09_18_FA.md) است. کد بررسی‌شده در گزارش اولیه commit `a043c7221414eb009cb5efc33a53a2191b612161` بود. رفع‌های زیر پس از آن روی `main` انجام شده‌اند.

## رفع‌های انجام‌شده

| یافته | اصلاح | پوشش تست |
|---|---|---|
| A01 — setup بین پنجره‌ها | Heuristic اکنون ترتیب ماشین را در کل زمان برنامه می‌بیند؛ setup میان آخرین کار یک پنجره و اولین کار پنجره بعدی نیز اعمال می‌شود. | `test_heuristic_enforces_setup_across_adjacent_shift_windows` |
| A02 — Freeze ناقص | مشخصات کامل ردیف baseline برای job فریز‌شده نگه داشته می‌شود. تغییر quantity، compound، product، stage، end یا duration یک تعهد را نامعتبر می‌کند. شناسه فریز‌شده‌ای که دیگر تولید نشود خطا است. | `test_freeze_rejects_changed_lot_identity_and_unknown_job` |
| A03 — Validator ناکامل | Validator حالا compound، product، stage، quantity و duplicate job_id ردیف خروجی را کنترل می‌کند و مشخصات frozen job را تطبیق می‌دهد. | `test_validator_rejects_tampered_output_row_fields` |
| A04 — hard due ناقص | MILP برای هر job حاضر قید شرطی `end + aging <= due` دارد؛ ماشین کندتر دیگر نمی‌تواند موعد سخت را نقض کند. Validator نیز موعد سخت را مستقل کنترل می‌کند. | `test_exact_hard_due_rejects_late_machine_assignment` |
| مرز API | `solve_auto` پس از حل Validator را اجرا می‌کند. خروجی نامعتبر با `success=False` و `VALIDATION_FAILED` برگردانده می‌شود. | چهار تست بالا و تست‌های قبلی |

## شواهد اجرا

پس از اعمال اصلاحات:

```text
33 passed
scenario_small.yaml: OPTIMAL, objective=108603, gap=0, validation=true
scenario_stress.yaml: HEURISTIC_LOCAL_IMPROVED, objective=215981, validation=true
```

این نتایج یک اجرای محلی‌اند. نشان می‌دهند ایرادهای بازتولیدشده در ممیزی دیگر از مسیرهای آزموده‌شده عبور نمی‌کنند؛ تضمین آماری زمان اجرا، اعتبار داده‌های کارخانه یا بهینگی global برای heuristic نیستند.

## وضعیت یافته‌های قبلی

A01 تا A04 در کد و تست بسته شده‌اند. موارد زیر همچنان محدودیت یا کار توسعه‌اند:

- Local Search و Pair Swap هنوز حرکت‌های داخلی را با score weighted قدیمی رتبه می‌دهند و فقط در سطح نهایی با hierarchical gate کنترل می‌شوند.
- neighborhoodهای فعلی کار unscheduled را دوباره وارد نمی‌کنند؛ بهبود shortage به construction/restart متکی است.
- زمان گزارش‌شده در hierarchical، هنوز زمان end-to-end همه candidateها نیست و deadline سراسری pipeline ندارد.
- MILP v4 برای objective weighted قدیمی Exact است؛ hierarchical_v2 هنوز MILP lexicographic exact ندارد.
- محدودیت‌های مدل کارخانه شامل BOM/material واقعی، ظرفیت توزین و aging، QC، expiry، WIP زنده و route-aware coverage هستند.

این موارد برای ادامه توسعه ثبت شده‌اند، اما مانع از بستن باگ‌های correctness بالا نیستند.

## معیار انتشار بعدی

پیش از استفاده عملی:

1. اجرای CI روی runner قابل‌اعتماد و ثبت نتیجه.
2. اجرای regression suite شامل این 33 تست.
3. تست داده واقعی و replay/shadow plan.
4. پیگیری محدودیت‌های باقیمانده با issue و مالک مشخص.


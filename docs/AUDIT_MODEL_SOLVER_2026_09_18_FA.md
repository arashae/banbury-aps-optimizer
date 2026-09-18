# ممیزی صحت مدل و روش حل — ۱۸ سپتامبر ۲۰۲۶

## وضعیت و دامنه

- نسخه بررسی‌شده: `a043c7221414eb009cb5efc33a53a2191b612161` از `main`.
- این سند **گزارش ممیزی است، نه اعلام رفع ایراد یا تأیید آماده‌بودن برای تولید**.
- در این ممیزی کد Solver تغییر نکرد؛ مثال‌های نقض به‌صورت اجرای تشخیصی اجرا شدند و هنوز regression test دائمی نیستند.
- بررسی شامل هسته تولید job، مسیر Exact، heuristic، انتخاب hierarchical، جست‌وجوی محلی، freeze و Validator بود؛ این بررسی اثبات جامع ریاضی یا اعتبارسنجی واقعی کارخانه نیست.
- وضعیت GitHub hosted CI در این ممیزی دوباره تشخیص داده نشده است. اجرای محلی زیر مستقل از ادعاهای قبلی درباره runner است.

**حکم:** prototype قابل استفاده برای تصمیم‌یار با بازبینی انسانی؛ استفاده خودکار صنعتی تا رفع یافته‌های صحت و اعتبارسنجی داده‌های واقعی توصیه نمی‌شود. پاس‌شدن تست‌های موجود به معنی نبود باگ نیست.

## ۱. شواهد مثبت و محیط اجرا

محیط: Python 3.12.14، SciPy 1.17.0، NumPy 2.3.5، PyYAML 6.0.3، pytest 9.1.1.

فرمان اجرا از ریشه snapshot:

```bash
python -m pytest -q
```

هر ۲۹ تست موجود پاس شد. این نتیجه مربوط به snapshot و محیط بالا است، نه تضمین همه نسخه‌ها و محیط‌ها.

| بررسی | وضعیت | تابع هدف | Gap | اعتبارسنج | زمان واقعی تقریبی |
|---|---|---:|---:|---|---:|
| scenario_small.yaml | OPTIMAL | 108603 | 0 | معتبر | 0.42 ثانیه |
| scenario_stress.yaml | HEURISTIC_LOCAL_IMPROVED | 215981 | ناموجود | معتبر | 5.73 ثانیه |

این دو عدد objective مربوط به benchmark قدیمی weighted هستند، نه اثبات بهینگی hierarchical. زمان‌ها مشاهده یک اجرای محلی‌اند؛ SLA یا benchmark آماری نیستند. کل suite چهل‌ودوروزه در این ممیزی دوباره اجرا نشد.

## ۲. فهرست یافته‌ها

P1: مانع اتکای صنعتی به صحت خروجی یا تعهدات برنامه. P2: محدودیت روش، گزارش‌دهی یا تضمین عملکرد.

| شناسه | شدت | یافته | نوع شاهد | وضعیت |
|---|---|---|---|---|
| A01 | P1 | حذف setup بین پنجره‌های زمانی در heuristic | مثال نقض اجراشده | باز |
| A02 | P1 | Freeze مقدار و مدت کار را حفظ نمی‌کند؛ شناسه ناپدیدشده فقط warning است | مثال نقض اجراشده | باز |
| A03 | P1 | Validator ناسازگاری مقدار/کامپاند ردیف خروجی را نمی‌گیرد | مثال نقض اجراشده | باز |
| A04 | P1 | hard_due_dates در Exact برای ماشین‌های ناهمگن الزام کامل نیست | مثال نقض اجراشده | باز |
| A05 | P2 | Local Search و Pair Swap درونی هنوز weighted هستند | خواندن کد | باز |
| A06 | P2 | جست‌وجوی محلی کارهای حذف‌شده را دوباره وارد نمی‌کند | خواندن کد | محدودیت |
| A07 | P2 | زمان hierarchical کمتر از کل اجرا گزارش می‌شود؛ deadline سراسری وجود ندارد | اجرا + خواندن کد | باز |

## ۳. A01 — Setup بین پنجره‌ها

محل: [heuristic.py](../banbury_aps/heuristic.py)، توابع `_rows_in_shift` و `_find_insertion_slot`؛ همچنین [optimizer.py](../optimizer.py).

سازنده برای جایگذاری، همسایه‌ها را در همان پنجره جست‌وجو می‌کند. آخرین کار پنجره قبل یا اولین کار پنجره بعد ممکن است از کنترل setup حذف شود.

مثال اجراشده روی Mixer B:

- پنجره‌ها: [0,1000] و [1000,3000].
- GHSUW یک بچ، frozen از 868 تا 1000.
- GHTUW یک بچ، release برابر 1000.
- setup لازم 120 ثانیه.
- برنامه خروجی GHTUW را از 1000 تا 1158 گذاشت؛ شروع درست باید حداقل 1120 باشد.
- `solve_auto(...)` با engine=heuristic: `success=True`.
- فراخوانی جداگانه Validator: `valid=False` و خطای `machine_sequence_setup`.

CLI پس از حل Validator را فراخوانی و success را false می‌کند؛ API به‌تنهایی چنین گیتی ندارد. پس این یافته به معنی عبور بی‌صدای همان نمونه از CLI نیست.

**معیار پذیرش اصلاح:**

- کنترل همسایه زمانی واقعی ماشین، مستقل از تقسیم calendar به پنجره.
- آزمون پنجره‌های چسبیده، فاصله کوتاه و downtime-split.
- عدم انتخاب incumbent نامعتبر در رتبه‌بندی hierarchical؛ success جای validator را نگیرد.
- تعریف روشن اینکه setup در downtime/تعطیلی قابل انجام است یا فقط در زمان دسترس‌پذیری؛ این یک تصمیم کارخانه‌ای جداست.

## ۴. A02 — Freeze ناقص

محل: [preprocess.py](../banbury_aps/preprocess.py)، `frozen_job_specs`؛ [core.py](../banbury_aps/core.py)، تولید مجدد lot؛ [validation.py](../banbury_aps/validation.py).

مثال:

1. یک کار GHSUW با 10 بچ تولید شد: شروع 0، پایان 1320.
2. همان خروجی baseline شد و freeze_until_sec=2000 تنظیم شد.
3. direct requirement از 10 به 1 تغییر کرد.
4. شناسه همان L1 باقی ماند، اما خروجی جدید 1 بچ از 0 تا 132 داشت.
5. Validator خروجی جدید را معتبر اعلام کرد.

همچنین یک fixed job با شناسه‌ای که اصلاً تولید نشده بود، فقط warning داد و نتیجه موفق/معتبر ماند.

**اثر:** حفظ machine و start به‌تنهایی حفظ تعهد کارخانه نیست. تغییر demand، inventory یا lot splitting می‌تواند هویت عملیاتی کار را عوض کند.

**معیار پذیرش اصلاح:**

- هویت پایدار و snapshot مشخصات frozen job: compound، quantity، ماشین، شروع، مدت/پایان و وضعیت اجرا.
- حذف/تغییر کار متعهدشده نباید بی‌صدا پذیرفته شود؛ توقف یا فرآیند reconciliation صریح لازم است.
- تست تغییر تقاضا، موجودی و تقسیم lot پس از freeze.
- semantics واقعی in-progress/WIP جدا از بازتولید کل job از تقاضای جدید تعریف شود.

## ۵. A03 — Validator ردیف تحویلی را کامل کنترل نمی‌کند

محل: [validation.py](../banbury_aps/validation.py).

روی برنامه معتبر، در یک ردیف `qty_batches=99999` و `compound="WRONG"` قرار داده شد. زمان‌ها و job_id دست‌نخورده ماندند. Validator همچنان `valid=True` داد.

علت: مدت و حسابداری بچ از job بازتولیدشده محاسبه می‌شوند، اما تطابق quantity و compound ردیف تحویلی با آن job کنترل نمی‌شود. همچنین قواعد تولید job و برخی helperها بین solver و validator مشترک‌اند؛ این validator مستقل از منطق search است، نه یک مدل مرجع کاملاً مستقل از همه قواعد.

**معیار پذیرش اصلاح:**

- تطبیق مشخصات ردیف خروجی با job مرجع، شامل مقدار، کامپاند، محصول و مرحله.
- کنترل یکتایی شناسه‌ها، مقادیر متناهی و سازگاری duration/end/start و ready-after-aging.
- حسابداری خروجی واقعی، نه صرفاً مقادیر مرجع.
- آزمون mutation: تغییر عمدی هر فیلد باید خطای مشخص ایجاد کند.
- oracleهای کوچک مستقل برای material balance، aging و freeze، جهت کاهش خطای مشترک solver/validator.

## ۶. A04 — موعد سخت در MILP کامل اعمال نمی‌شود

محل: [time_bounds.py](../banbury_aps/time_bounds.py)، `propagate_precedence_bounds` و [milp_v4.py](../banbury_aps/milp_v4.py).

مثال پارامتریک آزمایشی، نه ادعای زمان واقعی کارخانه:

- یک بچ GHSUW روی A یا B مجاز است.
- زمان A=100 و B=200 ثانیه؛ aging=0.
- A فقط از 1000 در دسترس است؛ B از 0.
- due=150؛ `hard_due_dates=True`؛ کار اجباری.
- جواب: B از 0 تا 200، tardiness=50، وضعیت OPTIMAL و Validator معتبر.

مدل صحیح با موعد واقعاً سخت برای این نمونه باید infeasible باشد.

علت: کران شروع با minimum duration ساخته می‌شود؛ این کران برای ماشین کندتر تضمین پایان قبل از موعد نمی‌دهد. قید پایان مبتنی بر ماشین انتخاب‌شده لازم است. این خطا مربوط به گزینه hard due است؛ tardiness در حالت soft due مجاز است.

**معیار پذیرش اصلاح:**

- قید شرطی `end + age <= due` برای job حاضر؛ نه فقط pruning بر مبنای کمترین مدت.
- Validator موعد سخت را مستقل کنترل کند.
- رفتار یکسان در تمام engineهای پشتیبان، یا رد صریح گزینه unsupported.
- تست mandatory/optional و سرعت‌های متفاوت ماشین.

## ۷. A05 و A06 — محدودیت جست‌وجو

محل: [local_search.py](../banbury_aps/local_search.py)، [swap_search.py](../banbury_aps/swap_search.py)، [optimizer.py](../optimizer.py).

### تابع هدف

restartها در لایه بیرونی با tuple سلسله‌مراتبی انتخاب می‌شوند. اما حرکت‌های Local Search و Pair Swap با score weighted قدیمی انتخاب می‌شوند؛ فقط نتیجه نهایی هر مرحله با کلید hierarchical پذیرفته یا رد می‌شود.

بنابراین ادعای «هر حرکت با objective سلسله‌مراتبی ارزیابی می‌شود» دقیق نیست. گیت نهایی از پذیرش خروجی با tuple بدتر جلوگیری می‌کند، ولی امکان از دست رفتن حرکت مفید یا رد کل مسیری که حرکت مفید داشته باقی است.

### انتخاب مجموعه کارها

`scheduled_ids` و `base.unscheduled` در این neighborhood ثابت‌اند. این مراحل ترتیب/assignment کارهای منتخب را بهتر می‌کنند؛ خودشان insertion کار حذف‌شده یا exchange مجموعه منتخب و حذف‌شده ندارند. بهبود shortage عمدتاً به construction و restartها وابسته است.

**معیار پذیرش توسعه:**

- evaluator مشترک objective در رتبه‌بندی restart و هر حرکت search.
- neighborhood بازگرداندن کار حذف‌شده با closure پیش‌نیازها و حسابداری مواد.
- تستی که بهبود shortage به تغییر مجموعه کارها نیاز دارد.
- مقایسه با exact فقط روی objective و feasible set یکسان؛ MILP v4 oracle دقیق hierarchical نیست.

## ۸. A07 — زمان و بودجه حل

در اجرای stress با hierarchical، چهار candidate و local/pair-swap خاموش:

- wall time تقریباً 0.0613 ثانیه.
- `solve_seconds` تقریباً 0.0137 ثانیه.

زمان کل همه candidateها در مقدار نتیجه منتخب تجمیع نشده است. همچنین `solver_time_limit_sec` در MILP به solver ارسال می‌شود، اما deadline کل pipeline hierarchical نیست.

**معیار پذیرش اصلاح:**

- زمان end-to-end و زمان هر مرحله جدا گزارش شوند.
- deadline مشترک با ساعت monotonic، بودجه باقیمانده و نگهداری best validated incumbent.
- خروجی صریح در timeout بدون جواب معتبر.
- ارزیابی p50/p95/max زمان روی بارهای مختلف؛ دو benchmark سریع تضمین همیشگی «زیر چند دقیقه» نیستند.

## ۹. بازتولید حداقلی مثال‌های نقض

کد زیر را از ریشه snapshot بررسی‌شده اجرا کنید. فقط داده‌ها را در حافظه تغییر می‌دهد؛ فایل پروژه را تغییر نمی‌دهد. چاپ رفتار معیوب، پاس‌شدن correctness test نیست. پس از اصلاح باید assertهای regression خلاف این رفتار را الزام کنند.

```python
from copy import deepcopy
import optimizer as o
from banbury_aps.core import machine_duration

p = o.load_yaml("plant.yaml")
s = {
    "horizon_sec": 3000, "default_due_sec": 3000,
    "allow_unmet": True, "engine": "heuristic", "heuristic_restarts": 1,
    "shifts": {"A": [], "B": [
        {"start_sec": 0, "end_sec": 1000},
        {"start_sec": 1000, "end_sec": 3000}], "C": []},
    "demand_by_product": {},
    "direct_requirements": {"GHSUW": 1, "GHTUW": 1},
    "fixed_jobs": {},
}
jobs, *_ = o.generate_jobs(p, s)
s["fixed_jobs"] = {
    jobs[0].id: {"machine": "B",
                 "start_sec": 1000 - machine_duration(jobs[0], "B", p)}
}
s["release_by_compound_sec"] = {"GHTUW": 1000}
r = o.solve_auto(p, s)
print("A01", r.success, o.validate_result(r, p, s))

clean = deepcopy(s)
clean["shifts"]["B"] = [{"start_sec": 0, "end_sec": 3000}]
clean["fixed_jobs"] = {}
clean["release_by_compound_sec"] = {}
r = o.solve_auto(p, clean)
bad = deepcopy(r)
bad.schedule[0]["qty_batches"] = 99999
bad.schedule[0]["compound"] = "WRONG"
print("A03", o.validate_result(bad, p, clean))

unknown = deepcopy(clean)
unknown["fixed_jobs"] = {
    "DOES_NOT_EXIST": {"machine": "B", "start_sec": 0}
}
r = o.solve_auto(p, unknown)
print("A02 unknown", r.success, o.validate_result(r, p, unknown))

frozen = deepcopy(clean)
frozen["direct_requirements"] = {"GHSUW": 10}
base = o.solve_auto(p, frozen)
frozen["baseline_schedule"] = deepcopy(base.schedule)
frozen["freeze_until_sec"] = 2000
frozen["direct_requirements"]["GHSUW"] = 1
r = o.solve_auto(p, frozen)
print("A02 quantity", base.schedule, r.schedule,
      o.validate_result(r, p, frozen))

p2 = deepcopy(p)
p2["compounds"]["GHSUW"]["mix_sec"] = {"A": 100, "B": 200}
p2["compounds"]["GHSUW"]["age_after_sec"] = 0
p2["rules"].setdefault("eligibility_overrides", {})["GHSUW"] = ["A", "B"]
hard = {
    "horizon_sec": 2000, "default_due_sec": 150, "direct_due_sec": 150,
    "allow_unmet": False, "engine": "milp",
    "objective_mode": "legacy_weighted", "hard_due_dates": True,
    "shifts": {
        "A": [{"start_sec": 1000, "end_sec": 1500}],
        "B": [{"start_sec": 0, "end_sec": 1000}], "C": []},
    "demand_by_product": {}, "direct_requirements": {"GHSUW": 1},
}
r = o.solve_auto(p2, hard)
print("A04", r.status, r.schedule, o.validate_result(r, p2, hard))
```

## ۱۰. کامل‌بودن مدل و سیاست کسب‌وکار

این موارد لزوماً باگ نیستند، اما مرز ادعای مدل را تعیین می‌کنند:

- lot sizing و تخصیص موجودی مشترک پیش‌پردازش‌اند، نه تصمیم‌های jointly optimized.
- بهینگی Exact مربوط به jobهای تولیدشده و objective weighted همان instance است.
- تقاضای روزانه و افزایش ظرفیت شیفت دو مفهوم جدا هستند.
- fairness پس از مجموع کمبود، فقط میان جواب‌های برابر در اهداف بالاتر اثر دارد؛ تضمین توازن کلی به هر قیمت نیست.
- حداقل‌سازی نسبت کمبود معادل حداقل‌سازی starvation ماشین پایین‌دست نیست؛ برای دومی feed مصرف و زمان‌بندی پایین‌دست لازم است.
- raw-material BOM و مصرف موجودی زمانی، ظرفیت توزین، پالت/فضای Aging، QC، expiry، WIP زنده و route-aware surplus کامل نیستند.
- rework cap بر پایه ورودی برنامه/موجودی محاسبه می‌شود؛ تفسیر آن نسبت به تولید واقعاً تحقق‌یافته باید با کارخانه تأیید شود.
- داده‌های provisional و fallbackهای ثبت‌شده در DATA_ISSUES همچنان نیازمند تأییدند.

## ۱۱. ترتیب اصلاح و گیت انتشار

1. **صحت:** A01 تا A04 + regression tests مثال نقض.
2. **روش حل:** objective یکسان در search، neighborhood خدمت‌رسانی و deadline/reporting.
3. **اعتبارسنجی:** همه تست‌های قبلی و جدید، suite مصنوعی current-version، شرایط مرزی و disruption/replanning.
4. **Exact hierarchical:** پیاده‌سازی مرحله‌ای با ثبت bound/gap/status هر مرحله؛ incumbent اثبات‌نشده را optimum قطعی مرحله قبل معرفی نکنید.
5. **کارخانه:** تأیید P0 داده‌ها، replay تاریخی و shadow operation قبل از اجرای خودکار.

برای بستن هر یافته ثبت شود: commit اصلاح، نام تست، نتیجه اجرای آن، اثر بر benchmark و نسخه مستندات. این گزارش baseline تاریخی باقی بماند؛ وضعیت رفع در پیوست با شواهد به‌روز شود.

این سند ادعای قبلی «تنها گیت باقی‌مانده اجرای ۲۹ تست است» را تصحیح می‌کند: تست‌ها پاس شدند، اما شکاف‌های correctness فوق همچنان باز هستند.

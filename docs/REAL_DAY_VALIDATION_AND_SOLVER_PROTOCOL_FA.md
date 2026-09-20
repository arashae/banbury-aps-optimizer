# پروتکل اعتبارسنجی یک‌روز واقعی و مقایسهٔ حل‌کننده‌ها

## 1. نتیجهٔ قابل دفاع در وضعیت فعلی

سامانهٔ Banbury APS در حالت عملیاتی `hierarchical_v2` برای ساختن سریع یک برنامهٔ معتبر طراحی شده است، اما در حال حاضر **اثبات بهینگی سراسری برای این objective عملیاتی ندارد**. مسیر عملیاتی از gap insertion، چند شروع مستقل، جست‌وجوی محلی و pair-swap استفاده می‌کند و هر جواب را با validator مستقل کنترل می‌کند.

در مقابل، MILP v4 با HiGHS تنها برای تابع هدف تاریخی `legacy_weighted` یک مدل exact است. بنابراین واژهٔ `OPTIMAL` فقط هنگامی معتبر است که HiGHS همان مدل legacy را تا اثبات بهینگی حل کرده باشد؛ این واژه نباید برای `hierarchical_v2` به کار رود.

شواهد توسعه‌ای موجود عبارت‌اند از: نمونهٔ کوچک 14 job / 238 batch با status `OPTIMAL`، و سناریوی stress سه‌روزه 52 job / 1,739 batch که heuristic آن را با zero unscheduled، zero tardiness و zero validator error در حدود چند ثانیه حل کرده است. این‌ها **شواهد توسعه‌ای و synthetic هستند، نه ادعای عملکرد کارخانه یا SLA تولید**.

## 2. هدف آزمون واقعی یک‌روزه

برای یک روز برنامه‌ریزی واقعی باید چهار پرسش جداگانه پاسخ داده شود:

1. آیا ورودی روز از نظر فنی و ظرفیت، قابل برنامه‌ریزی است؟
2. آیا مسیر عملیاتی در زمان موردنیاز، اولین برنامهٔ معتبر (feasible) را پیدا می‌کند؟
3. کیفیت برنامه نسبت به برنامهٔ دستی یا baseline چیست؟
4. اگر نمونه کوچک بود، فاصلهٔ جواب عملیاتی با optimum مدل legacy چقدر است؟

«feasible» در این پروتکل یعنی تمام کارهای mandatory در چارچوب تقویم، eligibility، precedence/aging، release-time، setup، downtime و freeze constraints قرار گرفته‌اند و validator خطایی گزارش نکرده است. feasible بودن به‌تنهایی به معنی تحویل کامل همهٔ demand اختیاری نیست؛ shortage نهایی باید جداگانه گزارش شود.

## 3. ورودی لازم برای یک روز واقعی

فایل ورودی باید snapshot زمان‌دارِ یک روز باشد و حداقل موارد زیر را داشته باشد:

| ورودی | منبع/معنا | کنترل لازم |
|---|---|---|
| Demand و due time هر محصول | سیستم سفارش/برنامه‌ریزی | time zone و cut-off روز مشخص باشد |
| usable inventory | انبار/QC | Hold، rejected، unaged، reserved و expired وارد نشوند |
| WIP ابتدای روز | تولید/انبار | compound، quantity، ready-after-age و محل نگهداری ثبت شود |
| مواد و weighing release | مواد/آماده‌سازی | فقط material واقعاً آماده release شود |
| تقویم A/B/C و downtime | تولید/نت | توقف‌های برنامه‌ریزی‌شده و رخ‌داده جدا باشند |
| baseline و freeze horizon | برنامه‌ریز | کار شروع‌شده یا commit‌شده جابه‌جا نشود |
| مسیر، زمان و eligibility | Plant master | نسخهٔ مورد تأیید روز آزمون ثبت شود |

### نکتهٔ حیاتی دربارهٔ افق یک‌روزه

با وجود aging (مثلاً 8 ساعت)، مواد upstream که در ابتدای روز تولید می‌شوند لزوماً همان روز به Final قابل تبدیل نیستند. پس آزمون یک‌روزه باید WIP و موجودیِ usableِ ابتدای روز را داشته باشد؛ در غیر این صورت عدم امکان تحویل Final ممکن است نتیجهٔ فیزیک فرایند باشد، نه شکست حل‌کننده.

## 4. طراحی اجرای مقایسه

هر profile دقیقاً روی یک snapshot ثابت اجرا شود. زمان گزارش‌شده باید preprocessing، solve و validation را مشخص کند.

| Profile | هدف | engine / objective | budget پیشنهادی | ادعای مجاز |
|---|---|---|---:|---|
| O1 | اولین برنامهٔ عملیاتی | `auto` / `hierarchical_v2` | 30 s | feasible و KPI عملیاتی، نه optimum |
| O2 | کیفیت بیشتر | `hybrid` / `hierarchical_v2` با candidate/local search/pair-swap | 60 s | feasible و بهبود lexicographic نسبت به O1، اگر رخ دهد |
| E1 | comparator دقیق | `milp` / `legacy_weighted` | 120 s | فقط در صورت status `OPTIMAL`، optimum legacy؛ در غیر این صورت incumbent و MIP gap |

E1 فقط در صورتی اجرا شود که تعداد job و sequencing arcها زیر آستانهٔ complexity باشد. اگر بزرگ باشد، نباید MILP را با ادعای زمان منطقی یا optimality اجرا/گزارش کرد. همچنین scalar objective آن با policy key عملیاتی قابل رتبه‌بندی مستقیم نیست.

## 5. دستور اجرای پیشنهادی

```bash
# Profile O1: برنامهٔ سریع عملیاتی
python optimizer.py --plant plant.yaml --scenario real_day.yaml \
  --out outputs/real-day/o1 --time-limit 30

# Profile O2: همان snapshot با زمان بودجهٔ بیشتر
python optimizer.py --plant plant.yaml --scenario real_day_deeper.yaml \
  --out outputs/real-day/o2 --time-limit 60

# Profile E1: فقط comparator مدل legacy روی همان snapshotِ سازگار
python optimizer.py --plant plant.yaml --scenario real_day_legacy_exact.yaml \
  --out outputs/real-day/e1 --time-limit 120 --mip-gap 0.02
```

سه scenario باید فقط در controlهای engine/objective/budget تفاوت داشته باشند. دادهٔ تقاضا، inventory، WIP، downtime، baseline و freeze باید یکسان باقی بماند. برای reproducibility، commit SHA، نسخهٔ Python/dependency، سخت‌افزار، seed، restart count و تنظیمات local search ثبت شوند.

## 6. معیار پذیرش و گزارش

نتیجهٔ یک روز واقعی فقط وقتی «قابل استفاده برای shadow planning» است که تمام شروط زیر برقرار باشد:

| معیار | شرط پذیرش |
|---|---|
| اعتبار مدل | `validation.valid = true` و `error_count = 0` |
| کارهای mandatory | zero mandatory unscheduled batches |
| Frozen work | 100% حفظ machine و start برای کارهای freeze شده |
| تقویم | zero overlap با downtime و zero machine overlap |
| سرعت O1 | first valid feasible plan در budget توافق‌شده (پیشنهاد اولیه: 30 ثانیه) |
| کیفیت خدمت | final shortage و max normalized shortage به تفکیک محصول گزارش شوند |
| پایداری replan | تغییر machine و start نسبت به baseline گزارش شود |
| تصمیم انسانی | تفاوت با برنامهٔ دستی و دلیل override ثبت شود |

در گزارش، O2 تنها زمانی «بهتر» است که lexicographic key آن از O1 بدتر نباشد؛ بهبود setup یا makespan نمی‌تواند shortage، fairness یا tardiness بدتر را جبران کند.

## 7. قالب گزارش هر اجرای روزانه

| فیلد | مقدار ثبت‌شده |
|---|---|
| تاریخ و snapshot identifier |  |
| commit SHA و version inputs |  |
| ماشین/OS، Python و dependency versions |  |
| profile، engine، objective، seed و budget |  |
| job / batch count و complexity estimate |  |
| solve seconds و زمان کل preprocessing + validation |  |
| status، success و validator errors |  |
| Final shortage و max normalized shortage |  |
| tardiness، shift tier، setup و makespan |  |
| frozen-job preservation و baseline deviation |  |
| E1 status / MIP gap (اگر اجرا شد) |  |
| تصمیم برنامه‌ریز و override reason |  |

## 8. زبان ادعا پس از آزمون

- اگر O1 معتبر و در بودجه باشد: «مدل برای این snapshot واقعی، در X ثانیه برنامهٔ معتبر پیدا کرد.»
- اگر E1 `OPTIMAL` باشد: «مدل legacy-weighted برای این snapshot، optimality را اثبات کرد.»
- اگر E1 time-limit بخورد: «بهترین incumbent با MIP gap گزارش‌شده به دست آمد»؛ نه «جواب بهینه».
- اگر O2 بهتر باشد: «بر اساس lexicographic policy عملیاتی بهتر شد»؛ نه مقایسهٔ scalar legacy.
- تا پیش از replay حداقل 4 تا 8 هفتهٔ واقعی: هیچ ادعای SLA کارخانه، صرفه‌جویی، یا robustness عمومی مطرح نشود.

## 9. گام بعدی و وضعیت فعلی

این پروتکل و benchmarkهای repository برای اجرای آزمون آماده‌اند، اما snapshot واقعی یک روز هنوز در repository وجود ندارد. پس نتیجهٔ واقعی هنوز ثبت نشده و باید پس از دریافت داده، به همراه خروجی‌های `summary.json`، `validation.json`، `schedule.csv` و تصمیم برنامه‌ریز به این سند افزوده شود.


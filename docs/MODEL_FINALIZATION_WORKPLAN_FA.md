# برنامه نهایی سازی مدل Banbury APS

> وضعیت: برنامه اجرایی PR #28. این سند کارهای لازم برای تبدیل قرارداد فعلی به مدل قابل تأیید، قابل اجرا و قابل استفاده در کارخانه را ثبت می‌کند. هر مورد یا خروجی مشخص دارد یا صریحاً به تصمیم/داده کارخانه وابسته است.

## 1. مبنای فعلی

مدل اجرایی exact-v6 برای `objective_mode: hierarchical_v4` و `engine: exact_v6` اکنون موارد زیر را پوشش می‌دهد:

- مقدار، فعال سازی، انتساب و زمان بندی مشترک `Q[r,k,m]`;
- ظرفیت پیوسته، توقف ماشین، setup توالی و انتخاب tier تمدید شیفت؛
- جریان ماده، provenance، aging و تخصیص درون مدل موجودی Final مشترک؛
- کمبود در افق خدمت، انصاف، recovery در checkpoint، utility، tardiness و پایداری replan؛
- baseline/fixed-slot برای ردیف های route.

این به معنی تکمیل کل دامنه کارخانه نیست. مرز دقیق در `MODEL_V6_FORMULATION_FA.md` مرجع است.

## 2. کارهای فوری در مخزن

| ID | کار | خروجی قابل بررسی | وضعیت |
| --- | --- | --- | --- |
| ENG-01 | یکپارچه سازی مرجع مستندات | این سند، index و مدل v6 بدون ادعای متناقض | در حال انجام |
| ENG-02 | اجرای full regression روی commit PR | دستور، محیط، commit و نتیجه همه تست ها | منتظر runner معتبر |
| ENG-03 | تکمیل validator مستقل exact-v6 | audit جداگانه برای flow، readiness، service و fixed rows | باز |
| ENG-04 | مجموعه مثال دستی کوچک | ورودی و جواب قابل محاسبه برای route، shared stock، late delivery و replan | باز |
| ENG-05 | benchmark واقعی v6 | زمان اولین جواب، اثبات، RAM و gap روی سخت افزار هدف | باز |
| ENG-06 | replay تاریخی | مقایسه برنامه، اجرا و KPI برای روزهای عادی و اختلال | نیازمند داده |
| ENG-07 | همسان سازی اسناد release | README، docs index، configuration و changelog با یک claim واحد | باز |

## 3. تصمیم های لازم پیش از freeze مدل

| ID | تصمیم | پاسخ لازم | اثر مستقیم در محدودیت |
| --- | --- | --- | --- |
| PLT-01 | افق برنامه ریزی | مقدار `H_plan` و سیاست carry-over بعد از آن | schedule، recovery و WIP |
| PLT-02 | آماده شدن upstream | مصرف فقط پس از پایان lot یا مصرف batch/sub-lot حین تولید | flow و precedence |
| PLT-03 | مبنای aging | پایان batch، پایان priority یا عبور QC | readiness و service |
| PLT-04 | route و conversion | `a_uv`، واحد، ضایعات و rounding برای تمام یال ها | material conservation |
| PLT-05 | setup/cleaning | ماتریس واقعی previous/next/mixer و قواعد class/stage | sequence feasibility |
| PLT-06 | shift mode | زمان، ظرفیت، هزینه و اختیار normal/overlap/cooperation | calendar و extension |
| PLT-07 | direct/rework service | موعد، readiness و نحوه shortage/recovery آن ها | service contract v6 |
| PLT-08 | replan WIP | qty_done، qty_remaining، remaining_time، QC/age و provenance | fixed/running state |
| PLT-09 | منابع جانبی | آیا weighing، QC، pallet، operator یا material ظرفیت محدود هستند | resource constraints |
| PLT-10 | objective policy | ترتیب نهایی fairness، recovery و utility و وزن/قواعد کسب و کار | lexicographic stages |

هر تصمیم باید منبع، مسئول تأیید، تاریخ و مثال داده واقعی داشته باشد. تا پیش از تأیید، مدل باید آن مورد را fail-fast یا با برچسب فرض موقت نگه دارد.

## 4. ترتیب اجرای محدودیت ها

1. تثبیت داده route، conversion، setup و calendar.
2. بستن C1 تا C16 در `MODEL_CONSTRAINTS_DRAFT_2026_09_25_FA.md` با داده واقعی و مثال دستی.
3. تعیین PLT-02 و PLT-03؛ سپس تکمیل flow/predecessence برای partial consumption یا تثبیت سیاست conservative.
4. تعیین PLT-07 و واردکردن Direct/Rework در service/checkpoint/recovery.
5. تعیین PLT-08 و افزودن running WIP به replan.
6. تعیین PLT-06 و مدل سازی mode انتخابی شیفت، در صورت واگذاری این تصمیم به APS.
7. گسترش validator، تست ها و benchmark.
8. historical replay و shadow planning پیش از استفاده عملیاتی.

## 5. معیار freeze

مدل تنها زمانی freeze می شود که:

- تمام تصمیم های PLT-01 تا PLT-10 یا به rule داده شده تبدیل شده باشند یا رسماً خارج از scope نسخه باشند؛
- قید، validator، تست و مستند هر rule با هم وجود داشته باشند؛
- CI معتبر full suite را روی commit مشخص اجرا کرده باشد؛
- مثال های دستی و replay تاریخی با نتیجه قابل قبول ثبت شده باشند؛
- صاحبان فرایند و برنامه ریز ترتیب objective و داده های کارخانه را تأیید کرده باشند.

## 6. مرز دقیق فعلی

exact-v6 برای checkpoint formulation و مراحل lexicographic ثبت شده exact است. معیار recovery پیوسته event-time، Direct/Rework، مصرف جزئی درون priority و running WIP کامل هنوز جزء claim exact نیستند. این مرز باید در هر گزارش و benchmark حفظ شود.

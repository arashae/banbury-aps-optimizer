# ابهام‌های داده و تصمیم‌های موقت

این فایل فقط مواردی را ثبت می‌کند که باید با کارخانه/تیم پروژه تعیین تکلیف شوند یا هنوز بین source و implementation نیاز به reconcile دارند. هیچ‌کدام نباید بدون تأیید به‌عنوان «حقیقت قطعی» تلقی شوند.

1. **CIKUX/DIKUX روی A:** آخرین PDF سقف 20 batch را نشان می‌دهد ولی یک فایل اکسل/یادداشت 30 را ذکر می‌کند. پیش‌فرض فعلی = 20.
2. **دامنه Master روی B:** سند محدودیت‌ها B را برای Final/CQR/900 و به‌طور مشخص DJKUW/DHSUW بیان می‌کند؛ جدول زمان برای Masterهای بیشتری زمان A/B دارد. پیش‌فرض = تفسیر سخت‌گیرانه، با `b_permissive_master_mode` قابل تغییر.
3. **Line Rework روی C:** AHSUW/AHTUW/ZJKUW/ZJKVW برای C مجاز ذکر شده‌اند ولی زمان واقعی C در جدول موجود نیست. fallback فعلی 180s است و باید با عدد واقعی جایگزین شود.
4. **GJKVW:** مصرف روزانه قطعی در جدول موجود نبود؛ مقدار سناریوی stress صرفاً فرض benchmark است.
5. **ZITVW:** parent/final متناظر مشخص نشده و cap مبتنی بر parent برای آن اعمال نمی‌شود.
6. **قاعده 30% Rework:** متن 30% می‌گوید ولی مثال عددی 20 از 60 (33.3%) است. پیش‌فرض = 0.30.
7. **BHLVX:** ضرایب 1/3، 2/3 و 1/2 به‌صورت مصرف stage per final-equivalent تفسیر شده‌اند و باید تأیید شوند.
8. **زمان بین دو batch:** مقدار تفصیلی معتبر در داده فعلی موجود نیست؛ پیش‌فرض 0 و کاملاً پارامتریک است.
9. **مواد اولیه/توزین/پالت/ایزوله:** داده عملیاتی عددی کافی وجود ندارد. مدل فعلی از release/block abstraction استفاده می‌کند؛ APS material-constrained واقعی به feed معتبر نیاز دارد.
10. **Freeze/Replan:** منطق baseline/freeze پیاده شده، ولی مقدار واقعی freeze و وضعیت WIP/in-progress باید از سیستم/برنامه زنده بیاید.
11. **Setup/Cleaning Matrix کامل:** فقط ruleهای مستندشده پیاده شده‌اند؛ ماتریس کامل recipe-to-recipe باید از تولید گرفته شود.
12. **Calendar واقعی و downtime:** سناریوهای نمونه جای feed واقعی availability/maintenance را نمی‌گیرند.
13. **هزینه 440/460/480 دقیقه:** مستند فقط بیان می‌کند شیفت طولانی‌تر باید هزینه داشته باشد؛ مقدار عددی هزینه تأییدشده داده نشده است. مقادیر template صرفاً relative placeholder هستند.
14. **تعریف Fairness/توازن کمبود:** `hierarchical_v3` فعلاً `max(shortage/demand)` را بعد از کمینه‌کردن total service shortage استفاده می‌کند. باید با Planner بررسی شود که آیا service class، downstream-starvation weight یا معیار دیگری لازم است.
15. **Coverage / Surplus Target:** تولید مازاد route-safe در v3 پیاده شده و قبل از service/fairness قرار نمی‌گیرد، اما target واقعی، واحد پوشش، production cap و utility coefficients هنوز calibration کارخانه می‌خواهند. مقادیر template business value قطعی نیستند.
16. **Demand per Shift:** فعلاً مدل تقاضای روزانه/پایان روز دارد. اگر آینده تقاضای پایان هر Shift لازم باشد، باید quantity/due checkpointهای واقعی دریافت شود.
17. **Heavy / Master-2 scope:** source traceability اولیه rule «پشت‌سرهم نیامدن heavy/semi-heavy روی A» را A-specific ثبت می‌کند. `plant.yaml` نیز alias تاریخی `avoid_consecutive_on_A` دارد. در مقابل، بخش‌هایی از exact v5 و objective audit جدید state «heavy since last Master-2» را روی مسیر هر mixer اعمال می‌کنند. تا Plant Owner صریحاً تأیید نکند این قاعده فقط A است یا همه mixerهای مجاز را شامل می‌شود، scope آن unresolved است و نباید با حدس resolve شود.
18. **تعریف heavy در rule جدید:** configuration جدید heavy و semi-heavy را جدا کرده و فقط heavy را برای Master-2 relief violation به‌کار می‌برد، در حالی که wording تاریخی «heavy/semi-heavy consecutively on A» هر دو گروه را کنار هم آورده است. باید مشخص شود semi-heavy صرفاً classification کمکی است، خودش violation می‌سازد، یا فقط در legacy penalty بوده است.
19. **Final inventory مشترک / Final coefficient:** independent service audit اکنون shared Final stock و coefficient نهایی غیر۱ را به final-equivalent درست حساب می‌کند، اما exact-v5 و heuristic هنوز native parity کامل ندارند. public solve فعلاً این دو edge domain را fail-fast می‌کند تا service objective اشتباه silently optimize نشود. این یک implementation limitation است، نه تأیید اینکه چنین داده‌ای در کارخانه وجود ندارد.
20. **Hard Due روی heuristic:** hard due به‌عنوان feasibility constraint در exact path پشتیبانی می‌شود. heuristic/local-search هنوز due upper bound را در تمام insertion/rebuild moveها native enforce نمی‌کند؛ بنابراین explicit heuristic/hybrid با `hard_due_dates=true` فعلاً رد می‌شود و `auto` exact را انتخاب می‌کند. باید تصمیم گرفته شود این قرارداد exact-only دائمی است یا native heuristic support لازم است.
21. **Hosted CI:** GitHub Actions فعلی چندین بار قبل از اجرای هر step با `steps=[]`/`runner_id=0` fail شده است. قبل از Production Release باید کل Regression Suite روی runner معتبر واقعاً اجرا شود.
22. **Historical/backtest evidence:** synthetic/legacy compatibility نتایج جای historical plant replay را نمی‌گیرند. برای ادعای صنعتی حداقل 4–8 هفته replay/shadow با ورودی‌های واقعی لازم است.

## مواردی که دیگر issue قدیمی محسوب نمی‌شوند

- exact lexicographic v5 اکنون پیاده شده است؛ عبارت قدیمی «exact hierarchical هنوز کار آینده است» دیگر معتبر نیست.
- route-safe surplus production اکنون از همان route generator و upstream precedence/aging استفاده می‌کند؛ عبارت قدیمی «surplus هنوز پیاده نشده» دیگر معتبر نیست. محدودیت فعلی مربوط به calibration و edge-domain service accounting است، نه نبود کل feature.

## قاعده استقرار

تا قبل از resolve شدن P0ها، اجرای trusted regression suite، historical/shadow validation و تأیید scope ruleهای مبهم، خروجی باید به‌عنوان prototype/shadow plan یا decision-support استفاده شود، نه برنامه خودکار بدون تأیید planner.

تمام مقادیر provisional/fallback باید owner، تاریخ تأیید و source داشته باشند.

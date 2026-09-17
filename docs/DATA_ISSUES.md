# ابهام‌های داده و تصمیم‌های موقت

این فایل فقط مواردی را ثبت می‌کند که باید با کارخانه/تیم پروژه تعیین تکلیف شوند. هیچ‌کدام نباید بدون تأیید به‌عنوان «حقیقت قطعی» تلقی شوند.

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
14. **تعریف Fairness/توازن کمبود:** v2.2 فعلاً `max(missing/demand)` را استفاده می‌کند. باید با Planner بررسی شود که آیا downstream-starvation weight، service class یا معیار دیگری بهتر است.
15. **Coverage Target:** بحث پروژه پوشش حدود 2 دوره را مطرح می‌کند، اما target دقیق، واحد زمان، حداقل/حداکثر و utility نهایی باید تأیید شود.
16. **تولید مازاد:** route-aware surplus هنوز پیاده نشده است؛ `coverage_policy.enabled=true` عمداً fail-fast می‌شود تا Final اضافه بدون upstream/aging/material درست تولید نشود.
17. **Demand per Shift:** فعلاً مدل تقاضای روزانه/پایان روز دارد. اگر آینده تقاضای پایان هر Shift لازم باشد، باید quantity/due checkpointهای واقعی دریافت شود.
18. **Objective exact:** MILP v4 هنوز legacy weighted objective را دقیق حل می‌کند. exact lexicographic v5 هنوز کار آینده است؛ بنابراین `OPTIMAL` فعلی نباید به hierarchical_v2 تعمیم داده شود.
19. **Hosted CI:** GitHub Actions فعلی چندین بار قبل از اجرای هر step با `steps=null` fail شده است. قبل از Production Release باید کل Regression Suite روی runner معتبر اجرا شود.

## قاعده استقرار

تا قبل از resolve شدن P0ها و اجرای historical/shadow validation، خروجی باید به‌عنوان prototype/shadow plan یا decision-support استفاده شود، نه برنامه خودکار بدون تأیید planner.

تمام مقادیر provisional/fallback باید owner، تاریخ تأیید و source داشته باشند.
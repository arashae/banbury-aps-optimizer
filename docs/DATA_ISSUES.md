# ابهام‌های داده، policy و تصمیم‌های موقت — current v2.5

این فایل فقط مواردی را نگه می‌دارد که هنوز نیاز به factory/planner sign-off یا داده معتبر دارند. implementation limitationهای حل‌شده نباید اینجا به‌صورت issue باز باقی بمانند.

## Open plant/data issues

1. **CIKUX/DIKUX cap روی A** — آخرین PDF سقف 20 batch را نشان می‌دهد ولی منبع قدیمی‌تر 30 را ذکر می‌کند. پیش‌فرض فعلی 20 است.
2. **دامنه routine Master روی B** — rule source سخت‌گیرانه‌تر از بعضی time-tableهاست. `b_permissive_master_mode` وجود دارد ولی policy نهایی باید تأیید شود.
3. **Line Rework روی C** — برای AHSUW/AHTUW/ZJKUW/ZJKVW eligibility ذکر شده ولی C-specific time کامل نیست. fallback فعلی باید با plant value جایگزین شود.
4. **GJKVW demand** — مقدار واقعی روزانه در source قطعی نبود؛ benchmark values حقیقی کارخانه محسوب نمی‌شوند.
5. **ZITVW parent mapping** — parent/final متناظر برای cap/rework relation مشخص نیست.
6. **قاعده 30% Line Rework** — متن 30% است ولی یک مثال عددی 20/60 = 33.3% نشان می‌دهد. پیش‌فرض نرم‌افزار 0.30 است.
7. **BHLVX coefficients** — تفسیر 1/3، 2/3 و 1/2 به‌عنوان stage consumption per final-equivalent نیاز به تأیید دارد.
8. **Inter-batch gap** — داده تفصیلی معتبر نداریم؛ default فعلی عمدتاً صفر است.
9. **Setup/Cleaning matrix** — فقط ruleهای موجود پیاده شده‌اند؛ recipe-to-recipe matrix کامل plant-confirmed لازم است.
10. **Calendar/downtime feeds** — fixtureها جای feed واقعی availability/maintenance را نمی‌گیرند.
11. **Shift-extension costs** — 440/460/480 tier structure موجود است ولی costهای template فقط relative placeholder هستند.
12. **Fairness definition** — current `max(shortage/demand)` هنوز planner-approved نهایی نیست؛ service class/downstream starvation alternatives باید بررسی شوند.
13. **Surplus/Coverage calibration** — target، cap و marginal utility coefficients provisional هستند.
14. **Demand checkpoints** — current scope daily/end-of-day است؛ اگر shift/customer checkpoints لازم است داده صریح quantity/time نیاز داریم.
15. **Heavy/Master-2 machine scope** — source تاریخی A-specific است ولی implementation جدید broader state دارد. نیاز به plant sign-off.
16. **Semi-heavy semantics** — باید مشخص شود semi-heavy خودش violation می‌سازد یا فقط classification/legacy concept است.
17. **Emergency routing semantics** — علاوه بر enable/disable، اگر quantity/shift/approval limit وجود دارد باید ثبت شود.
18. **Contamination policy** — باید روشن شود metric فقط soft penalty است یا بعضی transitionها hard forbidden هستند.

## Open model/state data requirements

19. **WIP / in-progress state** — baseline/freeze داریم ولی `qty_done`, `qty_remaining`, `remaining_time`, running status و lot provenance باید از production state بیاید.
20. **Material/weighing capacity** — current model release/block abstraction دارد، نه capacity واقعی weighing.
21. **Pallet/bin/aging-floor capacity** — داده عددی و state feed کافی نداریم.
22. **QC state/capacity** — usable inventory باید QC-released باشد، ولی QC transition/resource native نیست.
23. **Operator/skill capacity** — staffing/skill feed معتبر موجود نیست.
24. **Raw-material/BOM inventory** — در current scheduling model explicit balance ندارد.
25. **Inventory expiry/reservation/hold** — فقط usable input باید وارد شود؛ state model کامل هنوز future work است.

## Open solver/production gates

26. **Hard Due heuristic support** — hard due فعلاً exact-only operational contract است. باید تصمیم شود دائمی است یا hard-feasible heuristic/repair لازم است.
27. **Hard runtime SLA** — hybrid budget phase-admission است و hard preemptive deadline نیست.
28. **Trusted regression execution** — GitHub Actions چند بار با `steps=[]` و `runner_id=0` قبل از اجرای pytest fail شده است.
29. **Current runtime/capacity evidence** — current v5/v2.5 commit باید روی hardware ثبت‌شده benchmark شود.
30. **Historical validation** — synthetic/legacy fixtures جای 4–8 هفته real historical replay/shadow planning را نمی‌گیرند.

## Open redesign decisions

31. **Joint lot sizing + scheduling** — min/max adaptive partition فعلی قبل از solve است؛ variable lot size داخل MILP هنوز نهایی/پیاده نشده.
32. **Shared inventory allocation** — deterministic priority/due allocation است؛ joint optimizer نیست.
33. **Service-first inventory under surplus** — باید تضمین شود optional surplus قبل از service همه محصولات scarce shared inventory را مصرف نکند.
34. **Route/material flow conservation** — optional upstream orphan work و semantics مصرف تدریجی بین stageها باید در redesign مشخص شود.
35. **Aging granularity** — aging از پایان priority حساب شود یا batch/sublot-level availability لازم است؟ نیاز به process confirmation.
36. **Persistent lot identity** — تغییر demand/lot policy نباید frozen/running lot identity را مبهم کند.
37. **Continuous capacity + extension pricing** — current extension accounting nominal boundaries را حفظ می‌کند؛ usage-based continuous overtime نیاز به تصمیم مدل دارد.
38. **Objective order** — ترتیب 13 stage current software contract است ولی policy نهایی کارخانه نیست؛ بعد از freeze variables/constraints بازبینی شود.

## Resolved implementation items — دیگر open issue نیستند

- exact staged lexicographic MILP v5 پیاده شده است؛
- route-safe optional surplus generation پیاده شده است؛
- shared positive Final inventory across products در final-equivalent accounting native شده است؛
- non-unit Final-stage coefficients در exact v5، heuristic service-priority و independent policy audit native شده‌اند؛
- touching availability windows بدون priced extension می‌توانند continuous merge شوند؛
- bounded min/max adaptive lot partition پیاده شده است؛
- explicit hierarchical `engine: heuristic` restart selection اکنون policy-native v3 است.

## مرجع جامع

برای backlog کامل model/solver/data/docs و اولویت‌بندی P0/P1/P2:

`docs/MODEL_AND_SOLVER_BACKLOG_2026_09_22_FA.md`

## قاعده استقرار

تا قبل از resolve شدن P0ها، trusted executed regression suite، historical/shadow validation و plant/planner sign-off، خروجی decision-support/shadow plan است و نباید autonomous production release نامیده شود.

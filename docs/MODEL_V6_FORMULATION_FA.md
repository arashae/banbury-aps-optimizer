# صورت‌بندی تثبیت‌شدهٔ مدل اجرایی Banbury APS v6

این سند قرارداد **پیاده‌سازی کنونی** شاخهٔ `model-revision-professor-feedback-2026-09-25` است. پیش‌نویس‌های `MODEL_FOUNDATION_DRAFT_FA.md` و `MODEL_CONSTRAINTS_DRAFT_2026_09_25_FA.md` تاریخچهٔ استدلال و گزینه‌های بررسی‌شده‌اند؛ در تعارض با این سند، کد و آزمون‌های v6 مرجع رفتار اجرایی هستند. «تثبیت‌شده» به معنی حل شدن تصمیم‌های کارخانه در بخش آخر نیست.

## دامنه و واحدها

مدل فقط با `objective_mode: hierarchical_v4` و `engine: exact_v6` فعال می‌شود و مسیر v3/v5 را تغییر نمی‌دهد. زمان بر حسب ثانیه و مقدار بر حسب بچ است. `H_service` موعد تعهد مشتری و `H_plan >= H_service` انتهای ظرفیت/بازیابی است. `horizon_sec` ورودی قدیمی و پیش‌فرض موعد است؛ اعتبارسنجی تقویم v4 از `planning_horizon_sec` استفاده می‌کند. تاریخ سررسید محصول `due_by_product_sec[p]` صرفاً در تأخیر Final اثر دارد.

هویت operation برابر `r=(p,s,c)` است: `s` جایگاه کد در مسیر محصول برای ترتیب پیش‌نیازی است، اما **نوع مرحلهٔ فیزیکی از نگاشت یکتای `plant.compounds[c].type` تعیین می‌شود** و از شمارهٔ جایگاه مسیر حدس زده نمی‌شود. `k` اولویت بالقوه و `m` میکسر مجاز است. یال `a=(u,v)` پیش‌نیازی route است و `alpha_a` تعداد بچ upstream لازم برای یک بچ downstream. `gamma_r` تعداد بچ Final برای یک واحد معادل محصول است. ظرفیت عدد صحیح، حداکثر بچ اولویت، حداقل/حداکثر lot و سقف تعداد slot از دادهٔ معتبر و کران‌های مشتق از آن می‌آیند.

## متغیرها و قیود اصلی

| مفهوم | قرارداد اجرایی |
| --- | --- |
| اولویت و مقدار | `y[r,k]` فعال بودن، `x[r,k,m]` انتساب، `Q[r,k,m]` بچ روی ماشین و `Q_total[r,k]` مجموع است. `sum_m x=y`، `Q_total=sum_m Q` و کران‌های lot فقط برای اولویت فعال اعمال می‌شوند؛ slotها به ترتیب فعال می‌شوند. |
| زمان و ماشین | `S[r,k]` و `E[r,k]` با مدت پردازش وابسته به `Q`، فاصلهٔ بین بچ‌ها و آماده‌سازی ثابت مربوط به recipe/mixer وصل‌اند. هر اولویت فعال داخل یک بازهٔ availability مؤثر ناشی از shift و downtime جا می‌گیرد. |
| توالی | arcهای انتخابی روی هر ماشین یک مسیر از source تا sink می‌سازند. برای arc منتخب `i→j`، `S_j >= E_i + setup(c_i,c_j,m)`؛ Big-M از کران‌های زمان به دست می‌آید و حالت slot غیرفعال با `S=0` را نیز آزاد می‌گذارد. |
| ماده | روی هر یال `F[u,v]=alpha_uv * sum_k Q_total[v,k]`. برای هر compound، تراز موجودی اولیه + تولید − مصرف = ماندهٔ نامنفی برقرار است. provenance در سطح lot جلوی مصرف دوباره را می‌گیرد؛ ورود ماده به downstream فقط پس از پایان upstream و `age_after_sec` آن مجاز است. |
| خدمت | برای هر Final slot، مقدار قابل‌اعتبار مشتری `Q_service[r,k]` است. برای Final غیرمشترک برابر `Q_total` است؛ اگر همان compound خوراک route دیگر باشد، `Q_service + outflow_produced <= Q_total`. فقط مقدار usable تا checkpoint و معادل‌سازی `1/gamma_r` اعتبار خدمت می‌گیرد. |
| موجودی Final اولیه | برای هر compound مشترک `sum_p allocation[p,c] + unallocated[c] = inventory_initial[c]`. بخش تخصیص‌یافته به مشتری در خدمت شمرده می‌شود و **فقط** `unallocated[c]` در تراز ماده و provenance قابل مصرف upstream است. |
| کمبود و انصاف | در `H_service` و checkpointهای بازیابی، `short[p,h] >= demand_service[p] − inventory_alloc_equiv[p] − sum usable_service[r,k,h]/gamma_r`، با کمبود نامنفی؛ مرحلهٔ اول مجموع کمبود و مرحلهٔ دوم بیشینهٔ نسبت کمبود به تقاضا را کمینه می‌کند. |
| سقف تولید و مازاد | `demand_by_product` آماده‌شده سقف اختیاری تولید+تخصیص موجودی است؛ `_service_demand_by_product` تعهد مشتری را نگه می‌دارد. utility فقط از Final usable تا `H_plan` محاسبه می‌شود. |
| شیفت و بازبرنامه‌ریزی | تمدید شیفت از tierهای nominal انتخاب و هزینهٔ آن در مرحلهٔ ششم وارد می‌شود. baseline و fixed row به slot route نگاشت می‌شوند؛ `fixed_jobs` فعال بودن، ماشین، شروع و مقدار را سخت تثبیت می‌کند. baseline با شروع پیش از `freeze_until_sec` به fixed row بدل می‌شود. |

زمان آماده‌سازی heavy Master1 در بازبرنامه‌ریزی، Master2 reset و وضعیت heavy روی توالی واقعی مدل می‌شود. flagهای emergency و آلودگی C روی **مقدار** انتساب‌یافته جریمه می‌شوند. خروجی باید machine، slot، quantity، start/end، وضعیت fixed، setup/shift و KPIهای service/recovery و proof را قابل ردیابی نگه دارد.

## هدف مرحله‌ای قطعی

هر مرحله تنها پس از اثبات مرحلهٔ پیشین، با tolerance مطلق `lexicographic_fix_tolerance`، حل می‌شود:

1. مجموع کمبود `H_service`؛ 2. بیشینهٔ نسبت کمبود؛ 3. مساحت بازیابی تقریب‌زده با انتهای راست checkpoint؛ 4. منفی utility تولید؛ 5. تأخیر اولویت‌های Final؛ 6. هزینهٔ تمدید شیفت؛ 7. بچ‌های emergency؛ 8. بچ‌های آلودگی C؛ 9. نقض relief توالی heavy؛ 10. همجواری heavy؛ 11. تغییر ماشین نسبت به baseline؛ 12. انحراف زمان شروع؛ 13. setup توالی؛ 14. makespan.

Checkpointها شامل `H_service` و `H_plan` هستند؛ تکمیل Final فقط پس از aging در نقطهٔ زمانی مربوط قابل استفاده است. مرحلهٔ سوم انتگرال پیوستهٔ کمبود در تمام لحظه‌های بین دو checkpoint را بهینه نمی‌کند. برچسب `OPTIMAL_CHECKPOINT_LEXICOGRAPHIC_V6` فقط برای همین مدل و مراحل اثبات‌شده معتبر است؛ `continuous_recovery_exact=false` و `full_v4_hierarchy_exact=false` باقی می‌مانند.

## مرز تصمیم‌های باز

- قرارداد خدمت و checkpoint برای `direct_requirements` و `line_rework_requested` هنوز تعیین نشده است؛ ورودی مثبت آن‌ها در exact-v6 صریحاً رد می‌شود.
- سیاست مصرف کسری از یک priority پیش از تکمیل/aging کامل نیازمند تأیید کارخانه است. قرارداد فعلی فقط lot تکمیل‌شده را قابل استفاده می‌داند.
- running WIP، QC، pallet، operator و خوراک خام به‌صورت state/resource کامل ورودی این MILP نیستند.
- هدف recovery پیوستهٔ event-time در runtime heuristic v4 قابل حسابرسی است، اما بهینه‌بودن آن داخل v6 اثبات نشده است.

بنابراین «نهایی» در این سند یعنی فرمول و ترتیب هدف برای **دامنهٔ اجرایی کنونی** ثابت و قابل آزمون است؛ داده یا قاعدهٔ تعیین‌نشدهٔ کارخانه نباید با فرض پنهان جایگزین شود.


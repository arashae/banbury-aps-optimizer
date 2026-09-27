# فرم تأیید داده و سیاست کارخانه برای freeze مدل

این فرم باید با مسئول فرایند/برنامه ریزی تکمیل شود. هر پاسخ، منبع داده، مسئول تأیید و تاریخ دارد.

| ID | مورد | پاسخ/داده تأییدشده | منبع | مسئول | تاریخ |
| --- | --- | --- | --- | --- | --- |
| PLT-01 | H_service و H_plan و سیاست انتقال کار بعد از H_plan |  |  |  |  |
| PLT-02 | مصرف downstream فقط پس از پایان lot یا به صورت batch/sub-lot |  |  |  |  |
| PLT-03 | زمان شروع aging: پایان batch، priority یا QC |  |  |  |  |
| PLT-04 | همه route arcها، coefficientها، ضایعات و rounding |  |  |  |  |
| PLT-05 | ماتریس setup/cleaning برای previous/next/mixer |  |  |  |  |
| PLT-06 | normal/overlap/cooperation: ظرفیت، زمان، هزینه و اختیار APS |  |  |  |  |
| PLT-07 | قرارداد Direct و Line Rework در service/recovery |  |  |  |  |
| PLT-08 | state لازم برای running WIP در replan |  |  |  |  |
| PLT-09 | ظرفیت/قانون weighing، QC، pallet، operator و raw material |  |  |  |  |
| PLT-10 | ترتیب نهایی shortage، fairness، recovery، utility و KPIهای عملیاتی |  |  |  |  |

## داده قابل تحویل

برای PLT-04 و PLT-05 داده باید machine/product/compound identifiers دقیقاً مطابق plant master داشته باشد. نمونه ردیف conversion:

~~~text
upstream_operation, downstream_operation, upstream_batches_per_downstream_batch, rounding_rule
HRU::S1::CHRUX, HRU::S2::DHRUX, 1.0, exact batch
~~~

نمونه ردیف setup:

~~~text
machine, previous_compound, next_compound, total_setup_sec, source
A, CHRUX, DHRUX, 120, approved study
~~~

## شرط تأیید

اگر موردی هنوز معلوم نیست، پاسخ «نامشخص» ثبت شود. مدل آن مورد را با فرض پنهان پر نمی‌کند؛ scope نسخه محدود یا ورودی fail-fast می‌شود.

# پل exact-v6 بین Joint-Q و Service/Recovery

این سند مرحله‌ی بعدی مدل exact-v6 را ثبت می‌کند: وصل‌کردن مستقیم تصمیم مقدار تولید در هر اولویت به سنجه‌های خدمت مشتری در `H_service` و بازیابی پس از پایان روز تا `H_plan`.

## مسئله‌ای که این بخش حل می‌کند

بلوک `checkpoint_milp.py` روی jobهایی کار می‌کند که `qty` آن‌ها قبل از ورود به MILP مشخص شده است. این برای runtime فعلی مفید است، اما با مدل هدف که متغیر اصلی آن `Q[r,k,m]` است یک شکاف مفهومی ایجاد می‌کند: اگر مقدار هر priority داخل MILP تصمیم گرفته شود، نباید برای محاسبه‌ی service دوباره مقدارها را در preprocessing فریز کنیم.

بلوک جدید `banbury_aps/joint_checkpoint_milp.py` این شکاف را می‌بندد.

## متغیرهای checkpoint برای هر Final priority

برای هر operation نهایی `r`، slot یا priority `k` و checkpoint `h`:

- `JCOMPLETE[r,k,h]` یک متغیر دودویی است که نشان می‌دهد priority فعال تا checkpoint قابل مصرف شده است؛
- `JQUSE[r,k,h]` مقدار فیزیکی همان priority است که تا checkpoint قابل credit دادن به customer service است.

قابل مصرف بودن بر اساس پایان تولید به‌اضافه‌ی `age_after_sec` سنجیده می‌شود، نه صرفاً زمان پایان میکس.

## خطی‌سازی مقدار قابل استفاده

اگر `QTOTAL[r,k]` مقدار تصمیم priority و `U[r,k]` کران بالای معتبر آن باشد، مدل رابطه‌ی زیر را به‌صورت خطی تحمیل می‌کند:

```text
0 <= JQUSE <= QTOTAL
JQUSE <= U * JCOMPLETE
JQUSE >= QTOTAL - U * (1 - JCOMPLETE)
```

بنابراین:

```text
JCOMPLETE = 0  => JQUSE = 0
JCOMPLETE = 1  => JQUSE = QTOTAL
```

این قسمت مهم است چون دیگر service با یک مقدار batch ازپیش‌ساخته‌شده محاسبه نمی‌شود؛ خود مقدار بهینه‌ی priority وارد service می‌شود.

## تبدیل physical batch به final-equivalent

برای operation نهایی محصول `p` اگر ضریب مرحله‌ی Final برابر `gamma_r` باشد، مقدار قابل تحویل به مشتری در checkpoint برابر است با:

```text
JQUSE[r,k,h] / gamma_r
```

پس مدل با convention فعلی `route_stage_coefficients` سازگار می‌ماند و فرض یک‌به‌یک بودن تبدیل Final را به‌صورت پنهان وارد نمی‌کند.

## کمبود در پایان روز و checkpointهای بعدی

برای هر محصول و checkpoint متغیر `JSHORT[p,h]` ساخته می‌شود و حد پایین آن از تقاضا، موجودی Final اولیه و Finalهای قابل استفاده در آن checkpoint به دست می‌آید.

در `H_service` مجموع `JSHORT[p,H_service]` همان مرحله‌ی customer-service shortage است. برای checkpointهای بعدی monotonicity اعمال می‌شود تا shortage با گذر زمان افزایش پیدا نکند.

## Recovery envelope

مانند طراحی checkpoint-v6 قبلی دو عبارت ساخته می‌شود:

- right-endpoint recovery expression؛
- left-endpoint conservative recovery expression.

این دو، کران‌های checkpoint-based برای area کمبود بعد از `H_service` هستند. این بلوک هنوز ادعا نمی‌کند که خود MILP انتگرال پیوسته‌ی event-time را دقیقاً optimize می‌کند. مرجع مستقل برای آن همچنان continuous audit در runtime v4 است.

## مرز implementation فعلی

این مرحله اکنون انجام شده است:

1. مقدار priority داخل MILP تصمیم گرفته می‌شود؛
2. completion/aging آن در checkpointها به‌صورت دودویی دیده می‌شود؛
3. مقدار قابل استفاده‌ی آن با linearization دقیق به service وصل می‌شود؛
4. ضریب Final به final-equivalent اعمال می‌شود؛
5. EOD shortage، fairness و checkpoint recovery از همان quantityهای endogenous ساخته می‌شوند.

مواردی که هنوز برای exact-v6 یکپارچه باقی می‌مانند:

- orchestration واحد که `joint_quantity_milp + machine_sequence_milp + material_provenance_milp + joint_checkpoint_milp` را در یک solve path عمومی ببندد؛
- objective hierarchy کامل v4 روی این formulation؛
- export نتیجه به `SolveResult` و validation مستقل runtime؛
- تصمیم نهایی کارخانه درباره‌ی partial consumption داخل یک priority؛
- matrix واقعی setup/cleaning و WIP/resource feeds.

## تست‌های اضافه‌شده

`tests/test_joint_checkpoint_milp.py` موارد زیر را پوشش می‌دهد:

- انتخاب endogenous مقدار Final برای صفرکردن shortage پایان روز؛
- عدم credit دادن به Finalی که بعد از `H_service` آماده می‌شود؛
- recovery در checkpoint بعدی؛
- aging که از مرز پایان روز عبور می‌کند؛
- ضریب تبدیل Final غیر یک؛
- جلوگیری از service credit برای slot با مقدار صفر؛
- fail-fast برای demand محصولی که Final route operation ندارد.

## نکته‌ی اثباتی

وجود `epsilon_sec` برای implication معکوس completion عمداً صریح است. این پارامتر مرز عددی بین «قابل استفاده تا checkpoint» و «بعد از checkpoint» را تعیین می‌کند. در داده‌ی عملی که زمان‌ها بر حسب ثانیه هستند، مقدار پیش‌فرض یک ثانیه با قرارداد زمانی فعلی سازگار است؛ اگر در آینده زمان پیوسته با دقت زیرثانیه وارد شود باید این contract دوباره بازبینی شود.

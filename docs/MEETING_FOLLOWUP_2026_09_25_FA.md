# جمع‌بندی بازخورد جلسه و اثر آن بر مدل — 2026-09-25

این سند traceability بین بازخورد جلسه، فایل «مدلسازی» و اصلاحات mathematical foundation را ثبت می‌کند.

## وضعیت کلی جلسه

طبق جمع‌بندی مطرح‌شده، Sets / Parameters / Decision Variables تا حد زیادی همپوشان و به یک پایه مشترک رسیده‌اند، اما final freeze عمداً تا بعد از نوشتن constraints عقب افتاده است؛ چون constraint-writing ممکن است متغیر یا پارامتر جاافتاده را آشکار کند.

برنامه کاری منطقی از اینجا:

1. پایه فعلی را provisional freeze کنیم؛
2. constraints را مستقل بنویسیم؛
3. constraint review انجام دهیم؛
4. هر variable/parameter لازم را به foundation برگردانیم؛
5. بعد objective hierarchy را نهایی کنیم.

---

## 1. «اگر Final تا 24 ساعت نمی‌رسد، مدل آن را رها نکند»

### بازخورد

اگر Master1 موجود نباشد، ممکن است Final تا پایان روز قابل تحویل نباشد، اما شرکت همچنان آن compound را می‌خواهد. اگر دو ساعت بعد از پایان روز قابل تحویل است، این تفاوت باید در مدل دیده شود.

### اصلاح

- `H_service` و `H_plan` جدا شدند.
- shortage در EOD همچنان ثبت می‌شود.
- schedule می‌تواند بعد از EOD در look-ahead ادامه یابد.
- `RECOVERY_AREA` بر اساس shortage باقی‌مانده در checkpointهای بعدی تعریف شد.

### وضعیت

**وارد foundation و constraints شد.**

---

## 2. «برای Master1 / Master2 / Final شاید index جدا لازم باشد»

### بازخورد

مرحله تبدیل مهم است و compound code به تنهایی ممکن است هویت کافی نباشد.

### اصلاح

operation پایه:

```text
r = (product, stage)
```

است. بنابراین stage صریح وجود دارد، ولی برای کوتاهی notation داخل `r` بسته‌بندی می‌شود.

### وضعیت

**وارد foundation شد؛ پیشنهاد compound-only رد شد.**

---

## 3. «خروجی باید بگوید در چه شیفتی تولید شود»

### بازخورد

حتی اگر برنامه روزانه باشد، خروجی برای کارخانه باید قابل تبدیل به normal/overlap/... و شیفت واقعی باشد.

### اصلاح

- shift index روی `Q` اجباری نشد؛
- `V` به‌عنوان shift/reporting intervals وارد شد؛
- shift از `S/E` قابل استخراج است؛
- اگر خود APS باید نوع شیفت را انتخاب کند، `SHIFT_MODE` تصمیم مستقل خواهد بود.

### وضعیت

**وارد foundation شد؛ تعریف دقیق modeها هنوز plant decision است.**

---

## 4. «زمان تعویض اولویت ممکن است به کامپاند قبلی و بعدی بستگی داشته باشد»

### بازخورد

مثلاً transition از compound سنگین ممکن است cleaning/changeover متفاوتی داشته باشد.

### اصلاح

پارامتر ساده:

```text
setup_m
```

مناسب نیست. حداقل:

```text
setup[c,c',m]
```

و در formulation operation-level:

```text
setup[i,j,m]
```

تعریف شد.

### وضعیت

**وارد foundation/constraints شد؛ matrix واقعی نیاز به داده کارخانه دارد.**

---

## 5. «نرخ تبدیل c1 به c2 دقیقاً یعنی چه؟»

### بازخورد

تعریف قبلی مبهم بود.

### اصلاح

برای route arc `(u,v)`:

```text
a_uv = upstream physical batches required per one downstream physical batch
```

واحد:

```text
batch_u / batch_v
```

### وضعیت

**تعریف اصلاح شد؛ unit و rounding rule باید با داده واقعی تأیید شود.**

---

## 6. «پارامتر predecessor واقعاً لازم نیست؟»

### بازخورد

بدون relation پیش‌نیازی چطور معلوم می‌شود کدام compound قبل از کدام باید تولید شود؟

### اصلاح

به‌جای dense parameter، sparse set تعریف شد:

```text
A^R subset of R x R
```

و material flow فقط روی همین arcها ساخته می‌شود.

### نتیجه

اصل نگرانی درست است: constraint جریان به یک route topology نیاز دارد. اینکه topology به شکل parameter matrix باشد یا arc set، انتخاب notation/implementation است؛ حذف کامل آن ممکن نیست.

### وضعیت

**وارد foundation/constraints شد.**

---

## 7. «دو ساعت توزین heavy فقط برای Master1 است»

### بازخورد

در replanning، Master2 از Master1 آماده استفاده می‌کند و weighing lead نباید دوباره روی آن اعمال شود.

### اصلاح

```text
weigh_lead = 7200 sec
```

فقط برای:

```text
heavy AND stage=Master1 AND weighing_not_done
```

و در غیر این صورت صفر.

### وضعیت

**وارد foundation شد؛ اگر weighing capacity bottleneck باشد باید resource مستقل شود.**

---

## 8. «Availability باید بازه زمانی دقیق باشد»

### بازخورد

دانستن اینکه ماشین 20 ساعت در دسترس است کافی نیست؛ زمان downtime مهم است چون aging و sequence به ساعت دقیق وابسته‌اند.

### اصلاح

Availability به شکل:

```text
W_m = {[a_mw,b_mw]}
```

نگه داشته می‌شود و priority باید کاملاً داخل یک block واقعی قرار گیرد.

### وضعیت

**با foundation فعلی سازگار بود و در constraints صریح شد.**

---

## 9. «Big-M نباید بی‌نهایت یا خیلی بزرگ باشد»

### بازخورد

M بزرگ فضای relaxation را خراب می‌کند.

### اصلاح

M به‌صورت constraint/pair-specific از LB/UB زمانی ساخته می‌شود؛ مثال:

```text
M_seq[i,j,m] = UB(E_i) + setup[i,j,m] - LB(S_j)
```

### وضعیت

**وارد constraint contract شد.**

---

## 10. نتیجه این دور اصلاح

فایل‌های اصلی بازنگری‌شده:

- `docs/MODEL_FOUNDATION_DRAFT_FA.md`
- `docs/MODEL_FOUNDATION_DECISION_SHEET_FA.md`
- `docs/MODEL_CONSTRAINTS_DRAFT_2026_09_25_FA.md`

مهم‌ترین تغییر مفهومی این دور:

```text
Final demand
  -> explicit route graph
  -> endogenous upstream flow
  -> continuous-time schedule
  -> EOD service shortage
  -> look-ahead late recovery
```

به‌جای:

```text
Final demand + synthetic M1/M2 demand + 24h hard planning cutoff
```

است.

## موارد باز برای جلسه بعد

- مقدار دقیق planning look-ahead؛
- batch-level یا priority-level aging؛
- امکان partial upstream consumption؛
- setup transition matrix؛
- shift mode contract؛
- weighing resource semantics؛
- جایگاه late-recovery در objective hierarchy.
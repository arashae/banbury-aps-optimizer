# پیش‌نویس محدودیت‌های مدل Banbury APS — بازنگری 2026-09-25

> وضعیت: **Draft for review**. این سند پاسخ مستقیم به بازخورد جلسه و فایل «مدلسازی» است و عمداً بین «آنچه از جلسه مشخص شده» و «مواردی که هنوز تصمیم کارخانه می‌خواهند» تفکیک می‌کند.
>
> هدف این نسخه: قبل از نهایی‌کردن Sets / Parameters / Variables، محدودیت‌ها را واقعاً بنویسیم تا معلوم شود چه متغیر یا پارامتری جا افتاده است.

---

# 1. اصلاحات اصلی نسبت به پیش‌نویس قبلی

این نسخه پنج اصلاح بنیادی دارد:

1. **افق سرویس از افق زمان‌بندی جدا می‌شود.** تقاضای امروز ممکن است سررسید 24 ساعت داشته باشد، ولی مدل می‌تواند تا مثلاً 32 ساعت برنامه بدهد تا اگر Final تا پایان روز نرسید، زودترین تکمیل بعد از موعد را نیز پیدا کند.
2. **Master1 / Master2 / Final فقط «اسم کامپاند» نیستند؛ stage مسیر هستند.** هویت اصلی operation برابر `(product, stage)` است.
3. **رابطه پیش‌نیازی باید صریح باشد.** به‌جای یک پارامتر مبهم «c1 پیش‌نیاز c2»، یک مجموعه یال مسیر `A^R` تعریف می‌کنیم و ضریب تبدیل روی همان یال قرار می‌گیرد.
4. **setup وابسته به predecessor و successor است.** زمان تعویض اولویت فقط تابع mixer نیست؛ حداقل باید `setup[c,c',m]` باشد.
5. **Shift الزاماً اندیس متغیر تولید نیست، ولی در تقویم و خروجی مدل باید وجود داشته باشد.** اگر کارخانه از مدل بخواهد نوع شیفت/overlap را هم انتخاب کند، آن تصمیم با متغیر جدا وارد می‌شود.

---

# 2. دو افق زمانی مجزا

## 2.1 افق سرویس

`H_service`

زمانی است که تعهد اصلی کارخانه سنجیده می‌شود. برای برنامه روزانه می‌تواند مثلاً:

```text
H_service = 24 * 3600
```

باشد.

## 2.2 افق زمان‌بندی / look-ahead

`H_plan >= H_service`

افقی است که اجازه می‌دهیم عملیات واقعاً در آن schedule شوند. مثلاً:

```text
H_plan = 32 * 3600
```

این تفاوت دقیقاً مشکل زیر را حل می‌کند:

- اگر Final تا پایان 24 ساعت غیرممکن باشد چون Master1 هنوز موجود نیست، مدل نباید صرفاً آن محصول را کنار بگذارد؛
- مدل باید shortage پایان روز را ثبت کند، ولی در ادامه افق، Master1 / Master2 / Final را طوری بچیند که با کمترین تأخیر جبرانی تحویل‌پذیر شود.

**نکته مهم:** 32 ساعت در این سند فقط مثال است؛ مقدار واقعی باید policy کارخانه باشد.

---

# 3. Sets / Indices

| نماد | تعریف |
|---|---|
| `M` | mixerها؛ فعلاً `{A,B,C}` |
| `C` | compound codes |
| `F` | محصولات Final دارای demand |
| `S_f` | stageهای route محصول `f`؛ مثل `M1`, `M2`, `Final` ولی route-specific |
| `R` | operationها؛ هر `r=(f,s)` به‌علاوه Direct/Rework در صورت نیاز |
| `K_r` | candidate priority/lot slots operation `r` |
| `W_m` | availability blocks واقعی mixer `m` بعد از downtime |
| `A^R` | یال‌های مسیر؛ `(u,v)` یعنی operation `u` پیش‌نیاز `v` است |
| `H` | service checkpoints |
| `H+` | recovery/look-ahead checkpoints بعد از سررسید اصلی |
| `V` | shift/reporting intervals |
| `L^0` | lotهای موجود/WIP ابتدای replan، در صورت lot-level state |

## چرا `A^R` لازم است؟

وجود constraint جریان به‌تنهایی کافی نیست. خود constraint باید بداند **کدام operation می‌تواند به کدام operation خوراک بدهد**. این اطلاعات یا باید به شکل ماتریس predecessor باشد یا به شکل sparse arc set.

پیشنهاد این سند:

```text
A^R subset of R x R
```

است، چون sparse، شفاف و کم‌حجم‌تر است.

---

# 4. Parameters

## 4.1 هویت و تکنولوژی

| پارامتر | تعریف | واحد |
|---|---|---|
| `comp_r` | compound متناظر operation `r` | id |
| `stage_r` | stage operation | id |
| `elig_rm` | آیا operation `r` روی mixer `m` مجاز است؟ | 0/1 |
| `t_rm` | زمان mix هر batch `r` روی `m` | sec/batch |
| `g_rm` | فاصله بین batchهای همان priority | sec |
| `fixed_rm` | preparation/cleaning ثابت داخل priority | sec |
| `setup_rr'm` | setup بین priorityهای متوالی `r -> r'` روی `m` | sec |
| `age_r` | minimum aging/lag بعد از completion operation `r` | sec |
| `L_rm` | حداقل batch priority فعال، اگر machine-dependent باشد | batch |
| `U_rm` | حداکثر batch priority فعال | batch |

در implementation می‌توان `setup_rr'm` را از `setup_cc'm` با mapping `comp_r` ساخت؛ notation operation-level فقط ambiguity را کم می‌کند.

## 4.2 ضریب تبدیل مسیر — تعریف واحد و بدون ابهام

برای هر یال `(u,v) in A^R` تعریف می‌کنیم:

```text
a_uv = تعداد batch فیزیکی upstream u لازم برای ساخت یک batch downstream v
```

واحد:

```text
batch_u / batch_v
```

مثال:

```text
a_(M1,M2) = 1.20
```

یعنی برای هر 1 batch از M2، معادل 1.20 batch از M1 لازم است.

این convention باید در کل مدل ثابت بماند. از اصطلاح مبهم «نرخ تبدیل c1 به c2» بدون تعیین صورت و مخرج استفاده نمی‌کنیم.

## 4.3 Demand / service

| پارامتر | تعریف |
|---|---|
| `D_fh` | cumulative Final demand محصول `f` تا checkpoint `h` |
| `tau_h` | زمان checkpoint `h` |
| `priority_f` | اولویت کسب‌وکار، فقط در صورت تأیید policy |
| `I_f^Final,0` | موجودی Final قابل مصرف ابتدای افق |

**Demand ورودی مشتری فقط Final است.** برای Master1 و Master2 demand مصنوعی نمی‌سازیم؛ نیاز upstream از route flow ناشی می‌شود.

## 4.4 Inventory / WIP

| پارامتر | تعریف |
|---|---|
| `I_c^0` | موجودی aggregate قابل مصرف compound `c` در t=0 |
| `qty_l^0` | quantity lot موجود `l` |
| `ready_l^0` | زمانی که lot موجود قابل مصرف می‌شود؛ با aging/QC |
| `comp_l` | compound lot موجود |
| `prov_l` | provenance محصول/route، اگر لازم باشد |

## 4.5 Calendar / shifts

| پارامتر | تعریف |
|---|---|
| `[a_mw,b_mw]` | availability block واقعی mixer `m` |
| `[shift_start_v,shift_end_v]` | بازه گزارش‌دهی/شیفت `v` |
| `mode_o` | گزینه نوع شیفت، فقط اگر خود مدل باید نوع شیفت را انتخاب کند |

Production variable لازم نیست shift-indexed باشد. Shift از روی زمان schedule قابل گزارش است.

## 4.6 Weighing / preparation در replanning

بازخورد جلسه می‌گوید 2 ساعت توزین heavy compound در replanning فقط برای **Master1** معنی دارد؛ Master2 از Master1 آماده استفاده می‌کند.

پس تعریف می‌کنیم:

```text
weigh_lead_r = 7200 sec    if heavy(r)=1 and stage_r = Master1 and weighing_not_done
weigh_lead_r = 0           otherwise
```

و:

```text
release_r = max(material_release_r, replan_time + remaining_weigh_r)
```

اگر weighing خودش resource bottleneck باشد، در نسخه بعد باید task/resource مستقل شود؛ در نسخه پایه می‌تواند به شکل release-time مدل شود.

---

# 5. Decision Variables

## 5.1 Quantity + assignment

```text
Q_rkm >= 0 integer
X_rkm in {0,1}
Y_rk in {0,1}
```

- `Q_rkm`: تعداد batch operation `r` در slot `k` روی mixer `m`.
- `X_rkm`: آیا همان slot روی `m` فعال است؟
- `Y_rk`: آیا priority/lot `(r,k)` اصلاً فعال است؟

## 5.2 Time / calendar

```text
S_rk >= 0
E_rk >= 0
Z_rkmw in {0,1}
```

## 5.3 Sequence

برای هر دو candidate priority سازگار `i,j`:

```text
A_ijm in {0,1}
```

اگر `i` بلافاصله قبل از `j` روی mixer `m` باشد.

## 5.4 Material flow / provenance

برای candidate lot upstream `i=(u,k_u)` و downstream `j=(v,k_v)` که `(u,v) in A^R`:

```text
F_ij >= 0
G_ij in {0,1}
```

- `F_ij`: مقدار batch فیزیکی upstream `u` که priority `j` مصرف می‌کند.
- `G_ij`: آیا بین این دو lot واقعاً material link وجود دارد؟

برای inventory اولیه lot-level:

```text
IUSE_lj >= 0
```

## 5.5 Service

```text
B_rkh in {0,1}
V_rkh >= 0
SHORT_fh >= 0
```

- `B_rkh`: priority `(r,k)` تا checkpoint `h` تکمیل شده است.
- `V_rkh`: مقدار quantity آن priority که تا checkpoint `h` به عنوان completed output شمرده می‌شود.
- `SHORT_fh`: shortage محصول Final تا checkpoint.

## 5.6 Replanning stability

در صورت وجود baseline:

```text
MCHG_i in {0,1}
SDEV_i >= 0
CANCEL_i in {0,1}
```

Frozen/running work بهتر است state سخت باشد، نه صرفاً penalty.

---

# 6. محدودیت‌های پایه

## C1. Link quantity و activation

برای هر `r,k,m`:

```text
L_rm X_rkm <= Q_rkm <= U_rm X_rkm
```

اگر min lot machine-independent باشد، `L_rm` را با `L_r` جایگزین می‌کنیم.

## C2. هر priority حداکثر روی یک mixer

```text
sum_m X_rkm = Y_rk
```

و چون `Y_rk` binary است، split یک priority بین دو mixer ممنوع می‌شود.

## C3. Symmetry breaking slotها

```text
Y_r,k+1 <= Y_rk
```

این قید فقط symmetry را کم می‌کند؛ `k` هنوز position واقعی sequence نیست.

---

# 7. Duration

برای هر `r,k`:

```text
E_rk - S_rk
 = sum_m [ (t_rm + g_rm) Q_rkm + (fixed_rm - g_rm) X_rkm ]
```

این رابطه خطی است و variable lot sizing را حفظ می‌کند.

اگر gap فقط تابع compound باشد، `g_rm` را می‌توان با `g_r` یا `g_c` ساده کرد.

---

# 8. Availability / downtime

## C4. انتخاب دقیقاً یک block برای priority فعال

```text
sum_w Z_rkmw = X_rkm
```

## C5. قرارگرفتن کامل داخل availability block

اگر `Z_rkmw = 1`:

```text
S_rk >= a_mw
E_rk <= b_mw
```

MILP form:

```text
S_rk >= a_mw - M_start_rkmw (1 - Z_rkmw)
E_rk <= b_mw + M_end_rkmw   (1 - Z_rkmw)
```

Downtime با ساختن `W_m` از calendar حذف شده است؛ بنابراین priority نمی‌تواند از وسط downtime عبور کند.

---

# 9. Sequence و setup وابسته به نوع قبل/بعد

## C6. No-overlap + sequence-dependent setup

اگر `A_ijm = 1`:

```text
S_j >= E_i + setup_ijm
```

که:

```text
setup_ijm = setup_(comp_i, comp_j, m)
```

یا اگر stage/class هم اثر دارد، table دقیق‌تر operation-level استفاده می‌شود.

MILP:

```text
S_j >= E_i + setup_ijm - M_seq_ijm (1 - A_ijm)
```

این جایگزین پارامتر ساده `setup_m` می‌شود؛ چون بازخورد جلسه صریحاً می‌گوید تغییر از یک compound سنگین به compound دیگر ممکن است زمان متفاوتی داشته باشد.

## C7. Path/degree constraints

برای هر priority فعال روی mixer باید predecessor/successor سازگار داشته باشیم؛ فرم دقیق می‌تواند source/sink path فعلی پروژه را حفظ کند.

---

# 10. Route material flow — بخش حیاتی

## C8. downstream بدون upstream کافی اجازه تولید ندارد

برای هر downstream priority `j=(v,k_v)` و predecessor operation `u` با `(u,v) in A^R`:

```text
sum_i F_ij + sum_l IUSE_lj = a_uv * sum_m Q_v,k_v,m
```

که `i` روی candidate priorities operation `u` می‌چرخد و `l` روی inventory/WIP سازگار.

این رابطه **مصرف واقعی** upstream را به quantity downstream وصل می‌کند.

## C9. هر upstream lot بیشتر از مقدار تولیدشده مصرف نشود

برای هر upstream priority `i=(u,k_u)`:

```text
sum_j F_ij <= sum_m Q_u,k_u,m
```

اگر یک upstream بین چند محصول shared است، همین constraint allocation را endogenous می‌کند.

## C10. inventory اولیه over-consume نشود

برای هر lot اولیه `l`:

```text
sum_j IUSE_lj <= qty_l^0
```

در نسخه aggregate می‌توان به‌جای lot-level از `INV_USE` بر حسب compound/product استفاده کرد.

## C11. flow-link binary

```text
0 <= F_ij <= Uflow_ij * G_ij
```

## C12. precedence + aging فقط وقتی واقعاً flow وجود دارد

اگر `G_ij = 1`:

```text
S_j >= E_i + age_u
```

MILP:

```text
S_j >= E_i + age_u - M_flow_ij (1 - G_ij)
```

این formulation بهتر از «هر downstream باید بعد از همه upstreamهای همپوشان صبر کند» است، چون precedence را به **material link واقعی** وصل می‌کند.

### تصمیم کارخانه که هنوز لازم است

اگر downstream اجازه دارد قبل از اتمام کل upstream priority از batchهای ابتدایی استفاده کند، constraint بالا بیش از حد محافظه‌کار است. آن حالت نیاز به sublot/batch-flow یا cumulative availability دارد.

---

# 11. موجودی قابل مصرف و aging

به‌جای ساختن یک inventory variable برای «هر compound در شروع هر priority روی هر mixer»، پیشنهاد اصلی این است که موجودی از **flow conservation + ready time lotها** نتیجه شود.

برای lot اولیه `l` اگر `IUSE_lj > 0`، باید:

```text
S_j >= ready_l^0
```

با binary link در MILP.

این representation provenance و shared inventory را نیز حفظ می‌کند و از شمارش دوباره جلوگیری می‌کند.

---

# 12. Service تا پایان روز

برای هر Final operation و checkpoint `h`، completion indicator را به زمان وصل می‌کنیم.

## C13. completion by checkpoint

اگر `B_rkh = 1`:

```text
E_rk + final_release_lag_r <= tau_h
```

MILP:

```text
E_rk + final_release_lag_r <= tau_h + M_comp_rkh (1 - B_rkh)
```

و monotonicity:

```text
B_rk,h <= B_rk,h+1
```

## C14. quantity completed by checkpoint

```text
V_rkh <= sum_m Q_rkm
V_rkh <= U_r * B_rkh
V_rkh >= sum_m Q_rkm - U_r * (1 - B_rkh)
V_rkh >= 0
```

پس وقتی `B=1`، کل quantity آن priority تا checkpoint قابل شمارش است؛ وقتی `B=0`، `V=0`.

## C15. cumulative service

برای Final product `f`:

```text
SERVICE_fh
 = I_f^Final,0
 + sum_{r: product(r)=f, stage(r)=Final} gamma_r * sum_k V_rkh
```

## C16. shortage

```text
SHORT_fh >= D_fh - SERVICE_fh
SHORT_fh >= 0
```

برای end-of-day checkpoint `h0`، `SHORT_f,h0` همان کمبود اصلی شرکت در پایان روز است.

---

# 13. مسئله‌ای که استاد مطرح کرد: Final تا 24h نمی‌رسد ولی 2h بعد می‌رسد

راه پیشنهادی این نسخه این است:

1. تقاضا تا `H_service=24h` ثابت می‌ماند؛
2. schedule تا `H_plan` ادامه دارد؛
3. checkpointهای recovery بعد از 24h تعریف می‌شوند، مثلاً:

```text
24h, 26h, 28h, 30h, 32h
```

4. برای checkpointهای بعد از 24h همان demand پایان روز را نگه می‌داریم؛
5. علاوه بر کمینه‌کردن shortage در 24h، یک معیار recovery تعریف می‌کنیم.

## معیار پیشنهادی: Area of Residual Shortage

```text
RECOVERY_AREA
 = sum_f sum_{h in H+} Delta_h * SHORT_fh
```

که `Delta_h` فاصله زمانی checkpointهاست.

این معیار معنی عملی بسیار خوبی دارد:

- اگر دو برنامه هر دو در پایان 24h مثلاً 9 batch کمبود دارند،
- برنامه‌ای بهتر است که این کمبود را زودتر در ساعت 25 یا 26 جبران کند، نه ساعت 31.

در حد ریزشدگی checkpointها، این تقریب discrete از «انتگرال کمبود باقی‌مانده در زمان» است.

### چرا این بهتر از demand ساختگی Master1/Master2 است؟

چون شرکت Final می‌خواهد. Master1/Master2 باید فقط زمانی تولید شوند که واقعاً بخشی از route برای پاسخ به Final امروز/آینده باشند. flow constraints خودشان upstream لازم را وادار می‌کنند.

---

# 14. Objective — پیشنهاد موقت برای بحث بعدی

ترتیب نهایی هنوز plant-approved نیست. اما بازخورد جدید الزاماً یک معیار recovery به model vocabulary اضافه می‌کند.

دو ordering قابل بحث:

### گزینه A — حفظ fairness فعلی

```text
1. EOD total shortage
2. EOD max shortage ratio
3. recovery-area / late-service
4. production utility
5. tardiness / extension / ...
```

### گزینه B — تأکید مستقیم بر نکته استاد

```text
1. EOD total shortage
2. recovery-area / late-service
3. EOD fairness
4. production utility
5. remaining operational costs
```

این سند **هیچ‌کدام را نهایی نمی‌کند**؛ فقط می‌گوید recovery باید از این به بعد یک level قابل انتخاب در objective باشد.

---

# 15. Shift: چرا اندیس اصلی نمی‌خواهیم ولی باید در مدل دیده شود

اگر برنامه روزانه است، quantity variable را shift-indexed نمی‌کنیم:

```text
Q[r,k,m]
```

کافی است، چون `S/E` زمان دقیق را می‌دهند.

بعد برای خروجی می‌توان تعیین کرد priority در کدام shift/reporting interval قرار گرفته است.

اگر کارخانه بخواهد مدل **نوع شیفت** را هم انتخاب کند، یک تصمیم مستقل اضافه می‌شود:

```text
SHIFT_MODE_o in {0,1}
sum_o SHIFT_MODE_o = 1
```

و mode انتخاب‌شده روی حدود availability / extension اثر می‌گذارد.

پس «نداشتن shift index روی Q» به معنی «ندیدن شیفت» نیست.

---

# 16. Big-M — نباید infinity باشد

برای هر constraint باید bound مخصوص خودش ساخته شود.

## Sequence

برای:

```text
S_j >= E_i + setup_ijm - M_seq_ijm (1-A_ijm)
```

یک bound امن و نسبتاً tight:

```text
M_seq_ijm = UB(E_i) + setup_ijm - LB(S_j)
```

## Route precedence

```text
M_flow_ij = UB(E_i) + age_i - LB(S_j)
```

## Window upper bound

برای:

```text
E_i <= b_mw + M(1-Z)
```

می‌توان از:

```text
M = UB(E_i) - b_mw
```

استفاده کرد اگر مثبت باشد.

Bounds باید از release، route lag، availability و `H_plan` استخراج شوند. استفاده از `inf` یا یک عدد بسیار بزرگ global ممنوع است مگر هیچ bound معتبر دیگری وجود نداشته باشد.

---

# 17. Replanning state

در replanning وضعیت‌ها باید تفکیک شوند:

- `completed`: دیگر decision نیست؛ به inventory/state تبدیل می‌شود؛
- `running`: machine، qty_done، qty_remaining، remaining_time مشخص و hard state؛
- `frozen`: hard commitment؛
- `flexible baseline`: قابل تغییر با stability penalty؛
- heavy Master1 با weighing انجام‌نشده: release با remaining weighing time به جلو منتقل می‌شود.

این اصلاح باعث می‌شود «دو ساعت توزین» اشتباهاً به Master2/Final اعمال نشود.

---

# 18. خروجی مورد انتظار مدل برای کارخانه

حتی اگر solve variableها shift-indexed نباشند، خروجی باید برای هر priority حداقل این موارد را بدهد:

```text
product
stage
compound
quantity_batches
mixer
start_time
end_time
shift/reporting interval
shift mode (if model-selected)
predecessor priority
setup time
aging-ready time
source inventory/upstream lots
on-time vs late
recovery completion checkpoint
baseline change flags (replan)
```

بنابراین از روی solution می‌توان مستقیماً گفت:

> «این compound در این mixer، در این ساعت/شیفت، با این quantity و این predecessor تولید شود.»

---

# 19. مواردی که هنوز قبل از freeze مدل باید تأیید شوند

1. `H_plan` دقیقاً چند ساعت باشد؟ 28، 32، 48 یا rolling horizon؟
2. آیا aging از پایان کل priority حساب می‌شود یا batchهای داخل priority جداگانه آزاد می‌شوند؟
3. آیا downstream می‌تواند از upstream نیمه‌تمام به صورت تدریجی مصرف کند؟
4. ضریب تبدیل route دقیقاً در چه واحدی از داده کارخانه داده می‌شود؟
5. setup matrix واقعاً pair-dependent است و آیا heavy/class/stage نیز روی آن اثر دارد؟
6. شیفت modeها دقیقاً چه گزینه‌هایی هستند و آیا model باید mode را انتخاب کند یا فقط schedule را گزارش دهد؟
7. آیا weighing یک release lead ساده است یا ظرفیت محدود resource دارد؟
8. recovery objective نسبت به fairness و surplus utility در hierarchy کجا قرار بگیرد؟

---

# 20. جمع‌بندی پیشنهادی برای ادامه کار

هسته مدل بعد از این بازنگری به شکل زیر است:

```text
Primary quantity:      Q[r,k,m]
Activation:            X[r,k,m], Y[r,k]
Continuous time:       S[r,k], E[r,k]
Calendar block:        Z[r,k,m,w]
Machine sequence:      A[i,j,m]
Route graph:           A^R
Material flow:         F[i,j] + initial inventory use
Service checkpoints:   SHORT[f,h]
Late recovery:         recovery-area over H+
Replanning:            explicit completed/running/frozen/flexible state
```

این structure هم feedback استاد را پوشش می‌دهد و هم برای مرحله بعد — نوشتن constraints کامل و سپس objective — پایه قابل دفاع‌تری است.
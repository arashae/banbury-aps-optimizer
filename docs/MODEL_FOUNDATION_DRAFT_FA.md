# پیش‌نویس پایه مدل ریاضی Banbury APS — بازنگری پس از جلسه

> وضعیت: **Draft / constraint-driven foundation**. این نسخه بعد از بازخورد جلسه 2026-09-25 بازنویسی شده است. اصل مهم این است که Sets / Parameters / Variables را دیگر جدا از constraints نهایی نکنیم؛ چون نوشتن محدودیت‌ها نشان داده چند مفهوم ضروری مثل route arcs، late-recovery، shift reporting و stage-specific preparation باید از همین ابتدا در زبان مدل باشند.
>
> محدودیت‌های دور اول در `MODEL_CONSTRAINTS_DRAFT_2026_09_25_FA.md` نوشته شده‌اند.

---

# 1. واحد پایه مدل

واحد پایه فقط compound نیست.

```text
r = (product f, stage s)
```

است و `r` را **route-operation** می‌نامیم.

مثلاً Master1، Master2 و Final stageهای متفاوت‌اند، حتی اگر بخشی از اطلاعات فنی آن‌ها با compound code مشترک یا قابل نگاشت باشد.

برای نیازهای مستقل نیز operationهای جدا تعریف می‌شوند:

```text
DIRECT:c
REWORK:c
```

هر operation به یک compound نگاشت می‌شود:

```text
comp_r in C
```

### چرا `Q[c,k,m]` به تنهایی کافی نیست؟

چون compound-only identity اطلاعات زیر را از دست می‌دهد:

- product / route؛
- stage (Master1 / Master2 / Final)؛
- due/service target؛
- aging و predecessor؛
- provenance در shared inventory؛
- distinction بین demand-driven و direct/rework.

پس پیشنهاد پایه همچنان این است:

```text
Q[r,k,m]
```

نه `Q[c,k,m]`.

---

# 2. Sets

| نماد | تعریف | نقش |
|---|---|---|
| `M` | mixerها `{A,B,C}` | assignment/capacity |
| `C` | compound codes | processing/setup |
| `F` | محصولات Final دارای demand | customer service |
| `S_f` | stageهای route محصول `f` | Master1/Master2/Final/... |
| `R` | operationها | هویت کامل تولید |
| `K_r` | candidate priority slots | variable lot sizing |
| `W_m` | availability blocks واقعی mixer | downtime/calendar |
| `A^R` | route arcs `(u,v)` | predecessor / material flow |
| `H` | service checkpoints | on-time service |
| `H+` | checkpoints بعد از due | late recovery |
| `V` | shift/reporting intervals | خروجی شیفت |
| `L^0` | initial WIP/inventory lots | replanning/provenance |

## 2.1 Priority slot چیست؟

`k in K_r` یک **lot identity کاندید** است، نه position واقعی روی timeline ماشین.

ترتیب واقعی با start/end و sequence variables تعیین می‌شود.

این تفکیک لازم است؛ چون اگر `k` همزمان lot identity و machine position باشد، assignment و setup و route precedence بی‌دلیل درهم می‌شوند.

---

# 3. Route graph و predecessor

یکی از اصلاحات اصلی جلسه این است که predecessor relation باید explicit باشد.

تعریف می‌کنیم:

```text
A^R subset of R x R
```

اگر `(u,v) in A^R`، operation `u` یکی از upstream requirements operation `v` است.

این set می‌تواند از route/BOM داده کارخانه ساخته شود؛ ولی در قرارداد ریاضی باید صریح وجود داشته باشد.

### چرا flow constraint بدون predecessor set کافی نیست؟

چون constraint باید بداند کدام upstream اجازه دارد کدام downstream را تغذیه کند. این اطلاعات در خود inventory balance ظاهر نمی‌شود مگر با یک mapping یا arc set.

---

# 4. Parameters — Process / Plant

| نماد | تعریف | واحد |
|---|---|---|
| `comp_r` | compound operation `r` | id |
| `stage_r` | stage operation | id |
| `elig_rm` | مجاز بودن `r` روی `m` | 0/1 |
| `t_rm` | mix time هر batch | sec/batch |
| `g_rm` | inter-batch gap | sec |
| `fixed_rm` | fixed preparation/cleaning داخل priority | sec |
| `setup_rr'm` | setup از operation/compound `r` به `r'` روی mixer `m` | sec |
| `age_r` | minimum aging/lag پس از operation | sec |
| `L_rm` | minimum batches در priority فعال | batch |
| `U_rm` | maximum batches | batch |
| `release_r` | earliest feasible release | sec |

اگر process data setup فقط compound-level باشد:

```text
setup_rr'm = setup_[comp_r, comp_r', m]
```

ولی مدل نباید آن را به یک `setup_m` ثابت ساده کند، چون feedback جلسه احتمال transition-dependent بودن را مطرح کرده است.

---

# 5. ضریب تبدیل — تعریف اصلاح‌شده

پارامتر «نرخ تبدیل c1 به c2» بدون واحد دقیق مبهم است.

برای هر route arc `(u,v)` تعریف می‌کنیم:

```text
a_uv = physical batches of upstream u required per one physical batch of downstream v
```

واحد:

```text
batch_u / batch_v
```

مثلاً اگر 1 batch M2 به 1.20 batch M1 نیاز داشته باشد:

```text
a_M1,M2 = 1.20
```

این convention باید در input contract و presentation ثابت باشد.

---

# 6. Demand فقط Final است

ورودی customer demand برای Finalهاست:

```text
D_fh
```

و Master1/Master2 demand مستقل مصنوعی نمی‌گیرند.

نیاز upstream از دو چیز تولید می‌شود:

1. Final demand؛
2. route flow constraints با coefficientهای `a_uv`.

این طراحی بهتر از ساختن demand قراردادی برای intermediateهاست، چون اگر Final امروز به موقع نرسد، مدل همچنان می‌تواند upstream لازم را برای تکمیل زودتر در look-ahead تولید کند، بدون اینکه intermediate را به هدف مستقل تبدیل کنیم.

---

# 7. دو افق: Service در برابر Planning

بازخورد جلسه نشان داد یک افق واحد 24 ساعته کافی نیست.

## Service horizon

```text
H_service
```

جایی که تعهد اصلی امروز سنجیده می‌شود؛ مثلاً 24 ساعت.

## Planning/look-ahead horizon

```text
H_plan >= H_service
```

جایی که schedule اجازه ادامه دارد؛ مثلاً 32 ساعت.

پس اگر محصول تا 24h قابل تحویل نباشد، shortage پایان روز صفرسازی نمی‌شود؛ اما مدل می‌تواند route آن را بعد از 24h ادامه دهد و دیرکرد جبرانی را کم کند.

این distinction باید از همین پایه مدل وجود داشته باشد.

---

# 8. Demand checkpoints و late recovery

`H` مجموعه checkpointهای service است.

می‌تواند فعلاً فقط EOD داشته باشد یا چند checkpoint داخل روز.

`H+` recovery checkpoints بعد از due اصلی است؛ مثلاً:

```text
24h, 26h, 28h, 30h, 32h
```

برای checkpointهای بعد از EOD، demand امروز ثابت نگه داشته می‌شود تا مدل معلوم کند shortage چه زمانی جبران می‌شود.

متغیر اصلی:

```text
SHORT[f,h] >= 0
```

و معیار جدید قابل استفاده در objective:

```text
RECOVERY_AREA = sum_f sum_{h in H+} Delta_h * SHORT[f,h]
```

است.

این دقیقاً تمایز بین دو schedule را می‌گیرد که هر دو در 24h یک کمبود دارند ولی یکی آن را دو ساعت زودتر جبران می‌کند.

---

# 9. Inventory / WIP parameters

نسخه ساده:

```text
I_c^0
```

برای usable aggregate inventory.

نسخه production-grade بهتر:

```text
L^0 = initial inventory/WIP lots
qty_l^0
ready_l^0
comp_l
prov_l
```

تا aging/QC/provenance و shared consumption دقیق‌تر باشند.

Shared inventory نباید قبل از solve با ترتیب deterministic به productها قفل شود؛ در مقصد نهایی allocation باید endogenous باشد.

---

# 10. Weighing / preparation — اصلاح stage-specific

بازخورد جلسه:

- heavy compound در replanning ممکن است 2 ساعت weighing lead بخواهد؛
- این lead برای **Master1** است؛
- Master2 از Master1 آماده استفاده می‌کند و نباید همان lead را دوباره بگیرد.

پس:

```text
weigh_lead_r = 7200   if heavy(r)=1 and stage_r=Master1 and weighing_not_done
weigh_lead_r = 0      otherwise
```

و earliest release از state واقعی ساخته می‌شود.

اگر weighing واقعاً capacity-limited باشد، بعداً resource constraint مستقل لازم است؛ در foundation فعلی release-time abstraction قابل قبول است.

---

# 11. Calendar / downtime / shift

Availability باید interval-based باشد:

```text
[a_mw, b_mw]
```

نه فقط «ماشین امروز 20 ساعت در دسترس است».

Downtime بین intervalها hard unavailable است.

## Shift

Production variable را shift-indexed نمی‌کنیم، چون continuous start/end زمان دقیق را می‌دهد.

اما shift set `V` را برای:

- reporting؛
- mapping output؛
- overtime/extension accounting؛
- و در صورت نیاز model-selected shift mode

نگه می‌داریم.

اگر شرکت از APS بخواهد بین normal/overlap/cooperation mode انتخاب کند، آن تصمیم با binary مستقل وارد می‌شود؛ نه با اضافه‌کردن shift index به `Q`.

---

# 12. Decision Variables

## 12.1 Quantity / assignment

```text
Q[r,k,m] in Z_+
X[r,k,m] in {0,1}
Y[r,k] in {0,1}
```

- `Q`: چقدر تولید؟
- `X`: روی کدام mixer و آیا فعال؟
- `Y`: آیا priority وجود دارد؟

روابط پایه:

```text
L_rm X[r,k,m] <= Q[r,k,m] <= U_rm X[r,k,m]
sum_m X[r,k,m] = Y[r,k]
Y[r,k+1] <= Y[r,k]
```

## 12.2 Start / End

```text
S[r,k] >= 0
E[r,k] >= 0
```

Machine index لازم نیست چون assignment یکتا است.

## 12.3 Availability block

```text
Z[r,k,m,w] in {0,1}
```

## 12.4 Sequence

```text
A[i,j,m] in {0,1}
```

اگر priority `i` بلافاصله قبل از `j` روی `m` باشد.

## 12.5 Material flow

```text
F[i,j] >= 0
G[i,j] in {0,1}
IUSE[l,j] >= 0
```

`F` مقدار upstream material منتقل‌شده به downstream lot است و `G` timing/precedence آن link را فعال می‌کند.

## 12.6 Service checkpoint completion

```text
B[r,k,h] in {0,1}
V[r,k,h] >= 0
SHORT[f,h] >= 0
```

برای محاسبه output واقعی تکمیل‌شده تا هر checkpoint.

---

# 13. Duration با variable quantity

Duration همچنان linear است:

```text
E[r,k] - S[r,k]
 = sum_m ((t_rm + g_rm) Q[r,k,m]
        + (fixed_rm - g_rm) X[r,k,m])
```

پس variable lot sizing به‌خودی‌خود formulation را nonlinear نمی‌کند.

---

# 14. Material-flow contract

برای arc `(u,v) in A^R` و downstream priority `j=(v,k)`:

```text
sum_i F[i,j] + sum_l IUSE[l,j]
 = a_uv * quantity(j)
```

و برای upstream priority `i`:

```text
sum_j F[i,j] <= quantity(i)
```

اگر `F[i,j] > 0`، timing باید آماده‌بودن material را رعایت کند:

```text
S_j >= E_i + age_u
```

با binary `G[i,j]` و Big-M محدود.

این structure هم predecessor را روشن می‌کند، هم shared inventory را، هم orphan upstream production را کاهش می‌دهد.

---

# 15. Setup contract

setup باید حداقل pair-dependent باشد:

```text
setup[i,j,m] = setup[comp_i, comp_j, m]
```

و constraint sequence:

```text
S_j >= E_i + setup[i,j,m] - M_seq[i,j,m](1-A[i,j,m])
```

اگر داده کارخانه نشان دهد heavy/class/stage نیز مؤثر است، mapping را دقیق‌تر می‌کنیم.

---

# 16. Big-M contract

استفاده از `inf` یا یک Big-M global بسیار بزرگ ممنوع است.

برای sequence:

```text
M_seq[i,j,m] = UB(E_i) + setup[i,j,m] - LB(S_j)
```

برای route precedence:

```text
M_flow[i,j] = UB(E_i) + age_i - LB(S_j)
```

Bounds از release، availability، route lags و `H_plan` ساخته می‌شوند.

این هم numerics را بهتر می‌کند و هم branch-and-bound را کوچک‌تر.

---

# 17. Replanning state

در replanning باید stateها جدا باشند:

- completed؛
- running؛
- frozen؛
- flexible baseline.

برای running work لازم است حداقل:

```text
machine
qty_done
qty_remaining
remaining_time
```

ثبت شود.

Completed production باید به inventory/WIP state تبدیل شود، نه اینکه دوباره future job فرض شود.

---

# 18. چیزی که از solution باید قابل استخراج باشد

برای هر priority:

```text
product
stage
compound
quantity
mixer
start
end
shift/reporting interval
setup predecessor
setup duration
aging-ready time
material source/provenance
on-time/late status
recovery checkpoint
replanning deviation flags
```

پس حتی بدون shift index روی `Q`، خروجی کارخانه دقیقاً می‌تواند بگوید چه compoundی، چه زمانی، روی کدام mixer و در کدام شیفت تولید شود.

---

# 19. مواردی که هنوز تصمیم می‌خواهند

1. `H_plan` واقعی چند ساعت باشد؟
2. آیا aging از پایان کل priority است یا batch-level؟
3. آیا downstream می‌تواند upstream را قبل از completion کامل priority مصرف کند؟
4. setup دقیقاً pair-dependent است یا class/stage هم اثر دارد؟
5. coefficient `a_uv` از چه منبعی و با چه unit/rounding rule می‌آید؟
6. shift mode انتخاب model است یا فقط report؟
7. weighing یک release lead ساده است یا resource ظرفیت‌دار؟
8. recovery objective نسبت به fairness و surplus utility کجا قرار گیرد؟

---

# 20. تعریف کوتاه قابل دفاع

> متغیر مقدار اصلی مدل `Q[r,k,m]` است؛ `r=(product,stage)` هویت route operation را نگه می‌دارد. Priority یک lot identity است، نه شماره ترتیب ماشین. Sequence و setup با predecessor واقعی مدل می‌شوند؛ route با arcهای صریح `A^R` و material flow نگه داشته می‌شود؛ تقاضا فقط Final است؛ service در افق اصلی سنجیده می‌شود ولی schedule می‌تواند در look-ahead ادامه یابد تا کمبودهای بعد از موعد را هرچه زودتر جبران کند. Shift از زمان‌بندی استخراج می‌شود مگر اینکه انتخاب نوع shift خودش تصمیم APS باشد.

مرجع constraint phase: `docs/MODEL_CONSTRAINTS_DRAFT_2026_09_25_FA.md`.
# پیش‌نویس پایه مدل ریاضی Banbury APS — برای تصمیم جلسه

> وضعیت: **Draft / Decision document**. این سند عمداً هنوز تابع هدف و همه محدودیت‌ها را نهایی نمی‌کند. هدف جلسه این است که ابتدا زبان مدل — مجموعه‌ها، اندیس‌ها، پارامترها و متغیرهای تصمیم — تثبیت شود و بعد objective/constraints روی همان قرارداد ساخته شوند.

## 1. سؤال اصلی طراحی

دو خانواده مدل ممکن است:

1. **یک متغیر مقدارمحور با اندیس کامپاند × اولویت × ماشین**، مثلاً `Q[c,k,m]`؛
2. **مدل operation/priority-slot با متغیرهای جدا ولی لینک‌شده**: مقدار، فعال بودن، ماشین، زمان، window و sequence.

پیشنهاد این سند یک **فرم میانی و تمیز** است: مقدار تولید واقعاً روی `(operation, priority-slot, machine)` تصمیم گرفته شود، اما برای تصمیم‌های صفر/یک مثل فعال بودن priority و sequence همچنان binary مستقل داشته باشیم. حذف کامل binary assignment از نظر ریاضی مناسب نیست، چون setup، sequence، fixed cost و window selection به متغیر فعال‌سازی نیاز دارند.

---

# 2. اصل مدل‌سازی پیشنهادی

## 2.1 چرا فقط `Q[c,k,m]` کافی نیست؟

اگر فقط بگوییم:

`Q[c,k,m] = تعداد batch کامپاند c در priority k روی ماشین m`

چهار مشکل پیش می‌آید:

- یک کامپاند ممکن است برای چند محصول/route مشترک باشد و due/aging/provenance متفاوت داشته باشد؛
- setup و sequence به دانستن «priority فعال هست یا نیست» نیاز دارند؛
- زمان شروع/پایان از مقدار batch به تنهایی معلوم نمی‌شود؛
- inventory/route conservation باید بداند این مقدار برای کدام stage/product مصرف می‌شود.

پس **compound به تنهایی هویت یک operation را کامل نمی‌کند**.

## 2.2 واحد پایه پیشنهادی

واحد پایه را `route-operation` می‌گیریم:

`r = (product p, stage s)`

و برای نیازهای مستقل:

- `DIRECT:c`
- `REWORK:c`

نیز operation مستقل تعریف می‌کنیم.

هر operation یک compound مشخص دارد:

`c(r)`.

برای هر operation تعداد محدودی **priority slot** از قبل تعریف می‌شود، اما اینکه slot فعال شود و چند batch بگیرد تصمیم مدل است.


## 2.3 کد کامپاند، یال مسیر و ضریب تبدیل

در دادهٔ این کارخانه، کد کامپاند نوع مرحلهٔ تولید (Master 1، Master 2، Final و غیره) را به‌طور یکتا تعیین می‌کند. بنابراین برای تشخیص *نوع مرحله* نیازی به حدس از جایگاه کد در مسیر نیست. هویت `r=(product, stage/compound)` همچنان برای تخصیص به محصول و موجودی مشترک لازم است؛ برای مثال BHLVX در چند مسیر محصول دیده می‌شود.

رابطهٔ «چه چیزی از چه چیزی ساخته می‌شود» دادهٔ مستقل مسیر است. برای هر محصول، `A_p` شامل یال‌های مجاز `(u,v)` از کامپاند پیش‌نیاز `u` به کامپاند مقصد `v` است و `Before_p(v)={u:(u,v)∈A_p}`. هر یال ضریب مثبت و دارای واحد `alpha[p,u,v]` دارد: **تعداد بچ قابل مصرف از u به‌ازای یک بچ تولید v**. نگاشت کد به مرحله این ضریب را تعیین نمی‌کند. در مسیر شاخه‌دار یا مقصد چندورودی، هر پیش‌نیاز یک یال و یک قید جدا دارد.

برای هر priority فعال `j` از مقصد `v` و هر `(u,v)∈A_p`، با `F[i,j,u,v]` مصرف از priority تولیدی `i` از نوع `u` و `G[l,j,u,v]` مصرف از لات اولیه `l` از همان نوع:

```text
sum_{i: c(i)=u} F[i,j,u,v] + sum_{l in L_u} G[l,j,u,v]
    = alpha[p,u,v] * sum_m Q[p,v,j,m]       for every (u,v) in A_p

sum_{p,v,j: (u,v) in A_p} F[i,j,u,v] <= sum_m Q[p_i,u,i,m]
sum_{p,v,j: (u,v) in A_p} G[l,j,u,v] <= usable_quantity[l]
```

مصرف هر لات فقط پس از تکمیل عملیات مبدأ و گذشت زمان ماند آن مجاز است. `F` و `G` فقط برای یال‌های ثبت‌شده ساخته می‌شوند؛ بنابراین تولید مقصد بدون تأمین تمام پیش‌نیازهایش یا مصرف دوبارهٔ یک لات ممکن نیست. اگر مصرف کسری از بچ مجاز باشد، واحد و قاعدهٔ گردکردن/اتلاف باید در داده ثبت شود؛ `ceil` مستقل روی هر یال را نباید بدون تأیید فرایند وارد کرد.

برای مسیر خطی موجود در `plant.yaml`، `route_stage_coefficients` نسبت هر مرحله به یک بچ Final-equivalent را ثبت می‌کند. نسبت یال متوالی را فقط در صورت هم‌واحد بودن ضرایب می‌توان به‌صورت `alpha[p,u,v]=gamma[p,u]/gamma[p,v]` استخراج کرد. این تفسیر برای نسبت‌های BHLVX (HTU: ۱/۳، IRU: ۲/۳، ILU: ۱/۲) در اکسل ورودی پرسش‌گذاری شده و نیازمند تأیید کارخانه است. همان فایل، مسیرهای CQR و 900 را نیز نشان می‌دهد که باید هنگام انتقال داده به مسیرهای اجرایی جداگانه بررسی شوند. این بخش **مشخصات مدل بعدی** است؛ قیود جریان لات `F/G` در MILP فعلی v2.5 هنوز اجرا نشده‌اند.

---

# 3. Sets

| نماد | تعریف | دلیل وجود |
|---|---|---|
| `M` | مجموعه Mixerها، فعلاً `{A,B,C}` | assignment و capacity |
| `C` | مجموعه compoundها | processing/setup/inventory |
| `P` | مجموعه محصولات نهایی دارای demand | service و route |
| `S_p` | مجموعه stageهای route محصول `p` | multi-stage flow |
| `R` | مجموعه operationها؛ routed + direct + rework | هویت دقیق کاری که باید تولید شود |
| `K_r` | مجموعه candidate priority-slotهای operation `r` | variable lot sizing بدون ساخت job قطعی قبل از solve |
| `W_m` | مجموعه availability blockهای پیوسته ماشین `m` بعد از downtime | continuous-time calendar |
| `H` | مجموعه demand checkpoints | فعلاً می‌تواند فقط end-of-horizon باشد؛ بعداً time-phased service |
| `TIER_mw` | tierهای extension مجاز برای nominal capacity block در صورت نیاز | overtime/extension pricing |

### نکته مهم درباره `K_r`

`k` **شماره توالی واقعی روی ماشین نیست**. فقط slot کاندید برای ساخت یک priority/lot است. ترتیب واقعی با start time و sequence variables تعیین می‌شود. این تفکیک جلوی قاطی شدن «priority identity» و «machine position» را می‌گیرد.

---

# 4. Indices

| اندیس | روی چه مجموعه‌ای | معنی |
|---|---|---|
| `m` | `M` | ماشین |
| `c` | `C` | کامپاند |
| `p` | `P` | محصول نهایی |
| `s` | `S_p` | stage مسیر محصول |
| `r` | `R` | operation |
| `k` | `K_r` | candidate priority slot |
| `w` | `W_m` | availability block |
| `h` | `H` | demand checkpoint |
| `i,j` | priority/operation-slotهای فعال | sequence predecessor/successor |

---

# 5. Parameters — Plant / Process

| نماد پیشنهادی | تعریف | واحد |
|---|---|---|
| `comp_r` | compound متناظر operation `r` | id |
| `elig_cm` | آیا compound `c` روی machine `m` مجاز است؟ | 0/1 |
| `t_cm` | mix time هر batch از `c` روی `m` | sec/batch |
| `g_c` | فاصله بین batchهای یک priority از `c` | sec |
| `f_cm` | زمان ثابت embedded cleaning/prepare برای priority در صورت وجود | sec |
| `setup_cc'm` | setup بین دو priority متوالی از compoundهای `c,c'` روی `m` | sec |
| `age_r` | aging/lag بعد از operation `r` | sec |
| `gamma_r` | route-stage coefficient در final-equivalent flow | batch-equivalent |
| `L_r` | حداقل batch مجاز در priority فعال operation `r` | batch |
| `U_r` | حداکثر batch مجاز | batch |
| `release_r` | earliest material/weighing release | sec |
| `a_mw,b_mw` | ابتدا/انتهای availability block پیوسته | sec |

---

# 6. Parameters — Demand / Inventory / State

| نماد پیشنهادی | تعریف |
|---|---|
| `D_ph` | cumulative demand محصول `p` تا checkpoint `h` |
| `due_ph` | زمان checkpoint/due |
| `I_c^0` | usable inventory ابتدای افق برای compound `c` |
| `WIP_l^0` | WIP lotهای موجود با quantity/age/QC/provenance |
| `prio_p` | business priority محصول، اگر واقعاً در policy تأیید شود |
| `baseline_i` | machine/start/quantity برنامه منتشرشده قبلی |
| `freeze_end` | انتهای freeze horizon |
| `downtime_m` | intervalهای unavailable ماشین |
| `cap_resource` | ظرفیت منابع جانبی در صورت ورود weighing/pallet/operator/QC |

### نکته

`I_c^0` نباید برای shared inventory با یک preprocessing order قطعی مصرف شود اگر نسخه نهایی مدل joint allocation را می‌پذیرد. تخصیص موجودی مشترک بهتر است decision model باشد.

---

# 7. متغیرهای تصمیم پیشنهادی

## 7.1 متغیر اصلی مقدار — نزدیک به پیشنهاد جلسه

`Q[r,k,m] ∈ Z_+`

تعداد batch operation `r` در candidate priority `k` که روی machine `m` تولید می‌شود.

این متغیر **quantity + machine index** را یکجا دارد.

مثال:

`Q[(HTU,Final), 2, B] = 8`

یعنی priority-slot دوم Final مربوط به HTU روی B، هشت batch دارد.

## 7.2 Binary activation/assignment

`X[r,k,m] ∈ {0,1}`

آیا همان priority روی ماشین `m` فعال است؟

لینک اصلی:

`L_r X[r,k,m] <= Q[r,k,m] <= U_r X[r,k,m]`

و:

`sum_m X[r,k,m] <= 1`

پس یک priority روی حداکثر یک ماشین اجرا می‌شود.

### چرا `X` لازم است اگر `Q` داریم؟

چون setup/sequence/window/fixed cost نیاز به binary دارند. اینکه `Q>0` را مستقیم در MILP شرط منطقی کنیم، خودش نهایتاً به همین binary تبدیل می‌شود.

## 7.3 فعال بودن priority بدون وابستگی به ماشین

می‌توان تعریف کمکی داشت:

`Y[r,k] = sum_m X[r,k,m]`

که یا explicit binary باشد یا expression.

برای حذف symmetry:

`Y[r,k+1] <= Y[r,k]`

یعنی slot 3 بدون slot 1 و 2 فعال نشود.

## 7.4 Start / End

`S[r,k] >= 0`

`E[r,k] >= 0`

زمان شروع/پایان priority فعال.

مدت زمان به quantity وابسته می‌شود. برای machine `m`:

`duration = t_cm * Q + g_c*(Q-X) + f_cm*X`

که کاملاً خطی است:

`duration = (t_cm+g_c) Q + (f_cm-g_c) X`

پس variable lot sizing با continuous-time MILP سازگار است.

## 7.5 Window selection

`Z[r,k,m,w] ∈ {0,1}`

اگر priority `(r,k)` روی `m` در availability block `w` اجرا شود.

این variable فقط برای blockهای واقعیِ جداشده با downtime/gap لازم است؛ مرز shiftهای touching نباید بی‌دلیل job را قطع کند.

## 7.6 Sequence

`A[i,j,m] ∈ {0,1}`

اگر priority `i` بلافاصله قبل از priority `j` روی machine `m` باشد.

این متغیر برای setup sequence-dependent لازم است و از `Q` قابل حذف نیست.

## 7.7 Shared inventory allocation / material flow

حداقل دو گزینه برای نسخه joint:

### گزینه A — allocation variable

`INV_USE[p,c] >= 0`

مقدار موجودی shared compound `c` که به route محصول `p` تخصیص می‌یابد.

`sum_p INV_USE[p,c] <= I_c^0`

### گزینه B — explicit flow

`F[r -> r'] >= 0`

جریان final-equivalent از stage بالادست به پایین‌دست. این دقیق‌تر است و برای WIP/provenance مناسب‌تر، ولی مدل بزرگ‌تر می‌شود.

پیشنهاد اولیه: **A برای نسخه صنعتی اول، B وقتی WIP lot-level و storage وارد شد.**

## 7.8 Shortage / service

`SHORT[p,h] >= 0`

کمبود cumulative محصول `p` تا checkpoint `h`.

این بهتر از یک shortage فقط در انتهای روز است، چون service را به زمان تحویل وصل می‌کند.

## 7.9 Replanning stability

متغیرهای کمکی برای:

- machine change؛
- absolute start deviation؛
- cancellation/addition of previously planned flexible priorities.

Frozen/in-progress work باید hard state باشد، نه فقط penalty.

---

# 8. پیشنهاد نهایی برای جلسه

## چیزی که پیشنهاد می‌کنیم قطعی شود

**Primary quantity decision:**

`Q[r,k,m]`

نه صرفاً `Q[c,k,m]`.

چون `r` مشخص می‌کند این compound متعلق به کدام product/stage/direct/rework است و route/due/aging گم نمی‌شود.

در کنار آن حداقل این variables لازم‌اند:

- `X[r,k,m]` — activation/assignment؛
- `S[r,k], E[r,k]` — زمان؛
- `Z[r,k,m,w]` — availability block؛
- `A[i,j,m]` — sequence؛
- `INV_USE[p,c]` یا flow equivalent — shared inventory؛
- `SHORT[p,h]` — shortage.

یعنی نگرانی «چند متغیر جدا سخت لینک می‌شوند» درست است، ولی راه‌حل حذف آن‌ها نیست؛ راه‌حل این است که **یک هویت واحد `(r,k)`** داشته باشیم و همه variables به همان هویت وصل شوند.

---

# 9. سه رویکرد برای تصمیم جلسه

| رویکرد | مزیت | مشکل | پیشنهاد |
|---|---|---|---|
| فقط `Q[c,k,m]` | ساده در نگاه اول | route provenance، due، sequence، setup و shared compound مبهم | رد برای مدل کامل |
| jobهای از قبل fixed + assignment/start | ساده‌تر و فعلاً پیاده‌سازی شده | lot size قبل solve قفل می‌شود و false infeasibility ممکن است | baseline فعلی، نه مقصد نهایی |
| `Q[r,k,m] + X + S/E + Z + A` | quantity و machine joint، route-safe، variable lot size واقعی | MILP بزرگ‌تر ولی ساختار استاندارد و قابل دفاع | **پیشنهاد نهایی** |

---

# 10. مواردی که جلسه باید صریحاً تصمیم بگیرد

1. آیا `priority` یک **lot identity** است یا یک **position/order number**؟ پیشنهاد: lot identity؛ sequence جدا.
2. آیا min/max batch برای هر compound ثابت است یا machine-dependent هم می‌تواند باشد؟
3. آیا یک priority می‌تواند split بین دو mixer شود؟ پیشنهاد: **خیر**؛ هر priority یک mixer.
4. آیا demand فقط end-of-day است یا checkpointهای داخل روز داریم؟
5. shared inventory را policy-based تخصیص دهیم یا joint decision؟ پیشنهاد: joint.
6. WIP را lot-level وارد کنیم یا aggregate؟ پیشنهاد برای production: lot-level.
7. shift extension را بر اساس usage واقعی continuous calendar قیمت‌گذاری کنیم یا nominal-shift ownership؟ پیشنهاد: usage واقعی.
8. آیا surplus قبل از tardiness اهمیت دارد؟ این باید بعد از تثبیت variables در جلسه objective جدا تصمیم‌گیری شود.

---

# 11. چیزهایی که فعلاً نباید قاطی این جلسه شوند

تا وقتی Sets/Indices/Parameters/Variables freeze نشده‌اند، نهایی‌کردن این موارد زود است:

- ترتیب دقیق 13 سطح objective؛
- وزن/utility surplus؛
- exact form همه soft constraints؛
- انتخاب نهایی MILP vs CP-SAT vs hybrid برای production؛
- RL/simulator reward.

اما variables باید طوری انتخاب شوند که بعداً این‌ها را بدون بازنویسی هسته مدل پشتیبانی کنند.

---

# 12. تعریف کوتاه قابل دفاع در جلسه

اگر پرسیده شد «پس متغیر اصلی شما چیست؟»:

> متغیر اصلی مقدار، `Q[r,k,m]` است: تعداد batch از operation مشخصِ یک route در priority-slot `k` روی mixer `m`. برای اینکه این مقدار در یک MILP پیوسته‌زمانی قابل schedule و sequence باشد، binary فعال‌سازی `X`، زمان‌های `S/E` و sequence variable نیز لازم‌اند. بنابراین quantity و machine را joint می‌کنیم، ولی تصمیم‌های منطقی/زمانی را مصنوعی داخل یک متغیر واحد پنهان نمی‌کنیم.

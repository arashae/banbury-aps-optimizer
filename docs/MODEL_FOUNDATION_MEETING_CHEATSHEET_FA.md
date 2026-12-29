# Cheat Sheet جلسه تثبیت پایه مدل Banbury APS

> هدف این سند: برای جلسه‌ای که فقط **Sets / Indices / Parameters / Decision Variables** را نهایی می‌کند، جواب دقیق و قابل دفاع برای سؤال «چرا این تعریف را انتخاب کردید؟» آماده باشد. تابع هدف و محدودیت‌های کامل عمداً در مرحله بعد می‌آیند.

---

## 1. جواب ۳۰ ثانیه‌ای: پیشنهاد نهایی چیست؟

واحد تصمیم را فقط `compound` نمی‌گیریم، چون یک compound می‌تواند در چند route/product مشترک باشد و due، stage، aging و provenance متفاوت داشته باشد.

واحد پایه را **operation یک route** می‌گیریم:

```text
r = (product f, stage s)
```

و متغیر مقدار اصلی:

```text
Q[r,k,m]
```

یا با اندیس‌های بازشده:

```text
q[f,s,k,m]
```

است:

> تعداد batch از operation `(f,s)` در candidate priority-slot `k` که روی mixer `m` ساخته می‌شود.

در کنار آن binary assignment/activation، زمان شروع/پایان و sequence لازم است. این متغیرهای اضافه duplication بی‌دلیل نیستند؛ هرکدام یک تصمیم منطقی متفاوت را مدل می‌کنند.

---

# 2. دو notation معادل برای جلسه

اگر notation فشرده بخواهیم:

\[
r=(f,s),\qquad Q_{rkm}
\]

اگر notation شفاف‌تر برای ارائه بخواهیم:

\[
q_{fskm}
\]

این دو دقیقاً یک چیزند. پیشنهاد برای متن مقاله/مدل ریاضی: `r` را تعریف کنیم تا فرمول‌ها کوتاه شوند؛ برای توضیح شفاهی بگوییم `r` همان `(product,stage)` است.

---

# 3. Sets پیشنهادی

| Set | اعضا | چرا لازم است؟ |
|---|---|---|
| `M` | Mixerها: A, B, C | assignment/capacity |
| `C` | Compoundها | processing/setup/inventory |
| `F` | محصولات نهایی | demand/service |
| `S_f` | stageهای route محصول `f` | route technology |
| `R` | operationهای routed و نیازهای مستقل | هویت دقیق تولید |
| `K_r` | candidate priority slots برای operation `r` | variable lot sizing |
| `W_m` | availability blocks پیوسته machine `m` | downtime/calendar |
| `H` | demand checkpoints | آماده برای time-phased service |
| `L^0` | WIP/inventory lots موجود، اگر lot-level state وارد شود | replanning/provenance |

## سؤال احتمالی: چرا هم `C` و هم `R`؟

چون `C` ویژگی recipe را نگه می‌دارد؛ مثلاً زمان mixing یا setup تابع compound است. ولی `R` مشخص می‌کند این batch برای **کدام محصول و کدام stage** است.

مثال:

```text
MS01
```

در routeهای RT04، RT06 و RT11 مشترک است. اگر فقط `c=MS01` داشته باشیم، معلوم نیست مقدار تولیدشده برای کدام downstream flow است.

پس:

```text
compound(r) = c_r
```

یک parameter/mapping است.

---

# 4. Indices پیشنهادی

| Index | معنی |
|---|---|
| `m ∈ M` | mixer |
| `c ∈ C` | compound |
| `f ∈ F` | final product |
| `s ∈ S_f` | route stage |
| `r ∈ R` | operation |
| `k ∈ K_r` | candidate priority/lot slot |
| `w ∈ W_m` | continuous availability block |
| `h ∈ H` | demand checkpoint |
| `i,j` | دو priority فعال برای sequencing |

## نکته حیاتی درباره `k`

`k` **شماره جایگاه در sequence ماشین نیست**.

`k` فقط identity یک candidate lot/priority است.

مثلاً:

```text
RT04-Final, slot 1
RT04-Final, slot 2
RT04-Final, slot 3
```

ممکن است slot 2 از نظر زمانی قبل از slot 1 schedule نشود؛ برای حذف این symmetry می‌توان بعداً ruleهای ordering اضافه کرد. ترتیب واقعی ماشین با start time و sequence variable تعیین می‌شود.

اگر `k` را همزمان «lot identity» و «sequence position» بگیریم، machine assignment و route precedence بی‌دلیل پیچیده می‌شود.

---

# 5. Parameters — دسته‌بندی پیشنهادی

## 5.1 Technology / plant parameters

| پارامتر | معنی | واحد |
|---|---|---|
| `c_r` | compound operation `r` | id |
| `e_{cm}` | eligibility compound `c` روی mixer `m` | 0/1 |
| `t_{cm}` | mixing time هر batch | sec/batch |
| `g_c` | inter-batch gap داخل priority | sec |
| `f_{cm}` | fixed embedded preparation/cleaning | sec |
| `setup_{cc'm}` | setup از compound `c` به `c'` روی `m` | sec |
| `a_r` | aging/minimum lag بعد از operation | sec |
| `gamma_r` | stage coefficient در final-equivalent flow | ratio |
| `L_r` | minimum batch یک priority فعال | batch |
| `U_r` | maximum batch یک priority فعال | batch |
| `rel_r` | material/release time | sec |

## 5.2 Calendar parameters

| پارامتر | معنی |
|---|---|
| `[A_{mw}, B_{mw}]` | بازه availability واقعی پس از downtime |
| `OTier` | tierهای overtime/extension در صورت استفاده |
| `Horizon` | انتهای افق برنامه‌ریزی |

## 5.3 Demand / inventory / state parameters

| پارامتر | معنی |
|---|---|
| `D_{fh}` | cumulative demand محصول `f` تا checkpoint `h` |
| `due_h` | زمان checkpoint |
| `I_c^0` | usable inventory ابتدای افق |
| `WIP_l^0` | state lot موجود: qty/age/QC/provenance |
| `priority_f` | business priority، فقط اگر policy تأیید شود |
| `baseline` | برنامه منتشرشده قبلی |
| `freeze_end` | مرز freeze |

---

# 6. Decision Variables — پیشنهاد نهایی

## 6.1 Quantity variable اصلی

\[
Q_{rkm}\in\mathbb Z_+
\]

تعداد batch operation `r` در priority-slot `k` روی machine `m`.

مثال:

```text
Q[(RT04, Final), 2, B] = 8
```

یعنی slot دوم Final مربوط به RT04 روی B، 8 batch تولید می‌کند.

### ارتباط مستقیم با پیشنهاد «compound × priority × machine»

این همان ایده است، فقط `compound` را به `operation` ارتقا داده‌ایم تا route information گم نشود.

---

## 6.2 Activation/assignment binary

\[
X_{rkm}\in\{0,1\}
\]

یعنی priority `(r,k)` روی machine `m` فعال است یا نه.

رابطه طبیعی بعداً:

\[
L_rX_{rkm}\le Q_{rkm}\le U_rX_{rkm}
\]

و:

\[
\sum_m X_{rkm}\le1
\]

## سؤال احتمالی: وقتی `Q` داریم چرا `X` هم لازم است؟

چون MILP باید گزاره‌های منطقی زیر را بفهمد:

- آیا priority وجود دارد؟
- آیا setup قبل/بعد آن باید فعال شود؟
- آیا یک window انتخاب شده؟
- آیا sequence arc به آن وصل شود؟
- آیا fixed preparation time باید پرداخت شود؟

شرط منطقی `Q>0` در MILP بدون binary مستقیم قابل استفاده نیست؛ اگر binary را حذف کنیم، عملاً بعداً دوباره مجبور می‌شویم همان متغیر را با اسم دیگری بسازیم.

پس `Q` و `X` دو تصمیم تکراری نیستند:

- `Q`: **چقدر؟**
- `X`: **آیا و کجا؟**

---

## 6.3 Priority active variable اختیاری

\[
Y_{rk}=\sum_m X_{rkm}
\]

می‌تواند expression باشد یا binary صریح.

برای symmetry breaking:

\[
Y_{r,k+1}\le Y_{rk}
\]

یعنی slot 4 بدون slotهای قبلی فعال نشود.

---

## 6.4 Start / End

\[
S_{rk},E_{rk}\ge0
\]

چرا machine index روی Start/End نمی‌گذاریم؟ چون assignment یکتا است؛ هر priority فقط روی یک mixer فعال می‌شود. `S_{rkm}` تعداد variable و linking را بیشتر می‌کند بدون اینکه تصمیم جدیدی اضافه کند.

---

# 7. نکته مهم: Duration با variable quantity هنوز Linear است

اگر:

- `t_cm` = زمان هر batch؛
- `g_c` = gap بین batchها؛
- `f_cm` = fixed time اگر priority فعال باشد؛

آنگاه برای یک priority فعال با quantity `Q`:

\[
d=t_{cm}Q+g_c(Q-X)+f_{cm}X
\]

پس:

\[
d=(t_{cm}+g_c)Q+(f_{cm}-g_c)X
\]

کاملاً linear است.

این نکته مهم است چون نشان می‌دهد variable lot size الزاماً MILP را nonlinear نمی‌کند.

---

# 8. Availability-window variable

\[
Z_{rkmw}\in\{0,1\}
\]

priority روی block `w` از machine `m` اجرا می‌شود.

## چرا Window لازم است اگر Start داریم؟

اگر calendar یک بازه پیوسته باشد، می‌توان formulation ساده‌تر داشت. ولی با downtime یا gap واقعی، feasible time domain چند تکه است:

```text
[0, 900] U [1100, 2000]
```

Start/End تنها کافی نیست که تضمین کند job داخل یکی از این blockهاست. `Z` disjunction را مدل می‌کند.

در CP-SAT می‌توان همین مفهوم را با optional intervalها ساخت؛ در MILP، `Z` فرم شفاف است.

---

# 9. Sequence variable

\[
A_{ijm}\in\{0,1\}
\]

اگر priority `i` بلافاصله قبل از `j` روی mixer `m` باشد.

## چرا sequence را از `k` نمی‌گیریم؟

چون `k` متعلق به operation است، نه machine timeline.

مثلاً این priorityها می‌توانند روی B مخلوط شوند:

```text
RT04-Final slot1
RT03-Final slot2
RT12-Master2 slot1
```

sequence واقعی باید بین همه operationهای assign‌شده روی همان machine تصمیم‌گیری شود.

همچنین setup تابع predecessor واقعی است؛ بنابراین immediate sequence information لازم است.

---

# 10. Shared inventory allocation variable

نسخه پیشنهادی ساده:

\[
U_{fc}\ge0
\]

موجودی اولیه compound `c` که به محصول `f` تخصیص می‌یابد.

\[
\sum_f U_{fc}\le I_c^0
\]

این بهتر از allocation قطعی preprocessing است چون solver می‌تواند shortage/due/fairness را هنگام تخصیص stock ببیند.

## نسخه پیشرفته‌تر

Flow lot/stage-level:

\[
F_{r\rightarrow r'}
\]

برای material provenance و WIP دقیق‌تر است، ولی مدل بزرگ‌تر می‌شود.

پیشنهاد جلسه:

- **Joint allocation را قبول کنیم.**
- جزئیات aggregate vs lot-flow را در constraint-design مرحله بعد انتخاب کنیم.

---

# 11. Shortage variable برای آینده

\[
SHORT_{fh}\ge0
\]

کمبود cumulative محصول `f` تا checkpoint `h`.

حتی اگر امروز فقط end-of-day checkpoint داشته باشیم، تعریف Set `H` مدل را برای چند due داخل روز آماده می‌کند بدون اینکه بعداً Sets را بشکنیم.

---

# 12. WIP: Parameter است یا Variable؟

WIP موجود در لحظه شروع برنامه عمدتاً **state/parameter** است:

```text
quantity, compound, stage, age-ready, QC status, provenance
```

ولی تصمیم درباره مصرف/تخصیص آن می‌تواند variable باشد.

Running operation نیز state دارد:

```text
machine
qty_done
qty_remaining
remaining_time
```

بخش انجام‌شده تصمیم مدل نیست؛ future remaining work وارد optimization می‌شود.

---

# 13. Direct requirements و Rework را چطور جا بدهیم؟

دو راه:

### راه A — pseudo-product

```text
DIRECT:c
REWORK:c
```

ساده برای کد، ولی notation مقاله کمی مصنوعی می‌شود.

### راه B — unified operation set `R`

`R` شامل:

- routed operations `(f,s)`؛
- direct operations؛
- rework operations.

پیشنهاد: **B**، چون تمام schedule variables روی `r` یکسان می‌مانند.

---

# 14. `K_r` چند slot داشته باشد؟

باید upper bound محدود و امن داشته باشیم؛ infinite priority نداریم.

اگر بیشترین مقدار ممکن operation در افق `Q_r^max` و minimum lot `L_r` باشد:

\[
|K_r|\le \left\lfloor\frac{Q_r^{max}}{L_r}\right\rfloor
\]

این یک safe upper bound برای تعداد priority فعال است.

اگر `L_r=1` و demand خیلی بزرگ باشد، model می‌تواند بزرگ شود. بعداً می‌توان:

- tighter slot bounds؛
- symmetry breaking؛
- column/slot generation؛
- rolling horizon

استفاده کرد.

نکته: `K_r` candidate slots است؛ تعداد واقعی active lots با `Y/X` تعیین می‌شود.

---

# 15. چرا مدل فعلی را همان‌طور نگه نداریم؟

مدل current ابتدا quantity را split می‌کند و سپس schedule می‌کند.

مثال:

```text
Demand = 20
min=5
max=10
```

generator ممکن است:

```text
10 + 10
```

بسازد.

ولی calendar ممکن است فقط چهار hole پنج‌تایی داشته باشد؛ در این صورت:

```text
5 + 5 + 5 + 5
```

feasible است ولی `10+10` نیست.

پس fixed partition می‌تواند false infeasibility ایجاد کند.

joint `Q/X/S/E` این انتخاب را داخل optimization می‌برد.

---

# 16. چرا فقط `Q[c,k,m]` را قبول نکنیم؟

این formulation برای مسئله تک‌مرحله‌ای compound scheduling می‌تواند خوب باشد؛ برای این پروژه کامل نیست.

مشکل نمونه:

```text
MS01 -> RT04
MS01 -> RT06
MS01 -> RT11
```

اگر فقط:

\[
Q_{MS01,k,A}=10
\]

داشته باشیم، معلوم نیست:

- چند batch برای RT04 است؛
- چند batch برای RT06 است؛
- چند batch برای RT11 است؛
- کدام downstream lot بعد از aging می‌تواند از آن استفاده کند؛
- due کدام customer flow باید روی تصمیم اثر بگذارد.

پس یا باید allocation/flow variable عظیمی اضافه کنیم، یا از ابتدا operation identity را نگه داریم.

`Q[r,k,m]` همان ایده را با provenance درست حفظ می‌کند.

---

# 17. آیا `Q` باید machine-index داشته باشد؟

دو formulation معتبر داریم.

## Option 1 — quantity machine-indexed

\[
Q_{rkm}
\]

مزیت:

- مطابق پیشنهاد جلسه؛
- quantity و machine یکجا؛
- duration machine-specific مستقیم قابل نوشتن.

عیب:

- برای هر eligible machine quantity variable داریم.

## Option 2 — quantity بدون machine

\[
q_{rk}, X_{rkm}
\]

با linking duration/assignment.

مزیت:

- quantity variable کمتر؛
- مفهوم lot quantity مستقل از machine.

عیب:

- linking duration کمی پیچیده‌تر؛
- product `q*X` نباید ایجاد شود و نیاز به formulation خطی مناسب دارد.

### پیشنهاد برای نسخه اول joint MILP

`Q_{rkm}` را ترجیح می‌دهیم چون linearly machine-specific است و با پیشنهاد جلسه همخوان‌تر است. بعداً اگر model size مسئله شد می‌توان formulation را عوض کرد.

---

# 18. آیا یک Priority می‌تواند روی دو ماشین Split شود؟

پیشنهاد: **نه**.

یک priority باید یک unit اجرایی قابل‌ردیابی باشد:

\[
\sum_m X_{rkm}\le1
\]

اگر quantity نیاز به split دارد، مدل دو slot مختلف فعال می‌کند.

این برای:

- traceability؛
- setup؛
- WIP identity؛
- planner execution؛
- freeze/replanning

خیلی تمیزتر است.

---

# 19. سؤال‌های احتمالی جلسه و جواب کوتاه

### «چرا `r` ساختی؟ چرا همان compound نه؟»
برای حفظ product/stage provenance در shared compounds. `r` فقط shorthand `(product,stage)` است.

### «چرا Q و X هردو؟»
`Q` مقدار است؛ `X` تصمیم منطقی existence/assignment است. setup/window/sequence به binary نیاز دارند.

### «چرا Priority را variable نکردی؟»
Priority identity با candidate slot `k` داده می‌شود؛ active بودن slot variable است. تعداد active priorityها را مدل انتخاب می‌کند.

### «تعداد Priorityها را از قبل تعیین کردی؟»
فقط **حداکثر candidate slots** را می‌دهیم؛ تعداد واقعی active را مدل تعیین می‌کند.

### «چرا sequence از k نمی‌آید؟»
چون k local به operation است؛ sequence global روی هر machine است.

### «چرا Start/End machine-index ندارد؟»
چون هر priority فقط روی یک machine active است؛ یک Start/End کافی است و variable count کمتر می‌شود.

### «Variable lot size مدل را nonlinear نمی‌کند؟»
نه؛ duration برای batch-linear processing + inter-batch gap + fixed setup به شکل affine در Q و X نوشته می‌شود.

### «موجودی مشترک چه می‌شود؟»
بهتر است allocation variable باشد، نه preprocessing order؛ تا solver service/due را همزمان ببیند.

### «پس objective چی؟»
فعلاً تصمیم نمی‌گیریم. اول variable/flow contract را freeze می‌کنیم؛ بعد objective روی state درست ساخته می‌شود.

---

# 20. چیزی که پیشنهاد می‌کنیم فردا واقعاً Freeze شود

حداقل این قرارداد:

```text
Operation identity: r = (product, stage) + direct/rework operations
Candidate priority slot: k
Machine: m
Primary quantity variable: Q[r,k,m]
Activation/assignment: X[r,k,m]
Time: S[r,k], E[r,k]
Availability selection: Z[r,k,m,w]
Machine immediate sequence: A[i,j,m]
Shared-inventory allocation: endogenous decision (exact form later)
Shortage checkpoints: keep set H in the model vocabulary
Priority may not split across machines
```

اگر این بخش تصویب شود، مرحله بعد می‌تواند constraints را خانواده‌به‌خانواده بسازد بدون اینکه دوباره هویت variableها عوض شود.

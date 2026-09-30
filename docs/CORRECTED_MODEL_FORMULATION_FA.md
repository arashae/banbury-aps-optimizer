# مدل ریاضی اصلاح‌شده — زمان‌بندی تولید میکسرهای بنبوری

> **نسخه:** 2.0 — تیرماه ۱۴۰۵  
> **وضعیت:** مرجع نهایی پس از ممیزی کدبیس و مستندات کارخانه  
> **مبنا:** مدل اولیه `m321odel.docx` (اسلات‌محور) ← مدل اصلاح‌شده (کار-محور / Arc-based)

---

## ۰. فلسفه تغییر معماری مدل

مدل اولیه از ساختار **اسلات-محور** ($X_{c,m,p}$, $Q_{c,m,p}$) استفاده می‌کرد. در این ساختار:

- هر ماشین حداکثر ۵۰ جایگاه فرضی (Priority Slot) داشت.
- به ازای هر جایگاه × هر کامپاند × هر ماشین یک متغیر باینری ساخته می‌شد.
- مقایسه دوبه‌دوی زمانی بین تمام اسلات‌ها، بیش از **۲۲,۰۰۰ متغیر باینری** و **۹۰,۰۰۰ قید Big-M** ایجاد می‌کرد.
- تقارن شدید (Symmetry) باعث سردرگمی Branch & Bound و زمان حل نامحدود می‌شد.

مدل اصلاح‌شده از ساختار **کار-محور با ترتیب کمانی (Job-based Arc Formulation)** استفاده می‌کند:

- ابتدا تقاضا به **کارهای مشخص** (Job) با شناسه یکتا، تعداد بچ و مسیر فرآیندی تجزیه می‌شود.
- ترتیب کارها روی هر ماشین با متغیرهای کمان (Arc) مشخص می‌شود.
- قیود پیش‌نیازی و زمان ماند به صورت **خطی ساده** و بدون مقایسه دوبه‌دوی عمومی نوشته می‌شوند.
- نتیجه: ابعاد مدل از ده‌ها هزار متغیر به **صدها متغیر** کاهش یافته و زمان حل از ساعت‌ها به **ثانیه‌ها** رسیده است.

---

## ۱. مجموعه‌ها (Sets)

| نماد | تعریف |
|---|---|
| $\mathcal{J}$ | مجموعه کارهای تولیدی (Jobs)، هر کار با شناسه یکتا $j$ |
| $\mathcal{M} = \{A, B, C\}$ | مجموعه میکسرهای بنبوری |
| $\mathcal{C}$ | مجموعه انواع کامپاندها (≈۶۰ نوع) |
| $\mathcal{P}$ | مجموعه محصولات نهایی (Routes): $\{HRU, HRV, HSU, \ldots\}$ |
| $\mathcal{R}_p$ | مسیر فرآیندی محصول $p$: دنباله مرتب کامپاندها از مرحله ۱ (Master1) تا آخر (Final) |
| $\mathcal{E}_j \subseteq \mathcal{M}$ | مجموعه ماشین‌های مجاز برای کار $j$ |
| $\mathcal{W}_m$ | پنجره‌های زمانی مؤثر (Effective Shift Windows) ماشین $m$ پس از حذف بازه‌های تعمیراتی |
| $\mathcal{P}rec$ | مجموعه یال‌های پیش‌نیازی $(j_{up}, j_{dn})$: کار بالادستی باید قبل از کار پایین‌دستی + زمان ماند تمام شود |
| $\mathcal{H}$ | مجموعه مسترهای سنگین و نیمه‌سنگین از منظر توزین: $\{BHRUX, BHRVX, CHSUX, DIQUX, DIOVX, CJKUX, CIOVX, BHTUX, CIKUX, BINVX, BIRUX, CIQUX\}$ |
| $\mathcal{F}_{sep}$ | کامپاندهای فاینال حساس (اسکورچ): $\{GIKUW, GILUW, GJKVW\}$ |

---

## ۲. پارامترها (Parameters)

### ۲.۱ پارامترهای زمانی

| نماد | واحد | تعریف | منبع مقدار |
|---|---|---|---|
| $H$ | ثانیه | افق برنامه‌ریزی (معمولاً ۸۶۴۰۰ ≈ ۲۴ ساعت) | `scenario.horizon_sec` |
| $mix_{c,m}$ | ثانیه | زمان میکس یک بچ از کامپاند $c$ روی ماشین $m$ | `plant.compounds[c].mix_sec[m]` |
| $gap_c$ | ثانیه | فاصله بین دو بچ متوالی از یک کامپاند (Inter-batch gap) | `plant.rules.default_inter_batch_gap_sec` (پیش‌فرض: ۰) |
| $age_c$ | ثانیه | زمان ماند (Aging) کامپاند $c$ قبل از مصرف در مرحله بعد | `plant.compounds[c].age_after_sec` |
| $\beta_m$ | ثانیه | فاصله بین دو اولویت (Between-priority gap) روی ماشین $m$ | `plant.rules.between_priority_sec` (A:120, B:120, C:300) |
| $setup_{i,j,m}$ | ثانیه | زمان تعویض وابسته به توالی (Sequence-dependent setup) بین کار $i$ و کار $j$ روی ماشین $m$ | محاسبه‌ای؛ شامل $\beta_m$ + جریمه ZFLAP |
| $ZFLAP_m$ | ثانیه | زمان یک بچ تمیزکننده ZFLAP روی ماشین $m$ | `plant.compounds.ZFLAP.mix_sec[m]` (180s) |
| $FCQRW_B$ | ثانیه | زمان یک بچ تمیزکننده FCQRW روی لاین B | `plant.compounds.FCQRW.mix_sec.B` (240s) |
| $sep_{min}$ | ثانیه | حداقل فاصله زمانی بین دو تولید یکسان از $\mathcal{F}_{sep}$ | `plant.rules.special_final_min_separation_sec` (7200s = 120min) |
| $[ws_w, we_w]$ | ثانیه | بازه شروع و پایان پنجره کاری $w \in \mathcal{W}_m$ | `scenario.shifts[m]` پس از حذف `machine_downtime` |

### ۲.۲ پارامترهای ظرفیتی و قواعد

| نماد | تعریف | مقدار |
|---|---|---|
| $Cap_c$ | سقف مجاز بچ در هر لات (اولویت) برای کامپاند $c$ | `lot_limit(c)` — مینیمم سقف قاعده‌ای و ظرفیت فیزیکی شیفت |
| $D_p$ | تقاضای خالص محصول $p$ (بچ فاینال‌معادل) | `scenario.demand_by_product[p]` منهای `usable_inventory` |
| $\alpha_{p,c}$ | ضریب تبدیل مرحله‌ای: چند بچ از کامپاند $c$ برای ۱ بچ فاینال‌معادل محصول $p$ لازم است | `route_stage_coefficients` (مثلاً BHLVX در HTU: ⅓) |
| $release_j$ | زمان آزادسازی (Release time) کار $j$ | `scenario.release_by_compound_sec` |
| $due_j$ | زمان موعد (Due date) کار $j$ | `scenario.due_by_product_sec` یا `default_due_sec` |

### ۲.۳ وزن‌های تابع هدف

| نماد | مقدار پیش‌فرض | تعریف |
|---|---|---|
| $w_{unmet}$ | 10,000,000 | جریمه هر بچ تولیدنشده |
| $w_{tard}$ | 20 | جریمه هر ثانیه دیرکرد |
| $w_{make}$ | 1 | وزن Makespan |
| $w_{setup}$ | 0.05 | وزن زمان تعویض |
| $w_{heavy}$ | 50,000 | جریمه مجاورت دو مستر سنگین |
| $w_{emerg}$ | 200,000 | جریمه تخصیص اضطراری (مثلاً BINVX به C) |

---

## ۳. متغیرهای تصمیم (Decision Variables)

### ۳.۱ متغیرهای اصلی

| نماد | نوع | دامنه | تعریف |
|---|---|---|---|
| $p_j$ | باینری | $\{0, 1\}$ | آیا کار $j$ در برنامه گنجانده شود؟ (اگر اجباری: $p_j = 1$) |
| $x_{j,m}$ | باینری | $\{0, 1\}$ | آیا کار $j$ به ماشین $m$ اختصاص یافته؟ فقط برای $m \in \mathcal{E}_j$ تعریف می‌شود |
| $s_j$ | پیوسته | $[0, H]$ | زمان شروع کار $j$ (ثانیه) |
| $e_j$ | پیوسته | $[0, H]$ | زمان پایان کار $j$ (ثانیه) |
| $\tau_j$ | پیوسته | $\geq 0$ | دیرکرد (Tardiness) کار $j$ |

### ۳.۲ متغیرهای ترتیب کمانی (Arc Variables)

| نماد | نوع | دامنه | تعریف |
|---|---|---|---|
| $arc_{m,i,j}$ | باینری | $\{0, 1\}$ | آیا کار $i$ بلافاصله قبل از کار $j$ روی ماشین $m$ قرار دارد؟ |
| $src_{m,j}$ | باینری | $\{0, 1\}$ | آیا کار $j$ اولین کار روی ماشین $m$ است؟ |
| $snk_{m,j}$ | باینری | $\{0, 1\}$ | آیا کار $j$ آخرین کار روی ماشین $m$ است؟ |
| $use_m$ | باینری | $\{0, 1\}$ | آیا ماشین $m$ اصلاً استفاده شده؟ |

### ۳.۳ متغیرهای انتساب به شیفت

| نماد | نوع | دامنه | تعریف |
|---|---|---|---|
| $z_{j,m,w}$ | باینری | $\{0, 1\}$ | آیا کار $j$ در پنجره کاری $w$ ماشین $m$ قرار گرفته؟ |

### ۳.۴ متغیرهای کمکی

| نماد | نوع | تعریف |
|---|---|---|
| $miss_j$ | باینری | $miss_j = 1 - p_j$؛ آیا کار $j$ تولید نشده؟ |
| $C_{max}$ | پیوسته | Makespan = بیشترین زمان پایان بین تمام کارها |

---

## ۴. تابع هدف (Objective Function)

### ۴.۱ تابع هدف ترکیبی وزنی (Legacy Weighted)

$$\min \quad
  w_{unmet} \sum_{j \in \mathcal{J}} q_j \cdot miss_j
+ w_{tard} \sum_{j \in \mathcal{J}} \tau_j
+ w_{make} \cdot C_{max}
+ w_{setup} \sum_{(m,i,j)} setup_{i,j,m} \cdot arc_{m,i,j}
+ w_{heavy} \sum_{\substack{(m,i,j): m=A \\ c_i \in \mathcal{H}, c_j \in \mathcal{H}}} arc_{m,i,j}
+ w_{emerg} \sum_{\text{emergency}} x_{j,m}
$$

### ۴.۲ تابع هدف سلسله‌مراتبی (Hierarchical / Lexicographic)

در مدل عملیاتی (v5)، بهینه‌سازی در **۱۳ مرحله متوالی** انجام می‌شود. در هر مرحله، مقدار بهینه سطح قبلی به عنوان قید ثابت اضافه شده و سطح بعدی بهینه می‌شود:

| ترتیب | سطح | توضیح |
|---|---|---|
| 1 | $\min \sum shortage_p$ | کمینه‌سازی مجموع کمبود تقاضا (بچ فاینال‌معادل) |
| 2 | $\min \max_p \frac{shortage_p}{D_p}$ | متوازن‌سازی عادلانه کمبود نرمالیزه بین محصولات |
| 3 | $\max Surplus$ | بیشینه‌سازی تولید مازاد مفید (ظرفیت‌پرکنی) |
| 4 | $\min \sum \tau_j$ | کمینه‌سازی مجموع دیرکرد |
| 5 | $\min ShiftExtCost$ | کمینه‌سازی هزینه اضافه‌کاری |
| 6 | $\min \sum EmergAssign$ | کمینه‌سازی تخصیص‌های اضطراری |
| 7 | $\min ContaminationViol$ | کمینه‌سازی نقض آلودگی C |
| 8 | $\min WeighingRelief$ | کمینه‌سازی نقض قاعده توزین |
| 9 | $\min HeavyAdjacency$ | کمینه‌سازی مجاورت مسترهای سنگین |
| 10 | $\min BaselineMachineChanges$ | کمینه‌سازی تغییر ماشین نسبت به برنامه قبلی |
| 11 | $\min BaselineDeviation$ | کمینه‌سازی انحراف زمان شروع از برنامه قبلی |
| 12 | $\min \sum setup$ | کمینه‌سازی مجموع زمان تعویض |
| 13 | $\min C_{max}$ | کمینه‌سازی Makespan |

---

## ۵. قیدها (Constraints)

---

### قید ۱: حضور کار و انتساب ماشین

**هر کار یا تولید می‌شود یا به طور صریح از برنامه خارج می‌شود:**

$$p_j + miss_j = 1 \quad \forall j \in \mathcal{J} \tag{1a}$$

> اگر کار اجباری ($mandatory$) باشد: $miss_j = 0$ ← $p_j = 1$

**اگر کار تولید شود، دقیقاً به یک ماشین مجاز اختصاص می‌یابد:**

$$\sum_{m \in \mathcal{E}_j} x_{j,m} = p_j \quad \forall j \in \mathcal{J} \tag{1b}$$

> **اصلاح نسبت به مدل اولیه:** در مدل اولیه از ساختار $Q_{c,m,p} \leq M \cdot X_{c,m,p}$ با Big-M نامحدود استفاده می‌شد. اکنون تعداد بچ ($q_j$) به عنوان **پارامتر قطعی** در مرحله تولید کار (Job Generation) تعیین شده و متغیر تصمیم از «چند بچ» به «آیا تولید شود؟ و روی کدام ماشین؟» تغییر یافته است.

---

### قید ۲: محاسبه مدت‌زمان هر کار (Duration)

**زمان پایان = زمان شروع + مدت‌زمان پردازش روی ماشین اختصاص‌یافته:**

$$e_j = s_j + \sum_{m \in \mathcal{E}_j} d_{j,m} \cdot x_{j,m} \quad \forall j \in \mathcal{J} \tag{2}$$

که در آن مدت‌زمان هر کار $j$ با $q_j$ بچ از کامپاند $c_j$ روی ماشین $m$ برابر است با:

$$d_{j,m} = q_j \cdot mix_{c_j, m} + \max(0,\; q_j - 1) \cdot gap_{c_j} + \delta_{j,m} \tag{2'}$$

اجزای فرمول:
- $q_j \cdot mix_{c_j, m}$: زمان خالص میکس تمام بچ‌ها
- $\max(0, q_j - 1) \cdot gap_{c_j}$: فاصله بین بچ‌ها (**اصلاح Off-by-one**: برای $Q$ بچ، $Q-1$ وقفه وجود دارد، نه $Q$ بار)
- $\delta_{j,m}$: زمان تمیزکاری الزامی ادغام‌شده در همان کار:

$$\delta_{j,m} = \begin{cases}
FCQRW_B & \text{اگر } c_j \in \{CCQRW, CKUW\} \text{ و } m = B \\
ZFLAP_C & \text{اگر } c_j \in \{AHSUW, AHTUW\} \text{ و } m = C \\
0 & \text{در غیر این صورت}
\end{cases}$$

> **اصلاح نسبت به مدل اولیه:** (الف) باگ Off-by-one با فرمول $\max(0, q_j-1)$ رفع شد. (ب) بچ‌های تمیزکننده الزامی (FCQRW قبل از CCQRW/CKUW، و ZFLAP بعد از AHSUW/AHTUW) به عنوان جزئی از مدت‌زمان همان کار ادغام شده‌اند و نیاز به اسلات مجزا ندارند. این کار **باگ بن‌بست پایان شیفت (قید ۱۶ و ۱۸ اولیه) را به طور قطعی رفع می‌کند.**

---

### قید ۳: زمان‌های شروع و پایان فقط برای کارهای فعال

$$s_j \leq H \cdot p_j \quad \forall j \tag{3a}$$

$$e_j \leq H \cdot p_j \quad \forall j \tag{3b}$$

$$s_j \geq release_j \cdot p_j \quad \forall j \tag{3c}$$

> اگر کار تولید نشود ($p_j = 0$): $s_j = e_j = 0$.

---

### قید ۴: انتساب به پنجره کاری مؤثر (Shift Window)

**هر کار باید کاملاً در یک پنجره کاری مؤثر جای بگیرد:**

$$\sum_{w \in \mathcal{W}_m} z_{j,m,w} = x_{j,m} \quad \forall j, \forall m \in \mathcal{E}_j \tag{4a}$$

$$s_j \geq ws_w - M_s(1 - z_{j,m,w}) \quad \forall j, m, w \tag{4b}$$

$$e_j \leq we_w + M_e(1 - z_{j,m,w}) \quad \forall j, m, w \tag{4c}$$

که $M_s$ و $M_e$ برابرند با:

$$M_s = H + d_{j,m}, \qquad M_e = H + d_{j,m}$$

> **اصلاح نسبت به مدل اولیه:** بازه‌های تعمیرات (Hard Downtime) **قبل از حل مدل** از تقویم ماشین حذف شده و پنجره‌های مؤثر ساخته می‌شوند. بدین ترتیب نیازی به قیود $Y1/Y2$ و Big-M‌های مبهم نیست. مدل اولیه فقط برای یک بازه تعمیرات کار می‌کرد و با دو بازه Infeasible می‌شد.

---

### قید ۵: ترتیب کارها روی هر ماشین (Arc-based Sequencing)

**ساختار گراف جریان (Network Flow) برای ترتیب کارها:**

$$src_{m,j} + \sum_{i \neq j} arc_{m,i,j} = x_{j,m} \quad \forall j, m \tag{5a — ورودی}$$

$$snk_{m,j} + \sum_{k \neq j} arc_{m,j,k} = x_{j,m} \quad \forall j, m \tag{5b — خروجی}$$

$$\sum_j src_{m,j} = use_m \quad \forall m \tag{5c — اولین کار}$$

$$\sum_j snk_{m,j} = use_m \quad \forall m \tag{5d — آخرین کار}$$

$$arc_{m,i,j} \leq x_{i,m} \quad \forall m,i,j \tag{5e}$$

$$arc_{m,i,j} \leq x_{j,m} \quad \forall m,i,j \tag{5f}$$

> **اصلاح نسبت به مدل اولیه:** به جای ۵۰ اسلات فرضی با تقارن شدید، ترتیب کارها با متغیرهای کمانی مشخص می‌شود. هر گراف ماشین یک زنجیره خطی بدون تقارن ساختاری است.

---

### قید ۶: فاصله زمانی و تعویض وابسته به توالی (Sequence-dependent Setup)

**اگر کار $j$ بلافاصله بعد از کار $i$ روی ماشین $m$ قرار بگیرد:**

$$s_j \geq e_i + setup_{i,j,m} - M_{ij}(1 - arc_{m,i,j}) \quad \forall m, i, j: i \neq j \tag{6}$$

$$M_{ij} = H + setup_{i,j,m} + d_{i,m}$$

تابع زمان تعویض:

$$setup_{i,j,m} = \beta_m + extra_{i,j,m}$$

$$extra_{i,j,m} = \begin{cases}
2 \times ZFLAP_m & \text{اگر } m=B \text{ و } type(c_j) \in Master \text{ و } type(c_i) \in \{Final, Rework\} \\
0 & \text{در غیر این صورت}
\end{cases}$$

> **اصلاح نسبت به مدل اولیه:** (الف) زمان تعویض وابسته به توالی $(i \to j)$ است، نه ثابت برای ماشین. (ب) الزام ۲ بچ ZFLAP بین Final/Rework→Master روی B به صورت setup اضافی ادغام شده و **باگ دور زدن اسلات غیرمجاور (قید ۱۵ اولیه) رفع شده است.** (ج) فاصله زمانی عملاً تراکم برنامه را تضمین می‌کند و مشکل «خالی ماندن ماشین در وسط روز» (قید ۳ اولیه) را حل می‌کند.

---

### قید ۷: پیش‌نیازی و زمان ماند ۸ ساعته (Precedence & Aging)

**هر یال پیش‌نیازی $(j_{up}, j_{dn}) \in \mathcal{P}rec$:**

$$p_{dn} \leq p_{up} \tag{7a — حضور}$$

$$s_{dn} \geq e_{up} + age_{c_{up}} - M_{prec}(1 - p_{dn}) \tag{7b — زمان‌بندی}$$

$$M_{prec} = H + age_{c_{up}} + 1$$

مقدار $age_{c_{up}}$:
- برای کامپاندهای Master و Final: **۲۸,۸۰۰ ثانیه** (= ۸ ساعت)
- برای کامپاندهای Line Rework و Cleaner: **۰ ثانیه**

> **اصلاح نسبت به مدل اولیه:** به جای مقایسه دوبه‌دوی عمومی ($Z\_age$) با ۲۲,۰۰۰ متغیر باینری و ۹۰,۰۰۰ قید Big-M، هر کار دقیقاً به یال‌های پیش‌نیازی مشخص خود متصل است. تعداد قیود: برابر **تعداد یال‌ها** (معمولاً ۲۰ تا ۵۰ قید)، نه حاصل‌ضرب تمام اسلات‌ها.

---

### قید ۸: فاصله حداقلی ۱۲۰ دقیقه‌ای بین کامپاندهای حساس

**برای هر جفت لات متوالی از یک کامپاند حساس $c \in \mathcal{F}_{sep}$:**

$$s_{j_{k+1}} \geq e_{j_k} + sep_{min} - M_{sep}(1 - p_{j_{k+1}}) \tag{8}$$

$$M_{sep} = H + sep_{min} + 1$$

**شامل:** $GIKUW$، $GILUW$، $GJKVW$ — حداکثر ۸ بچ در هر لات؛ در صورت نیاز به بیشتر، حداقل ۷,۲۰۰ ثانیه بین اتمام لات قبلی و شروع لات بعدی

> **اصلاح نسبت به مدل اولیه:** اکنون فاصله‌گذاری به صورت **ترتیبی بین لات‌ها** اعمال می‌شود (نه فقط سقف بچ)، دقیقاً مطابق الزام سند کویرتایر.

---

### قید ۹: Makespan

$$C_{max} \geq e_j \quad \forall j \in \mathcal{J} \tag{9}$$

---

### قید ۱۰: دیرکرد (Tardiness)

**برای کارهای دارای موعد تحویل:**

$$\tau_j \geq e_j + age_{c_j} - due_j - M_\tau(1 - p_j) \quad \forall j: due_j \neq \varnothing \tag{10}$$

$$M_\tau = H + age_{c_j} + 1$$

**برای کارهای بدون موعد:** $\tau_j = 0$

---

## ۶. قیدهای عملیاتی کارخانه (Factory-specific Constraints)

---

### قید ۱۱: مجاز بودن ماشین برای هر کامپاند (Machine Eligibility)

این قید **قبل از ساخت مدل** اعمال می‌شود: متغیر $x_{j,m}$ فقط برای $m \in \mathcal{E}_j$ تعریف می‌شود.

| قاعده | پیاده‌سازی |
|---|---|
| لاین A: فاینال تولید نمی‌شود | $\forall j: type(c_j) = Final \Rightarrow A \notin \mathcal{E}_j$ |
| Process Rework فقط روی A | $\forall j: c_j \in \{EIQUX, EJKVX\} \Rightarrow \mathcal{E}_j = \{A\}$ |
| BHLVX فقط روی A | $\forall j: c_j = BHLVX \Rightarrow \mathcal{E}_j = \{A\}$ |
| CQR و ۹۰۰ فقط روی B | $\forall j: type(c_j) \in \{CQR, 900\} \Rightarrow \mathcal{E}_j = \{B\}$ |
| C فقط ۴ کامپاند + ریورک خط + اضطراری BINVX | $\mathcal{E}_j \ni C$ فقط اگر $c_j \in \{CHSUX, CJKUX, DHSUW, DJKUW\} \cup \{AHSUW, AHTUW, ZJKUW, ZJKVW\}$ یا $c_j = BINVX$ با فلگ اضطراری |
| B: امکان DJKUW و DHSUW | $\mathcal{E}_j \ni B$ اگر $c_j \in \{DJKUW, DHSUW\}$ |
| ریورک خط روی B فقط با فلگ اضطراری | $\mathcal{E}_j \ni B$ اگر $c_j \in$ Line Rework و `allow_emergency_line_rework_on_b = true` |

---

### قید ۱۲: سقف تعداد بچ هر لات (Lot Capacity)

**تعداد بچ هر کار نباید از سقف مجاز تجاوز کند:**

$$q_j \leq Cap_{c_j} \quad \forall j \in \mathcal{J} \tag{12}$$

سقف‌های خاص (از `plant.yaml`):

| کامپاند | سقف (بچ / لات) |
|---|---|
| $BHLVX$ | ۱۱ |
| $CIKUX$ | ۲۰ |
| $DIKUX$ | ۲۰ |
| $GIKUW, GILUW, GJKVW$ | ۸ |
| فاینال‌ها (پیش‌فرض) | ۶۰ |
| ریورک خط (پیش‌فرض) | ۳۰ |
| سایر | $\min\left(\text{Rule Limit},\; \left\lfloor \frac{\text{Shift Length}}{mix + gap} \right\rfloor\right)$ |

> **اصلاح نسبت به مدل اولیه:** سقف برای هر کامپاند **جداگانه** و با در نظر گرفتن ظرفیت فیزیکی ماشین محاسبه شده؛ نه با Big-M موهومی.

---

### قید ۱۳: عدم تولید متوالی مسترهای سنگین روی لاین A

**برای هر دو کار متوالی $(i, j)$ روی ماشین A، اگر هر دو سنگین باشند، جریمه سنگین اعمال می‌شود:**

$$\text{obj}(arc_{A,i,j}) \mathrel{+}= w_{heavy} \quad \text{اگر } c_i \in \mathcal{H} \text{ و } c_j \in \mathcal{H} \tag{13}$$

> **توضیح:** این یک قید نرم (Soft Constraint) است. اگر ناگزیر به تولید متوالی دو مستر سنگین باشد، جریمه ۵۰,۰۰۰ واحدی اعمال شده و سالور سعی می‌کند یک Master2 بین آن‌ها قرار دهد. در مدل سلسله‌مراتبی، این جریمه در سطح ۹ بهینه می‌شود.

---

### قید ۱۴: نسبت‌های مصرف BHLVX

**کامپاند BHLVX ماده اولیه مشترک سه محصول با نسبت‌های مختلف است:**

$$\alpha_{HTU, BHLVX} = \frac{1}{3}, \quad \alpha_{IRU, BHLVX} = \frac{2}{3}, \quad \alpha_{ILU, BHLVX} = \frac{1}{2}$$

این نسبت‌ها در مرحله **تولید کار** (Job Generation) اعمال می‌شوند:

$$q_{BHLVX}^{HTU} = \left\lceil \frac{1}{3} \cdot D_{HTU} \right\rceil, \quad q_{BHLVX}^{IRU} = \left\lceil \frac{2}{3} \cdot D_{IRU} \right\rceil, \quad q_{BHLVX}^{ILU} = \left\lceil \frac{1}{2} \cdot D_{ILU} \right\rceil$$

> پس از کسر موجودی اولیه و تجمیع تقاضا از سه مسیر.

---

### قید ۱۵: ادغام شستشوی ZFLAP بین Final/Rework→Master روی لاین B

**زمان ستاپ بین کار $i$ (Final یا Rework) و کار $j$ (هر نوع Master) روی لاین B شامل ۲ بچ ZFLAP:**

$$setup_{i,j,B} = \beta_B + 2 \times ZFLAP_B \quad \text{اگر } type(c_i) \in \{Final, Rework\} \text{ و } type(c_j) \in \{Master\} \tag{15}$$

مقدار: $120 + 2 \times 180 = 480$ ثانیه

> **اصلاح نسبت به مدل اولیه:** در فرمول اولیه فقط $p$ و $p+1$ چک می‌شد. اگر بین Final و Master یک اسلات خالی یا ریورک می‌نشست، الزام ZFLAP دور زده می‌شد. اکنون **هر کمان مستقیم** $(i,j)$ با این شرط، setup واقعی را شامل می‌شود.

---

### قید ۱۶: ادغام شستشوی FCQRW قبل از CCQRW و CKUW روی لاین B

**زمان تمیزکاری به عنوان جزئی از مدت کار ادغام شده (قید ۲):**

$$d_{j,B} \mathrel{+}= FCQRW_B \quad \text{اگر } c_j \in \{CCQRW, CKUW\} \tag{16}$$

مقدار اضافه: ۲۴۰ ثانیه

> **اصلاح نسبت به مدل اولیه:** (الف) مدل اولیه این قید را به اشتباه روی لاین A نوشته بود؛ در حالی که CQR و ۹۰۰ **فقط روی B** تولید می‌شوند. (ب) با ادغام در مدت‌زمان کار، مشکل «بن‌بست شروع شیفت» ($p=1$ بدون $p-1$ برای شستشو) **کاملاً حل شده است.**

---

### قید ۱۷: ادغام شستشوی ZFLAP بعد از AHSUW/AHTUW روی لاین C

**زمان تمیزکاری به عنوان جزئی از مدت کار ادغام شده (قید ۲):**

$$d_{j,C} \mathrel{+}= ZFLAP_C \quad \text{اگر } c_j \in \{AHSUW, AHTUW\} \tag{17}$$

مقدار اضافه: ۱۸۰ ثانیه

> **اصلاح نسبت به مدل اولیه:** در فرمول اولیه، شستشوی ZFLAP به عنوان یک اسلات جداگانه بعد از کار نوشته شده بود. اگر کار در ساعات پایانی شیفت تولید می‌شد و زمان برای اسلات شستشو نبود، مدل Infeasible می‌شد. **با ادغام، این مشکل به طور قطعی حل شده است.**

---

### قید ۱۸: سقف ریورک خط (Line Rework 30% Cap)

**مجموع کامپاند ریورک خط نباید از ۳۰٪ مجموع (موجودی + تولید) کامپاند اصلی تجاوز کند:**

$$\sum_{j: c_j = rework} q_j \leq \left\lfloor 0.30 \times \left( Inv_{main} + \sum_{j: c_j = main} q_j \right) \right\rfloor \tag{18}$$

| ریورک خط | کامپاند اصلی (Final) |
|---|---|
| ZHRVW | GHRVW |
| AHSUW | GHSUW |
| AHTUW | GHTUW |
| ZJKUW | GJKUW |
| ZJKVW | GJKVW |
| ZITVW | نامشخص (مستند نشده) |

> این قید **قبل از ساخت مدل** اعمال شده و تقاضای ریورک Cap می‌شود.

---

## ۷. خلاصه اصلاحات مدل

| # | قید اولیه | عیب | اصلاح |
|---|---|---|---|
| 1 | Batch & Activation | Big-M بدون سقف فیزیکی | حذف Big-M؛ تعداد بچ به پارامتر تبدیل شد |
| 2 | One Compound per Slot | تقارن ۹,۰۰۰+ متغیره | معماری کمانی بدون اسلات فرضی |
| 3 | Sequential Slot Activation | بیکاری بدون جریمه | Makespan و setup در تابع هدف ← تراکم خودکار |
| 4 | Completion Time | Off-by-one در فاصله بین بچ | $\max(0, Q-1) \times gap$ |
| 5 | Changeover Time | ثابت برای ماشین | وابسته به توالی $(i \to j)$ |
| 6 | Inventory Availability | دوباره‌شماری بین ماشین‌ها | جریان ماده مستقیم با تخصیص مبدا-مقصد |
| 7 | Initial Inventory Aging | عدم رهگیری مصرف | ادغام در قیود پیش‌نیازی |
| 8 | Aging Delay 8h | ۲۲,۰۰۰ باینری و ۹۰,۰۰۰ قید Big-M | ≈۵۰ قید خطی ساده پیش‌نیازی |
| 9 | Deducting Consumption | دور منطقی و پیچیدگی | حذف $Z\_use$؛ ادغام در جریان ماده |
| 10 | Hard Downtime | فقط یک بازه تعمیرات | پنجره‌های مؤثر قبل از حل |
| 11 | Soft Downtime | نقض رایگان | جریمه به ازای هر کار/ثانیه |
| 12 | CIKUX+DIKUX cap | جمع اشتباه در یک قید | سقف تفکیکی هر کامپاند |
| 13 | BHLVX cap | درست ولی بدون سقف فیزیکی | ادغام با ظرفیت ماشین |
| 14 | Final cap B (60) | درست | بدون تغییر |
| 15 | 2 ZFLAP Final→Master | دور زدن با اسلات واسط | ادغام در setup وابسته به توالی |
| 16 | FCQRW before CCQRW/CKUW | بن‌بست $p=1$ + ماشین اشتباه | ادغام در مدت‌زمان کار روی B |
| 17 | Rework on B | سقف ۳۰٪ اعمال نشده | Cap قبل از ساخت مدل |
| 18 | ZFLAP after AHSUW/AHTUW | بن‌بست پایان شیفت | ادغام در مدت‌زمان کار روی C |

---

## ۸. ابعاد مدل — مقایسه

| شاخص | مدل اولیه (اسلات‌محور) | مدل اصلاح‌شده (کمانی) |
|---|---|---|
| متغیرهای باینری | ≈ ۹,۰۰۰ + ۲۲,۰۰۰ ($Z\_age$) | ≈ ۲۰۰–۸۰۰ |
| قیدهای Big-M | ≈ ۹۰,۰۰۰ | ≈ ۵۰۰–۲,۰۰۰ |
| تقارن ساختاری | شدید (۵۰ اسلات معادل) | صفر |
| زمان حل (سناریو معمول) | ۳۰+ دقیقه یا Timeout | ≈ ۱–۳۰ ثانیه |
| قابلیت گسترش | بسیار محدود | خطی با تعداد کارها |

---

## ۹. نگاشت به کدبیس پروژه

| مفهوم مدل | فایل / تابع کدبیس |
|---|---|
| مجموعه‌ها و پارامترها | [`plant.yaml`](../plant.yaml) + [`scenario_template.yaml`](../scenario_template.yaml) |
| تولید کار (Job Generation) + پیش‌نیازی | [`banbury_aps/core.py :: generate_jobs()`](../banbury_aps/core.py) |
| ماشین‌های مجاز | [`banbury_aps/core.py :: eligible_machines()`](../banbury_aps/core.py) |
| سقف تعداد بچ | [`banbury_aps/core.py :: lot_limit()`](../banbury_aps/core.py) |
| مدت‌زمان کار | [`banbury_aps/core.py :: machine_duration()`](../banbury_aps/core.py) |
| زمان تعویض وابسته به توالی | [`banbury_aps/core.py :: transition_setup()`](../banbury_aps/core.py) |
| مدل MILP وزنی (Arc-based) | [`banbury_aps/milp.py :: solve()`](../banbury_aps/milp.py) |
| مدل MILP سلسله‌مراتبی ۱۳ سطحی | [`banbury_aps/milp_v5.py :: solve()`](../banbury_aps/milp_v5.py) |
| پنجره‌های مؤثر (حذف Downtime) | [`banbury_aps/preprocess.py :: effective_shifts()`](../banbury_aps/preprocess.py) |
| ظرفیت پیوسته و اضافه‌کاری | [`banbury_aps/capacity_policy.py`](../banbury_aps/capacity_policy.py) |
| اعتبارسنجی مستقل نتایج | [`banbury_aps/validation.py :: validate_result()`](../banbury_aps/validation.py) |
| موتور ابتکاری (Gap-insertion) | [`banbury_aps/heuristic.py :: heuristic_solve()`](../banbury_aps/heuristic.py) |
| جستجوی محلی و LNS | [`banbury_aps/local_search.py`](../banbury_aps/local_search.py) + [`banbury_aps/lns.py`](../banbury_aps/lns.py) |

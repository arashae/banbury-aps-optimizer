# برگه تصمیم جلسه — Sets / Indices / Parameters / Decision Variables

> این فایل برای تثبیت تصمیم‌ها بعد از نوشتن دور اول constraints است. بازخورد جلسه 2026-09-25 نشان داد که بعضی متغیرها/پارامترها فقط هنگام نوشتن محدودیت‌ها قابل نهایی‌کردن‌اند؛ بنابراین ستون «تصمیم جلسه» باید بعد از constraint review پر شود، نه قبل از آن.

## A. هویت مسئله

| ID | تصمیم | پیشنهاد فعلی | تصمیم جلسه | توضیح/Owner |
|---|---|---|---|---|
| FND-01 | واحد پایه schedule | operation `r=(product,stage)` |  |  |
| FND-02 | compound-only identity کافی است؟ | خیر |  | stage/provenance گم می‌شود |
| FND-03 | Direct/Rework داخل unified operation set `R` باشند؟ | بله |  |  |
| FND-04 | Priority یک lot identity است یا sequence position؟ | lot identity |  | sequence جدا |
| FND-04A | Master1/Master2/Final stage مستقل باشند؟ | بله، داخل `r=(product,stage)` |  | compound code به تنهایی کافی نیست |

## B. Sets / Indices

| ID | تصمیم | پیشنهاد فعلی | تصمیم جلسه | توضیح |
|---|---|---|---|---|
| FND-05 | `M` | A/B/C |  |  |
| FND-06 | `C` | همه compoundها |  |  |
| FND-07 | `F` | final demanded products |  |  |
| FND-08 | `S_f` | route stages product `f` |  |  |
| FND-09 | `R` | routed + direct + rework operations |  |  |
| FND-10 | `K_r` | candidate lot/priority slots |  |  |
| FND-11 | `W_m` | continuous availability blocks after downtime |  |  |
| FND-12 | `H` | demand/service checkpoints |  | EOD + در صورت نیاز recovery checkpoints |
| FND-13 | WIP lot set | در production model lot-level |  |  |
| FND-13A | route predecessor representation | sparse arc set `A^R ⊂ R×R` |  | جایگزین predecessor matrix مبهم |
| FND-13B | shift/reporting set `V` | داشته باشیم، ولی index اصلی Q نباشد |  | از روی S/E قابل گزارش است |

## C. Quantity / assignment variables

| ID | تصمیم | پیشنهاد فعلی | تصمیم جلسه | توضیح |
|---|---|---|---|---|
| FND-14 | quantity variable | `Q[r,k,m]` |  |  |
| FND-15 | notation بازشده | `q[f,s,k,m]` معادل Q |  |  |
| FND-16 | activation/assignment binary | `X[r,k,m]` |  |  |
| FND-17 | active-lot binary | `Y[r,k]=sum_m X` |  | explicit یا expression؟ |
| FND-18 | یک priority روی بیش از یک mixer؟ | خیر |  |  |
| FND-19 | quantity integer؟ | بله، batch discrete |  |  |

## D. Lot-size contract

| ID | تصمیم | پیشنهاد فعلی | تصمیم جلسه | داده لازم |
|---|---|---|---|---|
| FND-20 | min lot | `L_r` یا `L_rm` |  | آیا machine-dependent است؟ |
| FND-21 | max lot | `U_r` یا `U_rm` |  |  |
| FND-22 | min/max machine-dependent؟ | فقط اگر plant واقعاً چنین محدودیتی دارد |  |  |
| FND-23 | تعداد candidate slots | از `Qmax/L` bound شود |  | Qmax |
| FND-24 | symmetry breaking | slotهای اول قبل از slotهای بعدی فعال شوند |  |  |

## E. Time / calendar variables

| ID | تصمیم | پیشنهاد فعلی | تصمیم جلسه | توضیح |
|---|---|---|---|---|
| FND-25 | start/end | `S[r,k], E[r,k]` |  |  |
| FND-26 | start/end machine-indexed؟ | خیر |  | assignment یکتاست |
| FND-27 | availability selection | `Z[r,k,m,w]` |  | برای calendar چندتکه |
| FND-28 | touching windows | continuous block |  |  |
| FND-29 | positive gap/downtime | hard unavailable |  |  |
| FND-30 | overtime/extension | usage-based continuous accounting |  | تصمیم بعدی constraint/policy |
| FND-30A | service horizon | `H_service` مستقل |  | مثلاً EOD=24h |
| FND-30B | scheduling/look-ahead horizon | `H_plan ≥ H_service` |  | مثلاً 32h؛ نیاز به تصمیم کارخانه |
| FND-30C | تقاضای امروز بعد از EOD قابل دنبال‌کردن باشد؟ | بله؛ exact recovery area + checkpoint report |  | shortage 24h حفظ می‌شود |

## F. Sequence / setup

| ID | تصمیم | پیشنهاد فعلی | تصمیم جلسه | توضیح |
|---|---|---|---|---|
| FND-31 | immediate predecessor variable | `A[i,j,m]` |  | setup-dependent sequence |
| FND-32 | sequence را از priority index k بگیریم؟ | خیر |  | k local identity است |
| FND-33 | setup تابع compound pair + machine؟ | بله، حداقل `setup[c,c',m]` |  | feedback استاد |
| FND-33A | setup ممکن است class/stage-dependent باشد؟ | Needs data |  | heavy transition بررسی شود |

## G. Inventory / material flow

| ID | تصمیم | پیشنهاد فعلی | تصمیم جلسه | توضیح |
|---|---|---|---|---|
| FND-34 | shared inventory allocation | endogenous decision |  |  |
| FND-35 | allocation ساده یا stage-flow | flow/provenance برای core formulation |  |  |
| FND-36 | material provenance لازم است؟ | برای WIP/shared routes بله |  |  |
| FND-37 | downstream مصرف جزئی upstream را می‌تواند شروع کند؟ | Needs plant decision |  | process owner |
| FND-38 | aging از پایان priority یا batch/sublot؟ | Needs plant decision |  | process owner |
| FND-38A | predecessor information لازم است؟ | بله، به شکل `A^R` |  | flow constraint بدون آن route را نمی‌شناسد |
| FND-38B | conversion coefficient convention | `a_uv = upstream batches / downstream batch` |  | واحد باید plant-confirm شود |
| FND-38C | demand مصنوعی برای M1/M2 بسازیم؟ | خیر |  | upstream از Final demand + flow ناشی شود |

## H. Demand / service vocabulary

| ID | تصمیم | پیشنهاد فعلی | تصمیم جلسه | توضیح |
|---|---|---|---|---|
| FND-39 | demand parameter | `D[f,h]` cumulative |  |  |
| FND-40 | current EOD فقط یا checkpoints داخل روز؟ | Set H را نگه داریم |  |  |
| FND-41 | shortage variable | `SHORT[f,h]` |  | objective later |
| FND-42 | customer/order level لازم است؟ | فقط اگر داده due چندگانه وجود دارد |  |  |
| FND-42A | late recovery metric | `∫[H_service,H_plan] SHORT_f(t) dt` در واحد batch-second |  | checkpoint sum فقط linearization/report approximation است |
| FND-42B | جای recovery در hierarchy | reviewed default: بعد از fairness؛ plant decision باز است |  | مرجع `RECOVERY_OBJECTIVE_V4_FA.md` |

## I. WIP / replanning state

| ID | تصمیم | پیشنهاد فعلی | تصمیم جلسه | توضیح |
|---|---|---|---|---|
| FND-43 | WIP identity | persistent lot-level |  |  |
| FND-44 | running job fields | machine, qty_done, qty_remaining, remaining_time |  |  |
| FND-45 | completed work | تبدیل به state/inventory، نه future decision |  |  |
| FND-46 | frozen work | hard state |  |  |
| FND-47 | flexible baseline | penalty/stability decision later |  | objective later |
| FND-47A | heavy weighing 2h | فقط Heavy Master1 اگر weighing_done=false |  | به release time اضافه شود |
| FND-47B | Master2 weighing lead | صفر مگر process owner خلافش را بگوید |  | feedback جلسه |

## J. Shift/output contract

| ID | تصمیم | پیشنهاد فعلی | تصمیم جلسه | توضیح |
|---|---|---|---|---|
| FND-48 | Q shift-indexed باشد؟ | خیر |  | زمان دقیق S/E کافی است |
| FND-49 | خروجی shift label داشته باشد؟ | بله |  | از S/E و intervalهای V استخراج شود |
| FND-50 | مدل نوع شیفت را انتخاب کند؟ | فقط اگر شرکت این تصمیم را به APS می‌دهد |  | در آن صورت `SHIFT_MODE[o]` لازم است |
| FND-51 | normal/overlap/cooperation contract | Needs plant definition |  | option boundaries/costs لازم است |

## K. Big-M contract

| ID | تصمیم | پیشنهاد فعلی | تصمیم جلسه | توضیح |
|---|---|---|---|---|
| FND-52 | Big-M global/infinite | رد |  |  |
| FND-53 | pair-specific M | بله، از LB/UB زمانی |  | `UB(E_i)+setup-LB(S_j)` |
| FND-54 | time bound preprocessing | اجباری |  | برای size/numerics |

## L. مواردی که عمداً Final نمی‌شوند

| موضوع | دلیل تعویق |
|---|---|
| ترتیب کامل objective | جای recovery/fairness هنوز plant sign-off می‌خواهد |
| surplus utility | نیاز به objective-policy جلسه بعد |
| fairness formula | نیاز به planner/service decision |
| Heavy/Master-2 machine scope | plant rule هنوز unresolved |
| exact solver backend نهایی | formulation اول باید freeze شود |
| CP-SAT / MILP / decomposition | بعد از model-size estimate |
| partial upstream consumption | نیاز به process semantics |
| shift-mode options | نیاز به تعریف دقیق شرکت |

## M. خروجی اجباری پایان constraint review

باید بتوان این جمله را بدون ابهام نوشت:

> «در مدل Banbury APS، هر priority یک lot مستقل از یک operation مشخص `(product,stage)` است. تعداد batch و mixer آن به‌صورت joint از طریق `Q[r,k,m]`/`X[r,k,m]` تعیین می‌شود؛ sequence و setup به predecessor واقعی وابسته‌اند؛ route با یال‌های صریح `A^R` و flow material مدل می‌شود؛ Final demand در افق سرویس سنجیده می‌شود ولی schedule می‌تواند در افق look-ahead ادامه یابد تا shortage دیررس را هرچه زودتر جبران کند؛ و shift از زمان‌بندی قابل استخراج است مگر اینکه انتخاب نوع shift خودش تصمیم مدل باشد.»

مرجع محدودیت‌های دور اول: `docs/MODEL_CONSTRAINTS_DRAFT_2026_09_25_FA.md`.

مرجع semantics دقیق recovery بعد از code review: `docs/RECOVERY_OBJECTIVE_V4_FA.md`.

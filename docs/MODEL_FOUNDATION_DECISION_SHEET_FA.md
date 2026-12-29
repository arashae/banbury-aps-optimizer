# برگه تصمیم جلسه — Sets / Indices / Parameters / Decision Variables

> این فایل برای پرکردن در جلسه است. هر تصمیم باید به یکی از حالت‌های **Accepted / Rejected / Needs data** برسد تا بعداً مدل از روی توافق شفاهی دوباره تغییر نکند.

## A. هویت مسئله

| ID | تصمیم | پیشنهاد فعلی | تصمیم جلسه | توضیح/Owner |
|---|---|---|---|---|
| FND-01 | واحد پایه schedule | operation `r=(product,stage)` |  |  |
| FND-02 | compound-only identity کافی است؟ | خیر |  |  |
| FND-03 | Direct/Rework داخل unified operation set `R` باشند؟ | بله |  |  |
| FND-04 | Priority یک lot identity است یا sequence position؟ | lot identity |  |  |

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
| FND-12 | `H` | demand checkpoints، حتی اگر فعلاً فقط EOD باشد |  |  |
| FND-13 | WIP lot set | در production model lot-level |  |  |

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
| FND-20 | min lot | `L_r` |  |  |
| FND-21 | max lot | `U_r` |  |  |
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

## F. Sequence

| ID | تصمیم | پیشنهاد فعلی | تصمیم جلسه | توضیح |
|---|---|---|---|---|
| FND-31 | immediate predecessor variable | `A[i,j,m]` |  | setup-dependent sequence |
| FND-32 | sequence را از priority index k بگیریم؟ | خیر |  | k local identity است |
| FND-33 | setup تابع compound pair + machine؟ | بله، مگر plant rule دقیق‌تر باشد |  | data matrix |

## G. Inventory / material flow

| ID | تصمیم | پیشنهاد فعلی | تصمیم جلسه | توضیح |
|---|---|---|---|---|
| FND-34 | shared inventory allocation | endogenous decision |  |  |
| FND-35 | allocation ساده `U[f,c]` یا stage-flow | اول joint allocation؛ exact form در constraint phase |  |  |
| FND-36 | material provenance لازم است؟ | برای WIP/shared routes بله |  |  |
| FND-37 | downstream مصرف جزئی upstream را می‌تواند شروع کند؟ | Needs plant decision |  | process owner |
| FND-38 | aging از پایان priority یا batch/sublot؟ | Needs plant decision |  | process owner |

## H. Demand / service vocabulary

| ID | تصمیم | پیشنهاد فعلی | تصمیم جلسه | توضیح |
|---|---|---|---|---|
| FND-39 | demand parameter | `D[f,h]` cumulative |  |  |
| FND-40 | current EOD فقط یا checkpoints داخل روز؟ | Set H را نگه داریم؛ داده واقعی تعیین کند |  |  |
| FND-41 | shortage variable | `SHORT[f,h]` |  | objective later |
| FND-42 | customer/order level لازم است؟ | فقط اگر داده due چندگانه وجود دارد |  |  |

## I. WIP / replanning state

| ID | تصمیم | پیشنهاد فعلی | تصمیم جلسه | توضیح |
|---|---|---|---|---|
| FND-43 | WIP identity | persistent lot-level |  |  |
| FND-44 | running job fields | machine, qty_done, qty_remaining, remaining_time |  |  |
| FND-45 | completed work | تبدیل به state/inventory، نه future decision |  |  |
| FND-46 | frozen work | hard state |  |  |
| FND-47 | flexible baseline | penalty/stability decision later |  | objective later |

## J. مواردی که عمداً در این جلسه Final نمی‌شوند

| موضوع | دلیل تعویق |
|---|---|
| ترتیب 13-level objective | اول state/variables باید ثابت شوند |
| surplus utility | نیاز به objective-policy جلسه بعد |
| fairness formula | نیاز به planner/service decision |
| Heavy/Master-2 penalty/hardness | plant rule هنوز unresolved |
| exact solver backend نهایی | formulation اول باید freeze شود |
| CP-SAT / MILP / decomposition | بعد از model-size estimate |
| RL/simulator reward | بعد از state/objective freeze |

## K. خروجی اجباری پایان جلسه

تا پایان جلسه باید حداقل این sentence قابل نوشتن باشد:

> «در مدل Banbury APS، هر priority یک lot مستقل از یک operation مشخص `(product,stage)` است. تعداد batch و mixer آن به‌صورت joint از طریق `Q[r,k,m]`/`X[r,k,m]` تعیین می‌شود؛ زمان و sequence تصمیم‌های جدا اما لینک‌شده هستند؛ shared inventory یک تصمیم endogenous خواهد بود؛ و priority index به معنی sequence position نیست.»

اگر روی هر قسمت این جمله توافق نشد، همان مورد با ID بالا `Needs data/decision` باقی بماند و نباید در presentation به‌عنوان مدل نهایی نوشته شود.

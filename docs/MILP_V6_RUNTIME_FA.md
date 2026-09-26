# Runtime دقیق v6 برای مدل Joint-Q

این سند وضعیت اجرایی `exact_v6` را ثبت می‌کند. صورت‌بندی تثبیت‌شدهٔ دامنهٔ کنونی در `MODEL_V6_FORMULATION_FA.md` آمده است. هدف این مسیر این است که مدل بازطراحی‌شده‌ی جلسه‌ی 2026-09-25 فقط مجموعه‌ای از بلوک‌های جدا نباشد و از ورودی استاندارد `plant/scenario` ساخته، حل و به `SolveResult` تبدیل شود.

## فعال‌سازی

مسیر v6 عمداً opt-in است:

```yaml
objective_mode: hierarchical_v4
engine: exact_v6
service_horizon_sec: 86400
planning_horizon_sec: 115200
```

بدون `engine: exact_v6`، مرز exact قدیمی حفظ می‌شود و `hierarchical_v4` به اشتباه وارد MILP v5 نمی‌شود.

## بلوک‌های اجرایی فعلی

`banbury_aps/milp_v6.py` اکنون این اجزا را در یک MILP compose می‌کند:

1. `Q[r,k,m]`، assignment، activation و زمان شروع/پایان priority؛
2. availability window واقعی بعد از downtime؛
3. lot-size endogenous و duration وابسته به quantity؛
4. sequence هر mixer و setup وابسته به predecessor/successor؛
5. conservation موجودی مشترک compoundهای میانی؛
6. provenance سطح lot، جلوگیری از double consumption و Age precedence؛
7. allocation endogenous موجودی Final مشترک بین محصولات؛
8. service در `H_service` و recovery checkpointها از همان quantityهای endogenous؛
9. surplus/production utility فقط برای Final قابل‌استفاده تا `H_plan`؛
10. tardiness هر Final priority بر پایه‌ی `end + age - due[p]`؛
11. انتخاب endogenous tier تمدید شیفت و cost آن؛
12. emergency/contamination quantity penalties؛
13. heavy-weighing state، Master2 reset و heavy adjacency؛
14. baseline machine/start stability؛
15. hard fixed-slot constraints برای replanning؛
16. بزرگ‌کردن candidate-slot universe بر اساس baseline/fixed state؛
17. خروجی استاندارد `SolveResult` و KPIهای model/service/recovery/replanning.

اعتبارسنجی عمومی v4/v6 شیفت، downtime، freeze و release را تا `planning_horizon_sec` می‌سنجد؛ `horizon_sec` می‌تواند افق خدمت کوتاه‌تر باشد.

## service demand، production target و due date

`prepare_operational_scenario` تقاضای واقعی مشتری را در `_service_demand_by_product` نگه می‌دارد. وقتی `production_utility_policy` روشن باشد، `demand_by_product` سقف تولید اختیاری را نگه می‌دارد.

exact-v6 این مفاهیم را جدا مصرف می‌کند:

- `service_demand_by_product`: shortage/fairness/recovery؛
- `production_target_by_product`: سقف تولید + موجودی Final تخصیص‌یافته؛
- `due_by_product_sec`: فقط tardiness هر Final priority.

در نتیجه due date محصول می‌تواند با `H_service` فرق داشته باشد بدون اینکه service commitment تغییر کند. مثال:

```yaml
service_horizon_sec: 86400
due_by_product_sec:
  P1: 72000
```

در این حالت shortage اصلی هنوز در 86400 ثانیه سنجیده می‌شود، اما tardiness مربوط به P1 از 72000 ثانیه محاسبه می‌شود.

اگر برای محصول due صریح داده نشود، exact-v6 فعلاً از `H_service` به‌عنوان fallback استفاده می‌کند.

## موجودی Final مشترک

`final_inventory_milp.py` موجودی Final را route-by-route کپی نمی‌کند. برای هر Final compound یک conservation مشترک وجود دارد:

```text
sum_p FINAL_INV_ALLOC[p,c] + FINAL_INV_UNALLOCATED[c]
= initial_final_inventory[c]
```

و سقف availability هر محصول نیز اعمال می‌شود:

```text
allocated_final_inventory_equiv[p]
+ produced_final_equiv[p]
<= production_target[p]
```

وقتی یک compound هم‌زمان Final محصولی و ماده‌ی ورودی route دیگری است، موجودی اولیه با یک تراز فیزیکی مشترک تقسیم می‌شود:

```text
sum_p FINAL_INV_ALLOC[p,c] + FINAL_INV_UNALLOCATED[c]
= initial_stock[c]
upstream_initial_supply[c] = FINAL_INV_UNALLOCATED[c]
```

بنابراین اگر ۵ بچ موجود باشد و ۳ بچ به خدمت مشتری تخصیص یابد، حداکثر ۲ بچ برای مصرف upstream می‌ماند. همین متغیر مانده هم در تراز تجمیعی compound و هم در ظرفیت source-level provenance استفاده می‌شود.

برای Final تولیدشده نیز مقدار قابل‌اعتبار برای مشتری از مصرف ماده جداست:

```text
FINAL_SERVICE_Q[r,k] + produced_material_outflow[r,k]
<= Q[r,k]
```

Checkpointهای service و recovery از `FINAL_SERVICE_Q` استفاده می‌کنند؛ در نتیجه یک بچ تولیدی نیز هم‌زمان خدمت مشتری و ورودی route دیگر شمرده نمی‌شود.

## production utility

فقط outputای که تا `H_plan` واقعاً usable شده باشد utility می‌گیرد:

```text
U = alpha * min(surplus, target)
  + beta  * max(0, surplus-target)
```

با شرط:

```text
alpha >= beta >= 0
```

در solve مرحله‌ای، `negative_production_utility` minimize می‌شود.

## hierarchy اجرایی

ترتیب stageها در `v6_stage_policy.py` ثابت و regression-tested است:

1. `total_service_shortage_batches`
2. `max_shortage_ratio`
3. `checkpoint_recovery_right_endpoint_batch_seconds`
4. `negative_production_utility`
5. `total_tardiness_sec`
6. `extension_cost`
7. `emergency_batches`
8. `c_contamination_batches`
9. `weighing_relief_violations`
10. `heavy_adjacencies`
11. `baseline_machine_changes`
12. `baseline_start_deviation_sec`
13. `sequence_setup_sec`
14. `makespan_sec`

هر stage غیرصفر فقط وقتی شروع می‌شود که stage قبلی طبق proof criterion بسته شده باشد. `lexicographic_fix_tolerance` مطلق است، نه درصدی.

## shift extension

`prepare_operational_scenario` ابتدا calendar را تا بزرگ‌ترین tier گسترش می‌دهد و `normalized_scenario` downtime را از آن کم می‌کند. سپس `shift_extension_milp.py` انتخاب tier را دوباره endogenous می‌کند.

برای هر nominal shift یک one-hot tier داریم. اگر priority از یک effective window استفاده کند، end آن فقط تا endpoint tier انتخاب‌شده مجاز است. stage ششم مجموع cost tierهای انتخابی را minimize می‌کند.

Downtime-split windowها به nominal shift اصلی map می‌شوند؛ در نتیجه شکستن یک شیفت به چند segment باعث charge اشتباه tier نمی‌شود.

## emergency و contamination

eligibility فعلی پروژه مستقیماً flagهای زیر را مصرف می‌کند:

```text
allow_emergency_binvx_on_c
allow_emergency_line_rework_on_b
```

exact-v6 این flagها را می‌پذیرد. اگر emergency assignment انتخاب شود، `joint_policy_milp.py` مقدار `Q[r,k,m]` را quantity-weighted وارد stageهای emergency و contamination می‌کند.

## baseline stability و identity مشترک slot

`v6_slot_identity.py` identity mapping مشترک fixed/stability را نگه می‌دارد تا دو مسیر از هم drift نکنند.

Baseline/fixed می‌تواند با یکی از سه identity زیر داده شود:

1. ID خروجی v6:

```text
V6__P::S1::F__K1
```

2. ID route legacy:

```text
P__S1__F__L1
```

3. identity صریح:

```yaml
operation_id: P::S1::F
slot_index: 0
```

Legacy `DIRECT__...` و `REWORK__...` عمداً map نمی‌شوند، چون exact-v6 هنوز service contract آن عملیات را نهایی نکرده است.

## candidate-slot floor در replanning

تعداد slotهای joint-Q در حالت عادی از production upper bound و lot capacity مشتق می‌شود. اما baseline/fixed ممکن است مثلاً به `L2` یا `K3` اشاره کند؛ در این حالت ساخت فقط یک slot و سپس اعلام `unknown slot` اشتباه است.

`v6_slot_requirements.py` قبل از ساخت model، بالاترین slot referenced برای هر operation را استخراج می‌کند و candidate universe را حداقل تا همان اندازه بزرگ می‌کند:

```text
slots[r] >= 1 + max(referenced_slot_index[r])
```

همچنان `v6_max_slots_per_operation` سقف دفاعی مدل است. اگر state به operation خارج از production target اشاره کند، exact-v6 صریحاً error می‌دهد.

## fixed / freeze replanning

`joint_fixed_milp.py` hard state زیر را برای slot هدف اعمال می‌کند:

- active بودن slot؛
- `machine`؛
- `start_sec`؛
- `qty_batches` یا `qty`.

`end` جداگانه freeze نمی‌شود؛ از duration equation native joint-Q نتیجه می‌شود تا دو تعریف متناقض duration ایجاد نشود.

مسیر public exact-v6 قبل از solve از همان `normalized_scenario` مشترک عبور می‌کند. بنابراین اگر `freeze_until_sec` baseline rowها را به `fixed_jobs` تبدیل کند، route job IDهای legacy نیز به slot متناظر v6 map می‌شوند.

## weighing relief

state روی sequence واقعی mixer propagate می‌شود:

- source با state صفر؛
- Heavy state را set می‌کند؛
- Master2 reset می‌کند؛
- کار عادی state را حفظ می‌کند؛
- Heavy بعدی قبل از reset یک `weighing_relief_violations` ثبت می‌کند.

پس rule فقط adjacency ساده نیست.

## checkpoint-exact با continuous-exact فرق دارد

v6 برای checkpoint formulation exact است. اگر checkpointها `24h, 26h, 28h, 32h` باشند، usability در همان نقاط داخل MILP دقیق است.

اما recovery objective فعلی right-endpoint checkpoint area است. بنابراین ممکن است دو recovery داخل یک فاصله checkpoint از نظر stage سوم یکسان دیده شوند.

runtime heuristic v4 همچنان continuous event-time audit را دارد:

```text
RECOVERY_AREA = integral_[H_service,H_plan] SHORT(t) dt
```

پس `OPTIMAL_CHECKPOINT_LEXICOGRAPHIC_V6` به معنی optimality برای continuous event-time recovery نیست.

## scopeهای هنوز باز

موارد زیر هنوز عمداً fail-fast یا خارج از exact claim هستند:

- `direct_requirements`؛
- `line_rework_requested` به‌عنوان customer-facing service؛
- running WIP/QC/pallet/operator/raw-material resource state کامل؛
- partial consumption داخل یک priority قبل از completion/aging کامل؛
- continuous event-time recovery objective داخل MILP.

### چرا Direct/Rework هنوز باز است؟

در runtime v4 موجود، shortage Direct/Rework از `unscheduled` بودن می‌آید و checkpoint readiness آن‌ها مثل Final محاسبه نمی‌شود؛ recovery area نیز فقط Final product را دنبال می‌کند. سند مدل فقط گفته Direct/Rework می‌توانند operation باشند، ولی service/checkpoint semantics آن‌ها را نهایی نکرده است. exact-v6 تا روشن‌شدن این قرارداد، رفتار جدید را حدس نمی‌زند.

## status و boundary

```text
checkpoint_exact = true
continuous_recovery_exact = false
full_v4_hierarchy_exact = false
```

`full_v4_hierarchy_exact=false` به‌خاطر continuous recovery و scopeهای باز بالا باقی می‌ماند، نه به‌خاطر utility/extension/stability/due/replanning slot identity؛ این بخش‌ها اکنون native هستند.

## CI

در اجراهای اخیر، job آزمون با `steps=null` و `logs_url=null` شکست خورده است؛ بنابراین checkout/setup/pytest اجرا نشده و این وضعیت نتیجه‌ای دربارهٔ pass یا fail تست‌های کد نمی‌دهد. PR تا اجرای regression کامل روی runner قابل‌اعتماد Draft می‌ماند.

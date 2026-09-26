# Runtime دقیق v6 برای مدل Joint-Q

این سند وضعیت اجرایی `exact_v6` را ثبت می‌کند. هدف این مسیر این است که مدل بازطراحی‌شده‌ی جلسه‌ی 2026-09-25 فقط مجموعه‌ای از بلوک‌های جدا نباشد و از ورودی استاندارد `plant/scenario` ساخته، حل و به `SolveResult` تبدیل شود.

## فعال‌سازی

مسیر v6 عمداً opt-in است:

```yaml
objective_mode: hierarchical_v4
engine: exact_v6
service_horizon_sec: 86400
planning_horizon_sec: 115200
```

یا از CLI:

```bash
python optimizer_v4.py \
  --plant plant.yaml \
  --scenario examples/scenario_v4_recovery.yaml \
  --engine exact_v6 \
  --out outputs/v6
```

اگر `hierarchical_v4` بدون `engine: exact_v6` به API exact فرستاده شود، boundary قدیمی حفظ می‌شود و مدل به اشتباه به MILP v5 هدایت نمی‌شود.

## چیزی که اکنون در یک MILP واحد ساخته می‌شود

`banbury_aps/milp_v6.py` این اجزا را compose می‌کند:

1. `Q[r,k,m]`، assignment، activation و زمان شروع/پایان priority؛
2. انتخاب availability window واقعی هر ماشین؛
3. duration وابسته به تعداد batch؛
4. مسیر sequence هر ماشین و setup وابسته به transition؛
5. conservation موجودی مشترک compoundهای میانی؛
6. provenance سطح lot و جلوگیری از double consumption؛
7. precedence واقعی material link همراه با Age؛
8. allocation endogenous موجودی Final مشترک بین محصولات؛
9. service در `H_service` و checkpointهای recovery بر اساس همان quantityهای endogenous؛
10. surplus/production utility فقط برای Final قابل‌استفاده تا `H_plan`؛
11. tardiness هر Final priority بر مبنای `end + age - due`؛
12. emergency/contamination expressions بر مبنای quantity واقعی `Q[r,k,m]`؛
13. heavy-weighing state و violation قبل از reset توسط Master2؛
14. خروجی schedule استاندارد و KPIهای service/recovery/utility/tardiness/sequence/model-size.

در نتیجه مقدار lot دیگر قبل از solve تثبیت نمی‌شود. همان متغیر مقداری که ظرفیت، زمان و مصرف material را تعیین می‌کند، customer service، surplus و penaltyهای assignment را هم تعیین می‌کند.

## service demand با production target یکی نیست

`prepare_operational_scenario` تقاضای واقعی مشتری را در `_service_demand_by_product` نگه می‌دارد. اگر `production_utility_policy` روشن باشد، `demand_by_product` به سقف تولید اختیاری گسترش پیدا می‌کند.

exact-v6 این دو را جدا مصرف می‌کند:

- `service_demand_by_product`: فقط برای shortage/fairness/recovery؛
- `production_target_by_product`: سقف availability برنامه‌ریزی‌شده برای تولید + موجودی Final تخصیص‌یافته.

بنابراین فعال‌کردن surplus utility هیچ‌وقت deadline یا demand مشتری را بزرگ‌تر نشان نمی‌دهد.

## allocation موجودی Final مشترک

موجودی Final دیگر route-by-route copy نمی‌شود. `final_inventory_milp.py` برای هر محصول allocation فیزیکی می‌سازد و برای هر Final compound یک conservation مشترک دارد:

```text
sum_p FINAL_INV_ALLOC[p,c] + FINAL_INV_UNALLOCATED[c] = initial_final_inventory[c]
```

بعد allocation فیزیکی با coefficient نهایی هر محصول به final-equivalent تبدیل می‌شود. در نتیجه اگر دو محصول Final compound مشترک داشته باشند، یک batch موجودی فقط یک‌بار service credit می‌گیرد.

همچنین سقف تولید به شکل availability cap اعمال می‌شود:

```text
allocated_final_inventory_equiv[p] + produced_final_equiv[p] <= production_target[p]
```

پس موجودی اولیه نمی‌تواند علاوه بر cap تولید، دوباره به‌صورت surplus اضافی حساب شود.

اگر یک compound موجود در `usable_inventory` هم‌زمان Final customer stock و upstream material یک route دیگر باشد، v6 فعلاً fail-fast می‌کند تا زمانی که allocation مشترک service-vs-material برای همان pool صریحاً مدل شود.

## production utility

`joint_surplus_milp.py` در آخرین checkpoint یعنی `H_plan` balance دقیق shortage/surplus را می‌سازد. فقط Finalی که `end + age <= H_plan` باشد utility می‌گیرد.

برای هر محصول:

```text
short_plan - surplus_plan
+ allocated_final_inventory_equiv
+ usable_final_output_equiv
= service_demand
```

و utility همان قرارداد reviewed است:

```text
U = alpha * min(surplus, target)
  + beta  * max(0, surplus - target)
```

با `alpha >= beta >= 0`. در lexicographic solve، `negative_production_utility` minimize می‌شود که معادل maximize کردن `U` است.

## hierarchy اجرایی فعلی

ترتیب stageها در `banbury_aps/v6_stage_policy.py` متمرکز و regression-tested است:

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

Production utility اکنون stage واقعی است وقتی policy فعال باشد. Extension و baseline stability هنوز public exact-v6 scope نیستند و فعلاً به‌صورت `TRIVIAL_ZERO` در جایگاه ثابت خود ثبت می‌شوند.

هر stage غیرصفر فقط در صورت بسته‌شدن proof قبلی شروع می‌شود. `lexicographic_fix_tolerance` یک tolerance مطلق است، نه درصدی از مقدار objective.

## tardiness در joint-Q

برای هر Final priority فعال متغیر `JTARD[r,k]` داخل MILP وجود دارد:

```text
JTARD[r,k] >= E[r,k] + age[r] - due[p]
```

برای priority غیرفعال tardiness صفر است. convention با runtime فعلی هماهنگ است: lateness یک‌بار به‌ازای هر priority نهایی زمان‌بندی‌شده جمع می‌شود و quantity-weighted seconds نیست.

## وضعیت weighing relief

machine-sequence block state مربوط به heavy weighing را روی مسیر واقعی ماشین propagate می‌کند:

- source هر ماشین با state صفر شروع می‌شود؛
- Heavy state را فعال می‌کند؛
- Master 2 آن را reset می‌کند؛
- compound عادی state را حفظ می‌کند؛
- اگر Heavy جدید در حالی اجرا شود که state هنوز فعال است، `weighing_relief_expr` یک violation ثبت می‌کند.

پس فقط Heavyهای کاملاً adjacent بررسی نمی‌شوند. اگر بین دو Heavy یک کار عادی بیاید ولی Master2 نیاید، violation همچنان باقی می‌ماند. `heavy_adjacencies` معیار جداگانه و پایین‌تر در hierarchy است.

## emergency و contamination

`joint_policy_milp.py` expressionهای quantity-weighted را مستقیماً از `Q[r,k,m]` می‌سازد. public exact-v6 فعلاً emergency flags را fail-fast می‌کند، بنابراین این stageها در scope پذیرفته‌شده معمولاً صفر هستند؛ algebra و ترتیب objective از قبل آماده است.

## checkpoint-exact با continuous-exact فرق دارد

v6 فعلی برای checkpoint formulation exact است. اگر checkpointها `24h, 26h, 28h, 32h` باشند، قابل‌استفاده‌بودن Final در همان نقاط دقیقاً داخل MILP مدل می‌شود.

اما recovery objective فعلی right-endpoint checkpoint area است. اگر دو جواب هر دو بین 24h و 26h recover شوند، این objective الزاماً 25h را از 25.5h تشخیص نمی‌دهد.

runtime heuristic v4 همچنان audit مستقل event-time را دارد:

```text
RECOVERY_AREA = integral_[H_service,H_plan] SHORT(t) dt
```

پس `OPTIMAL_CHECKPOINT_LEXICOGRAPHIC_V6` به معنی اثبات optimality برای continuous event-time recovery نیست.

## scopeهایی که v6 فعلاً fail-fast می‌کند

برای جلوگیری از جواب ظاهراً معتبر ولی ناقص، این موارد هنوز silently ignore نمی‌شوند و error می‌دهند:

- `direct_requirements`
- `line_rework_requested`
- `fixed_jobs`
- انتخاب endogenous shift-extension tier
- baseline stability objective
- emergency BINVX-on-C
- emergency line-rework-on-B
- due date محصول متفاوت از `H_service`

production/surplus utility دیگر در این فهرست نیست و به‌صورت native در exact-v6 مدل شده است.

همچنین هنوز running state کامل برای QC، pallet، operator، raw material و resource-capacity جداگانه وارد orchestration نشده است.

## وضعیت partial consumption

مدل فعلی lot-level فرض می‌کند downstream فقط از sourceای استفاده کند که آن source به اندازه‌ی Age خودش usable شده است. مصرف تدریجی قبل از کامل‌شدن priority به‌صورت plant-authoritative هنوز تصمیم‌گیری نشده و عمداً حدس زده نشده است.

## معنی status

- `OPTIMAL_CHECKPOINT_LEXICOGRAPHIC_V6`: تمام stageهای فعال/پیاده‌شده با proof criterion تنظیم‌شده بسته شده‌اند و stageهای خالی `TRIVIAL_ZERO` ثبت شده‌اند.
- `CHECKPOINT_LEXICOGRAPHIC_V6_LIMIT_REACHED`: incumbent معتبر وجود دارد اما همه‌ی stageهای لازم prove نشده‌اند.
- `V6_INFEASIBLE` یا `V6_*`: برای formulation پشتیبانی‌شده جواب معتبر پیدا نشده است.

KPIهای boundary:

```text
checkpoint_exact = true
continuous_recovery_exact = false
full_v4_hierarchy_exact = false
```

KPIهای جدید شامل `service_demand_by_product`، `production_target_by_product`، allocation موجودی Final، planning-horizon surplus، `production_utility`، tardiness و sequence penalties هستند.

## CI

تا زمان نگارش این سند، GitHub Actions branch قبل از اجرای workflow stepها terminate می‌شود و job با `steps=null` ثبت می‌شود. بنابراین failure فعلی CI نه proof شکست pytest است و نه proof pass شدن regression کامل. PR باید تا اجرای یک regression قابل اعتماد Draft بماند.

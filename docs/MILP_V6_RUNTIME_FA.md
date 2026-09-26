# Runtime دقیق v6 برای مدل Joint-Q

این سند وضعیت اجرایی `exact_v6` را ثبت می‌کند. هدف اصلی این مسیر این است که مدل بازطراحی‌شده‌ی جلسه‌ی 2026-09-25 فقط مجموعه‌ای از بلوک‌های جدا نباشد و بتوان آن را از ورودی استاندارد `plant/scenario` ساخت، حل کرد و به `SolveResult` تبدیل کرد.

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

`banbury_aps/milp_v6.py` این بلوک‌ها را compose می‌کند:

1. `Q[r,k,m]`، assignment، activation و زمان شروع/پایان priority؛
2. انتخاب بازه‌ی availability واقعی هر ماشین؛
3. duration وابسته به تعداد batch؛
4. مسیر sequence هر ماشین و setup وابسته به transition؛
5. conservation موجودی مشترک compoundها؛
6. provenance سطح lot و جلوگیری از double consumption؛
7. precedence واقعی material link همراه با Age؛
8. service در `H_service` و checkpointهای recovery بر اساس همان quantityهای endogenous؛
9. tardiness هر Final priority بر مبنای `end + age - due`؛
10. emergency/contamination expressions بر مبنای quantity واقعی `Q[r,k,m]`؛
11. heavy-weighing state و violation در صورتی که Heavy جدید قبل از reset توسط Master2 بیاید؛
12. خروجی schedule استاندارد و KPIهای checkpoint/service/tardiness/sequence/model-size.

در نتیجه مقدار lot دیگر قبل از solve تثبیت نمی‌شود. همان متغیر مقداری که ظرفیت، زمان و مصرف material را تعیین می‌کند، مستقیماً customer service و penaltyهای assignment را هم تعیین می‌کند.

## hierarchy اجرایی فعلی

ترتیب stageها در `banbury_aps/v6_stage_policy.py` متمرکز شده تا با رشد مدل، ترتیب policy بی‌صدا عوض نشود. exact-v6 این contract را stage-by-stage با HiGHS حل می‌کند:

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

در نسخه‌ی فعلی، production utility، extension و baseline stability هنوز public exact-v6 scope نیستند؛ بنابراین expression آن stageها خالی است و solver آن‌ها را صریحاً `TRIVIAL_ZERO` ثبت می‌کند. جایگاه آن‌ها از همین حالا ثابت مانده تا بعداً activation آن‌ها ترتیب objective را جابه‌جا نکند.

هر stage غیرصفر فقط در صورت بسته‌شدن proof قبلی شروع می‌شود. `lexicographic_fix_tolerance` یک tolerance مطلق است، نه درصدی از مقدار objective.

## tardiness در joint-Q

`tardiness` دیگر از schedule نهایی post-hoc محاسبه نمی‌شود. برای هر Final priority فعال متغیر `JTARD[r,k]` داخل MILP وجود دارد:

```text
JTARD[r,k] >= E[r,k] + age[r] - due[p]
```

برای priority غیرفعال tardiness دقیقاً صفر است. convention با runtime فعلی هماهنگ است: lateness یک‌بار به‌ازای هر priority نهایی زمان‌بندی‌شده جمع می‌شود و quantity-weighted seconds نیست.

## وضعیت weighing relief

machine-sequence block state مربوط به heavy weighing را روی مسیر واقعی ماشین propagate می‌کند:

- source هر ماشین با state صفر شروع می‌شود؛
- Heavy state را فعال می‌کند؛
- Master 2 آن را reset می‌کند؛
- compound عادی state را حفظ می‌کند؛
- اگر Heavy جدید در حالی اجرا شود که state هنوز فعال است، `weighing_relief_expr` یک violation ثبت می‌کند.

بنابراین فقط Heavyهای کاملاً adjacent بررسی نمی‌شوند. اگر بین دو Heavy یک کار عادی بیاید ولی Master2 نیاید، violation همچنان باقی می‌ماند. `heavy_adjacencies` بعد از این stage یک معیار جداگانه و پایین‌تر در hierarchy است.

## emergency و contamination

`joint_policy_milp.py` expressionهای quantity-weighted را مستقیماً از `Q[r,k,m]` می‌سازد. در public exact-v6 فعلی emergency flags هنوز fail-fast هستند، بنابراین این stageها در سناریوهای پذیرفته‌شده معمولاً صفر می‌شوند؛ اما algebra و ترتیب objective آماده و تست‌پذیر است و وقتی scope emergency باز شود نیاز به بازطراحی quantity objective نیست.

## checkpoint-exact با continuous-exact فرق دارد

v6 فعلی برای checkpoint formulation exact است. یعنی اگر checkpointها `24h, 26h, 28h, 32h` باشند، قابل‌استفاده‌بودن Final در همان نقاط دقیقاً داخل MILP مدل می‌شود.

اما objective فعلی recovery، right-endpoint checkpoint area است. بنابراین اگر دو جواب هر دو بین 24h و 26h recover شوند، این objective الزاماً 25h را از 25.5h تشخیص نمی‌دهد.

runtime heuristic v4 همچنان audit مستقل event-time را دارد:

```text
RECOVERY_AREA = integral_[H_service,H_plan] SHORT(t) dt
```

پس عبارت `OPTIMAL_CHECKPOINT_LEXICOGRAPHIC_V6` نباید به معنی اثبات optimality برای continuous event-time recovery تفسیر شود.

## scopeهایی که v6 فعلاً fail-fast می‌کند

برای جلوگیری از جواب ظاهراً معتبر ولی ناقص، مسیر exact-v6 فعلاً این موارد را silently ignore نمی‌کند و error می‌دهد:

- `direct_requirements`
- `line_rework_requested`
- `fixed_jobs`
- انتخاب endogenous shift-extension tier
- production/surplus utility فعال
- baseline stability objective
- emergency BINVX-on-C
- emergency line-rework-on-B
- due date محصول متفاوت از `H_service`

همچنین هنوز running state کامل برای QC، pallet، operator، raw material و resource-capacity جداگانه وارد orchestration نشده است.

## وضعیت partial consumption

مدل فعلی lot-level فرض می‌کند downstream فقط از sourceای استفاده کند که آن source به اندازه‌ی Age خودش usable شده است. مصرف تدریجی قبل از کامل‌شدن priority به‌صورت plant-authoritative هنوز تصمیم‌گیری نشده و عمداً حدس زده نشده است.

## معنی status

- `OPTIMAL_CHECKPOINT_LEXICOGRAPHIC_V6`: تمام stageهای فعال/پیاده‌شده‌ی checkpoint formulation با proof criterion تنظیم‌شده بسته شده‌اند و stageهای خالی به‌صورت `TRIVIAL_ZERO` ثبت شده‌اند.
- `CHECKPOINT_LEXICOGRAPHIC_V6_LIMIT_REACHED`: incumbent معتبر وجود دارد اما همه‌ی stageهای لازم prove نشده‌اند.
- `V6_INFEASIBLE` یا `V6_*`: برای formulation پشتیبانی‌شده جواب معتبر پیدا نشده است.

KPIهای زیر boundary را صریح نگه می‌دارند:

```text
checkpoint_exact = true
continuous_recovery_exact = false
full_v4_hierarchy_exact = false
```

علاوه بر این، `total_tardiness_sec`، `weighing_relief_violations`، `heavy_adjacencies`، `sequence_setup_sec` و penaltyهای assignment از خود incumbent MILP گزارش می‌شوند.

## CI

تا زمان نگارش این سند، GitHub Actions branch قبل از اجرای workflow stepها terminate می‌شود و job با `steps=null` ثبت می‌شود. بنابراین failure فعلی CI نه proof شکست pytest است و نه proof pass شدن regression کامل. PR باید تا اجرای یک regression قابل اعتماد Draft بماند.

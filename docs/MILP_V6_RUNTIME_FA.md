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
9. خروجی schedule استاندارد و KPIهای checkpoint/service/model-size.

در نتیجه مقدار lot دیگر قبل از solve تثبیت نمی‌شود. همان متغیر مقداری که ظرفیت، زمان و مصرف material را تعیین می‌کند، مستقیماً customer service را هم تعیین می‌کند.

## hierarchy اجرایی فعلی

نسخه‌ی فعلی v6 objectiveها را stage-by-stage با HiGHS حل می‌کند و مقدار stage قبلی را قبل از ورود به stage بعدی fix می‌کند:

1. `total_service_shortage_batches`
2. `max_shortage_ratio`
3. `checkpoint_recovery_right_endpoint_batch_seconds`
4. `heavy_adjacencies`
5. `sequence_setup_sec`
6. `makespan_sec`

هر stage فقط در صورت بسته‌شدن proof قبلی شروع می‌شود. `lexicographic_fix_tolerance` یک tolerance مطلق است، نه درصدی از مقدار objective.

## وضعیت weighing relief

خود machine-sequence block اکنون state مربوط به heavy weighing را نیز propagate می‌کند:

- source هر ماشین با state صفر شروع می‌شود؛
- Heavy state را فعال می‌کند؛
- Master 2 آن را reset می‌کند؛
- compound عادی state را حفظ می‌کند؛
- اگر Heavy جدید در حالی اجرا شود که state هنوز فعال است، `weighing_relief_expr` یک violation ثبت می‌کند.

این artifact مستقل تست می‌شود. واردکردن این expression به ترتیب نهایی hierarchy v6 باید همراه با بقیه‌ی objectiveهای باقیمانده انجام شود تا ترتیب policy دقیقاً مطابق قرارداد نهایی باشد.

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

- `OPTIMAL_CHECKPOINT_LEXICOGRAPHIC_V6`: تمام stageهای پیاده‌شده‌ی checkpoint formulation با proof criterion تنظیم‌شده بسته شده‌اند.
- `CHECKPOINT_LEXICOGRAPHIC_V6_LIMIT_REACHED`: incumbent معتبر وجود دارد اما همه‌ی stageها prove نشده‌اند.
- `V6_INFEASIBLE` یا `V6_*`: برای formulation پشتیبانی‌شده جواب معتبر پیدا نشده است.

KPIهای زیر boundary را صریح نگه می‌دارند:

```text
checkpoint_exact = true
continuous_recovery_exact = false
full_v4_hierarchy_exact = false
```

## CI

تا زمان نگارش این سند، GitHub Actions branch قبل از اجرای workflow stepها terminate می‌شود و job با `steps=null` ثبت می‌شود. بنابراین failure فعلی CI نه proof شکست pytest است و نه proof pass شدن regression کامل. PR باید تا اجرای یک regression قابل اعتماد Draft بماند.

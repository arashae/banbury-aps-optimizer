# کیس های پذیرش دستی exact-v6

> این کیس ها برای بررسی محدودیت ها، خروجی solver و validator مستقل طراحی شده اند. تا اجرای واقعی روی runner معتبر، نتیجه pass برای آن ها ادعا نمی شود.

## C01 — Final دیررس با نبود Master1

**هدف:** مدل نباید Final را فقط به دلیل نرسیدن در 24 ساعت کنار بگذارد.

از plant.yaml برای محصول HRU استفاده می شود:

~~~text
CHRUX (Master1) -> DHRUX (Master2) -> GHRUW (Final)
~~~

با یک batch، عدم وجود موجودی اولیه و شروع در زمان صفر، زودترین زمان های آماده شدن طبق داده فعلی:

| رخداد | زمان ثانیه | توضیح |
| --- | ---: | --- |
| پایان CHRUX | 235 | mix روی A |
| آماده شدن CHRUX | 29,035 | پایان + 28,800 aging |
| پایان DHRUX | 29,200 | شروع در اولین زمان مجاز |
| آماده شدن DHRUX | 58,000 | پایان + 28,800 aging |
| پایان GHRUW | 58,188 | شروع در اولین زمان مجاز |
| آماده شدن GHRUW | 86,988 | پایان + 28,800 aging |

پس Final در H_service=86,400 قابل تحویل نیست، اما 588 ثانیه بعد آماده است. خروجی مورد انتظار:

- کمبود HRU در 24 ساعت مثبت باشد؛
- HRU در checkpoint 93,600 ثانیه بتواند اعتبار خدمت بگیرد؛
- اگر capacity و demand ثابت است، schedule ای که این recovery را زودتر انجام می دهد باید در stage recovery بهتر باشد؛
- ساختن demand مصنوعی مستقل برای CHRUX یا DHRUX نباید لازم باشد.

## C02 — موجودی مشترک بدون دوباره شماری

**هدف:** یک موجودی فیزیکی Final یا intermediate فقط یک بار مصرف شود.

برای یک compound مشترک با stock اولیه 5 batch و دو consumer:

~~~text
allocation_to_service(P1) + allocation_to_service(P2) + residual_for_material = 5
~~~

خروجی مورد انتظار:

- مجموع allocation های service و residual برابر 5 باشد؛
- هیچ product بیش از demand/production target اعتبار نگیرد؛
- اگر Final تولیدشده خوراک route دیگری شد، مقدار credit مشتری و outflow ماده از quantity فیزیکی بیشتر نشود.

## C03 — setup وابسته به transition

**هدف:** زمان تعویض از نام ماشین به تنهایی نیاید.

برای mixer A و داده فرضی تأییدشده:

~~~text
setup[A, X, Y] = 600 sec
end(X)=100
~~~

آنگاه start(Y) >= 700 باید برقرار باشد. برنامه با شروع Y در 500 مردود است.

## C04 — توقف ماشین و پنجره ظرفیت

**هدف:** طول کل available time کافی نیست؛ جای توقف مهم است.

برای A با پنجره های [0,7200] و [12500,25200]، priority ای که از 7000 تا 7300 طول می کشد نباید انتخاب شود. priority باید کامل در یک پنجره موثر قرار بگیرد.

## C05 — fixed-slot replanning

**هدف:** تعهد نزدیک تغییر نکند.

برای baseline route-slot HRU__S1__CHRUX__L2 با machine A، start 3600 و quantity 4 که داخل freeze horizon است:

- universe slot باید حداقل L2 را داشته باشد؛
- همان slot باید active، روی A، با start 3600 و quantity 4 بماند؛
- پایان از equation مدت native joint-Q نتیجه می شود.

## C06 — توزین Heavy Master1

**هدف:** lead توزین فقط در مرحله درست اثر کند.

اگر CHSUX در state pending باشد و replan_time=36000، weighing_remaining=2700:

~~~text
release(CHSUX) >= 38700
~~~

همان lead نباید دوباره روی DHSUW که Master2 است اعمال شود.

## پروتکل اجرا

~~~bash
python optimizer_v4.py --plant plant.yaml --scenario examples/scenario_v4_recovery.yaml --out outputs/v4
python optimizer.py --plant plant.yaml --scenario examples/scenario_v6_checkpoint.yaml --out outputs/v6
pytest -q
~~~

برای v6، status، lexicographic_stages، service_shortage_by_checkpoint، schedule و KPIهای material/final-inventory باید همراه خروجی نگه داشته شوند. اجرای CI تنها وقتی evidence است که job واقعاً stepهای pytest را اجرا کرده باشد.

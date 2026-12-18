<p align="center">
  <a href="./README.md"><img src="https://img.shields.io/badge/lang-English-334155?style=flat-square" alt="English"></a>
  <a href="./README.de.md"><img src="https://img.shields.io/badge/lang-Deutsch-334155?style=flat-square" alt="Deutsch"></a>
  <a href="./README.es.md"><img src="https://img.shields.io/badge/lang-Espa%C3%B1ol-334155?style=flat-square" alt="Español"></a>
  <a href="./README.fr.md"><img src="https://img.shields.io/badge/lang-Fran%C3%A7ais-334155?style=flat-square" alt="Français"></a>
  <a href="./README.it.md"><img src="https://img.shields.io/badge/lang-Italiano-334155?style=flat-square" alt="Italiano"></a>
  <a href="./README.pt-BR.md"><img src="https://img.shields.io/badge/lang-Portugu%C3%AAs%20(BR)-334155?style=flat-square" alt="Português (Brasil)"></a>
  <a href="./README.ar.md"><img src="https://img.shields.io/badge/lang-%D8%A7%D9%84%D8%B9%D8%B1%D8%A8%D9%8A%D8%A9-1d40bc?style=flat-square" alt="العربية"></a>
  <a href="./README.zh-Hans.md"><img src="https://img.shields.io/badge/lang-%E7%AE%80%E4%BD%93%E4%B8%AD%E6%96%87-334155?style=flat-square" alt="简体中文"></a>
  <a href="./README.zh-Hant.md"><img src="https://img.shields.io/badge/lang-%E7%B9%81%E9%AB%94%E4%B8%AD%E6%96%87-334155?style=flat-square" alt="繁體中文"></a>
  <a href="./README.ja.md"><img src="https://img.shields.io/badge/lang-%E6%97%A5%E6%9C%AC%E8%AA%9E-334155?style=flat-square" alt="日本語"></a>
  <a href="./README.ko.md"><img src="https://img.shields.io/badge/lang-%ED%95%9C%EA%B5%AD%EC%96%B4-334155?style=flat-square" alt="한국어"></a>
</p>

<div dir="rtl">

# مُرمّز عناوين Mailwoman لـ QGIS

إضافة QGIS تعتمد كليًا على HTTP بترخيص GPL-2.0-or-later تربط QGIS بخادم [Mailwoman](https://mailwoman.post) محلي يُدار بواسطة QGIS (المنفذ الافتراضي `9895`) أو بخادم Mailwoman API الخاص بمؤسستك، وذلك لفحص العناوين تفاعليًا، والترميز الجغرافي العكسي بالنقر على الخريطة، والبحث عبر شريط المحدّد (Locator)، وخوارزميات المعالجة الدفعية المتدفقة.

لا تحتوي الإضافة على أي شيفرة من محرك Mailwoman ولا تتطلب أي حزم pip خارجية داخل QGIS. وتعمل على إصدارات QGIS من 3.34 حتى 4.x (بكل من Qt5 وQt6).

## البدء السريع

1. ثبّت أداة سطر الأوامر Mailwoman CLI مرة واحدة (Node.js 24+):

```bash
npm install -g mailwoman
```

*(إذا كان `npx` متوفرًا بالفعل على جهازك، يمكن للإضافة أيضًا التشغيل تلقائيًا عبر `npx --yes mailwoman`.)*

2. ثبّت **Mailwoman Address Geocoder** من مستودع إضافات QGIS (`https://plugins.qgis.org/plugins/mailwoman/`) أو عبر **Plugins > Manage and Install Plugins > Install from ZIP** باستخدام أرشيف إصدار (`mailwoman-2.1.0.zip`).
3. انقر على أيقونة ختم **Mailwoman** في شريط الأدوات لفتح لوحة **Search & Inspect**. في الوضع الافتراضي **Local server (managed by QGIS)**، يشغّل QGIS تلقائيًا `mailwoman serve --host 127.0.0.1 --port 9895 --cpus 1` في الخلفية (أو يعتمد خادمًا يعمل بالفعل على المنفذ `9895`) ويوقف الخوادم التي بدأها QGIS بسلاسة عند إغلاق QGIS.
4. انقر على **Install Places Data** في اللوحة (أو في **Settings > Options > Mailwoman**) لتنزيل بيانات الدليل الجغرافي (`mailwoman data pull places`) اللازمة للترميز الجغرافي الأمامي والعكسي. يعمل تحليل العناوين وتنسيقها فورًا دون أي حزم بيانات.

## الميزات

### خادم محلي مُدار وإعدادات موحّدة (`Settings > Options > Mailwoman`)

- **Local server (managed by QGIS)** *(افتراضي)* — يكتشف تلقائيًا أداة `mailwoman` CLI المثبّتة أو `npx` عبر `PATH` و`nvm` و`volta` و`fnm` وHomebrew ومجلدات npm على Windows؛ ويدير `http://127.0.0.1:9895` مع عناصر تحكم **Start / Stop / Restart**، ومنتقي مجلد اختياري لـ `MAILWOMAN_DATA_ROOT`، وزر **Install Places Data** بنقرة واحدة، و**Server Log** قابل للتبديل.
- **Remote or externally managed server** — اتصل بأي عنوان URL لخادم Mailwoman خاص بفريقك باستخدام منتقي بيانات اعتماد `QgsAuthManager` أو رمز Bearer احتياطي، مع زر **Test Connection** غير متزامن عبر `QgsTask`.
- **Advanced: Batching & Concurrency** — قسم قابل للطي لحجم الدفعة (`1..500`، الافتراضي `100`)، وتزامن العاملين (`1..8`، الافتراضي `4`)، ومهلة الطلب (`30s`).

### الأدوات التفاعلية (شريط الأدوات و`Plugins > Mailwoman`)

- **Search & Inspect Panel** (أيقونة ختم Mailwoman) — شريط مدمج لحالة الخادم المباشرة، وترميز جغرافي وتحليل غير متزامنين، وتحيز نحو مركز الخريطة، وملف تعريف `functional`/`legal` وتفضيل التموضع (`auto` و`rooftop` و`entrance` و`parcel` و`access`)، و**Zoom & Pin**، وتصدير إلى طبقة مؤقتة `Mailwoman Pins`، و**Copy Coordinates**، و**Copy Formatted** (`POST /format`).
- **Reverse Geocode on Map Click** (أيقونة مميزة بشكل تصويب مع دبوس) — انقر على أي موقع في لوحة الخريطة لتحويل النقطة إلى WGS 84 (`EPSG:4326`) وفحص التسلسل الهرمي الإداري الكامل لها في اللوحة الجانبية.
- **Locator Bar (`Ctrl+K`)** — اكتب `mw <query>` لإجراء بحث مُخمد الاهتزاز وقابل للإلغاء ضد `/v1/autocomplete` (مع الرجوع الاحتياطي إلى `/geocode`).

### صندوق أدوات المعالجة (`Mailwoman > Addresses`)

- **Geocode addresses (`mailwoman:geocode`)** — يقيّم حقلاً أو تعبيرًا في QGIS، ويبث المعالم في دفعات محدودة عبر طلبات `POST /batch` متزامنة مع keep-alive، ويُخرج نقاط WGS 84 (`EPSG:4326`) مزوّدة بالمكونات المحللة، والمستوى، والحالة المعرفية، والمصدر، والإسناد، وأعمدة اختيارية للمنشأ وضمان الجودة.
- **Parse addresses into components (`mailwoman:parse`)** — يقسّم حقول أو تعبيرات العناوين إلى أعمدة `mw_*` مهيكلة مع الحفاظ على الهندسة ونظام الإحداثيات المرجعي (CRS). يعمل دون حزم بيانات.
- **Reverse geocode points (`mailwoman:reverse`)** — يحوّل النقاط من أي نظام إحداثيات مسقط أو جغرافي إلى `EPSG:4326`، ويستعلم من `GET /reverse` مع مرشحات اختيارية `layers` و`limit`، ويضيف أعمدة التسلسل الهرمي المُثراة.
- **Format and canonicalize addresses (`mailwoman:format`)** — يصيغ أعمدة المكونات إلى عناوين بريدية منسقة حسب البلد (`mw_formatted`) ومفاتيح إزالة التكرار (`mw_canonical_key`) عبر `POST /format`. يعمل دون حزم بيانات.

*(يستهدف مسارات Mailwoman v13+ الأصلية دون بادئة على المنفذ `9895`. كما يتيح خادم Mailwoman الموحّد على المنفذ `9895` واجهات OGC API Features وDGGS مباشرةً لمصدر بيانات WFS / OGC API Features المدمج في QGIS.)*

## التطوير والاختبار

```bash
uv sync
uv run ruff check
uv run ruff format --check
uv run mypy
uv run bandit -c pyproject.toml -r mailwoman
uv run pytest
uv run python scripts/package.py --check

# Headless QGIS integration tests + 10,000-row streaming benchmark (inside QGIS container)
QT_QPA_PLATFORM=offscreen python3 -m unittest -v tests/test_qgis_headless.py
```

## الترخيص

مرخّص بموجب GNU General Public License, version 2 or later ([LICENSE](LICENSE)). تُعد الإضافة عميل HTTP مستقلاً ومشغّل عمليات خارجي ولا تحتوي على أي شيفرة من محرك Mailwoman. تحتفظ البيانات التي يُرجعها خادم Mailwoman بترخيص مصدرها وإسنادها (`mw_credit`).

</div>

<p align="center">
  <a href="./README.md"><img src="https://img.shields.io/badge/lang-English-334155?style=flat-square" alt="English"></a>
  <a href="./README.de.md"><img src="https://img.shields.io/badge/lang-Deutsch-334155?style=flat-square" alt="Deutsch"></a>
  <a href="./README.es.md"><img src="https://img.shields.io/badge/lang-Espa%C3%B1ol-334155?style=flat-square" alt="Español"></a>
  <a href="./README.fr.md"><img src="https://img.shields.io/badge/lang-Fran%C3%A7ais-334155?style=flat-square" alt="Français"></a>
  <a href="./README.it.md"><img src="https://img.shields.io/badge/lang-Italiano-334155?style=flat-square" alt="Italiano"></a>
  <a href="./README.pt-BR.md"><img src="https://img.shields.io/badge/lang-Portugu%C3%AAs%20(BR)-334155?style=flat-square" alt="Português (Brasil)"></a>
  <a href="./README.ar.md"><img src="https://img.shields.io/badge/lang-%D8%A7%D9%84%D8%B9%D8%B1%D8%A8%D9%8A%D8%A9-334155?style=flat-square" alt="العربية"></a>
  <a href="./README.zh-Hans.md"><img src="https://img.shields.io/badge/lang-%E7%AE%80%E4%BD%93%E4%B8%AD%E6%96%87-334155?style=flat-square" alt="简体中文"></a>
  <a href="./README.zh-Hant.md"><img src="https://img.shields.io/badge/lang-%E7%B9%81%E9%AB%94%E4%B8%AD%E6%96%87-1d40bc?style=flat-square" alt="繁體中文"></a>
  <a href="./README.ja.md"><img src="https://img.shields.io/badge/lang-%E6%97%A5%E6%9C%AC%E8%AA%9E-334155?style=flat-square" alt="日本語"></a>
  <a href="./README.ko.md"><img src="https://img.shields.io/badge/lang-%ED%95%9C%EA%B5%AD%EC%96%B4-334155?style=flat-square" alt="한국어"></a>
</p>

# 適用於 QGIS 的 Mailwoman 地址地理編碼器

一款採 GPL-2.0-or-later 授權的純 HTTP QGIS 外掛程式，可將 QGIS 連線至由 QGIS 託管的本機 [Mailwoman](https://mailwoman.post) 伺服器（預設埠 `9895`）或貴組織的 Mailwoman API 伺服器，提供互動式地址檢視、點擊反向地理編碼、定位器（Locator）搜尋與串流批次處理演算法。

此外掛程式不包含任何 Mailwoman 引擎程式碼，也不需要在 QGIS 內安裝第三方 pip 套件，支援 QGIS 3.34 至 4.x（同時相容 Qt5 與 Qt6）。

## 快速開始

1. 一次性安裝 Mailwoman CLI（Node.js 24+）：

```bash
npm install -g mailwoman
```

*(若本機已有 `npx`，外掛程式亦可自動透過 `npx --yes mailwoman` 執行。)*

2. 從 QGIS 外掛程式儲存庫（`https://plugins.qgis.org/plugins/mailwoman/`）安裝 **Mailwoman Address Geocoder**，或透過 **Plugins > Manage and Install Plugins > Install from ZIP** 使用發行壓縮檔（`mailwoman-2.1.0.zip`）安裝。
3. 點擊工具列上的 **Mailwoman** 印章圖示開啟 **Search & Inspect** 面板。在預設的 **Local server (managed by QGIS)** 模式下，QGIS 會在背景自動啟動 `mailwoman serve --host 127.0.0.1 --port 9895 --cpus 1`（或沿用已在埠 `9895` 執行的伺服器），並在關閉 QGIS 時乾淨地停止由 QGIS 啟動的伺服器。
4. 在面板中（或於 **Settings > Options > Mailwoman**）點擊 **Install Places Data**，下載用於正向與反向地理編碼的地名庫資料（`mailwoman data pull places`）。地址解析與格式化無須任何資料套件即可立即使用。

## 功能特色

### 託管本機伺服器與統一設定（`Settings > Options > Mailwoman`）

- **Local server (managed by QGIS)** *(預設)* — 自動在 `PATH`、`nvm`、`volta`、`fnm`、Homebrew 與 Windows npm 目錄中偵測已安裝的 `mailwoman` CLI 或 `npx`；提供 **Start / Stop / Restart** 控制項管理 `http://127.0.0.1:9895`，並包含可選的 `MAILWOMAN_DATA_ROOT` 資料夾選擇器、一鍵 **Install Places Data** 與可切換顯示的 **Server Log**。
- **Remote or externally managed server** — 指向任何團隊 Mailwoman 伺服器 URL，支援 `QgsAuthManager` 憑證選擇器或 Bearer 權杖備援，並透過 `QgsTask` 非同步執行 **Test Connection**。
- **Advanced: Batching & Concurrency** — 可折疊區段，可設定批次大小（`1..500`，預設 `100`）、工作並行數（`1..8`，預設 `4`）與請求逾時（`30s`）。

### 互動式工具（工具列與 `Plugins > Mailwoman`）

- **Search & Inspect Panel**（Mailwoman 印章圖示）— 精簡的即時伺服器狀態列、非同步地理編碼與解析、地圖中心偏好、`functional`/`legal` 設定檔與落點偏好（`auto`、`rooftop`、`entrance`、`parcel`、`access`）、**Zoom & Pin**、匯出至暫存圖層 `Mailwoman Pins`、**Copy Coordinates** 與 **Copy Formatted**（`POST /format`）。
- **Reverse Geocode on Map Click**（專屬準星圖釘圖示）— 點擊地圖畫布上任意位置，即可將該點轉換為 WGS 84（`EPSG:4326`）並在停靠面板中檢視完整的行政階層。
- **Locator Bar (`Ctrl+K`)** — 輸入 `mw <query>` 針對 `/v1/autocomplete` 進行具防抖且可取消的搜尋（自動備援至 `/geocode`）。

### 處理工具箱（`Mailwoman > Addresses`）

- **Geocode addresses (`mailwoman:geocode`)** — 評估欄位或 QGIS 運算式，以並行 keep-alive `POST /batch` 請求分塊串流處理圖徵，輸出包含解析元件、層級、認知狀態、來源、出處標示及可選來源追蹤與品質檢查欄位的 WGS 84（`EPSG:4326`）點位。
- **Parse addresses into components (`mailwoman:parse`)** — 將地址欄位或運算式拆分為結構化的 `mw_*` 欄位，同時保留幾何與坐標參考系統（CRS）。無須資料套件即可使用。
- **Reverse geocode points (`mailwoman:reverse`)** — 將任何投影或地理 CRS 的點位轉換為 `EPSG:4326`，搭配可選的 `layers` 與 `limit` 篩選條件查詢 `GET /reverse`，並附加豐富的階層欄位。
- **Format and canonicalize addresses (`mailwoman:format`)** — 透過 `POST /format` 將元件欄位轉換為各國格式的郵政地址（`mw_formatted`）與去重複鍵值（`mw_canonical_key`）。無須資料套件即可使用。

*(針對埠 `9895` 上 Mailwoman v13+ 無前綴原生路由設計。埠 `9895` 上的 Mailwoman 統一伺服器亦直接向 QGIS 內建的 WFS / OGC API Features 資料來源提供 OGC API Features 與 DGGS。)*

## 開發與測試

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

## 授權條款

依 GNU General Public License, version 2 or later（[LICENSE](LICENSE)）授權。本外掛程式為獨立的 HTTP 用戶端與外部程序執行器，不含任何 Mailwoman 引擎程式碼。由 Mailwoman 伺服器回傳的資料保留其原始授權與出處標示（`mw_credit`）。

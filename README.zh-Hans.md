<p align="center">
  <a href="./README.md"><img src="https://img.shields.io/badge/lang-English-334155?style=flat-square" alt="English"></a>
  <a href="./README.de.md"><img src="https://img.shields.io/badge/lang-Deutsch-334155?style=flat-square" alt="Deutsch"></a>
  <a href="./README.es.md"><img src="https://img.shields.io/badge/lang-Espa%C3%B1ol-334155?style=flat-square" alt="Español"></a>
  <a href="./README.fr.md"><img src="https://img.shields.io/badge/lang-Fran%C3%A7ais-334155?style=flat-square" alt="Français"></a>
  <a href="./README.it.md"><img src="https://img.shields.io/badge/lang-Italiano-334155?style=flat-square" alt="Italiano"></a>
  <a href="./README.pt-BR.md"><img src="https://img.shields.io/badge/lang-Portugu%C3%AAs%20(BR)-334155?style=flat-square" alt="Português (Brasil)"></a>
  <a href="./README.ar.md"><img src="https://img.shields.io/badge/lang-%D8%A7%D9%84%D8%B9%D8%B1%D8%A8%D9%8A%D8%A9-334155?style=flat-square" alt="العربية"></a>
  <a href="./README.zh-Hans.md"><img src="https://img.shields.io/badge/lang-%E7%AE%80%E4%BD%93%E4%B8%AD%E6%96%87-1d40bc?style=flat-square" alt="简体中文"></a>
  <a href="./README.zh-Hant.md"><img src="https://img.shields.io/badge/lang-%E7%B9%81%E9%AB%94%E4%B8%AD%E6%96%87-334155?style=flat-square" alt="繁體中文"></a>
  <a href="./README.ja.md"><img src="https://img.shields.io/badge/lang-%E6%97%A5%E6%9C%AC%E8%AA%9E-334155?style=flat-square" alt="日本語"></a>
  <a href="./README.ko.md"><img src="https://img.shields.io/badge/lang-%ED%95%9C%EA%B5%AD%EC%96%B4-334155?style=flat-square" alt="한국어"></a>
</p>

# 适用于 QGIS 的 Mailwoman 地址地理编码器

一款遵循 GPL-2.0-or-later 许可的纯 HTTP QGIS 插件，可将 QGIS 连接到本地由 QGIS 托管的 [Mailwoman](https://mailwoman.post) 服务器（默认端口 `9895`）或您所在组织的 Mailwoman API 服务器，支持交互式地址检查、地图点击逆向地理编码、定位器（Locator）搜索以及流式批量处理算法。

本插件不含任何 Mailwoman 引擎代码，也无需在 QGIS 内安装任何第三方 pip 包。支持 QGIS 3.34 至 4.x（同时兼容 Qt5 与 Qt6）。

## 快速开始

1. 一次性安装 Mailwoman CLI（需要 Node.js 24+）：

```bash
npm install -g mailwoman
```

*(如果您的计算机上已有 `npx`，插件也可以通过 `npx --yes mailwoman` 自动运行。)*

2. 从 QGIS 插件仓库（`https://plugins.qgis.org/plugins/mailwoman/`）安装 **Mailwoman Address Geocoder**，或通过 **Plugins > Manage and Install Plugins > Install from ZIP** 使用发行归档文件（`mailwoman-2.1.0.zip`）进行安装。
3. 点击工具栏上的 **Mailwoman** 印章图标打开 **Search & Inspect** 面板。在默认的 **Local server (managed by QGIS)** 模式下，QGIS 会自动在后台启动 `mailwoman serve --host 127.0.0.1 --port 9895 --cpus 1`（或接管已在端口 `9895` 上运行的服务器），并在退出 QGIS 时干净地停止由 QGIS 启动的服务器。
4. 在面板中（或在 **Settings > Options > Mailwoman** 中）点击 **Install Places Data** 以下载用于正向和逆向地理编码的地名库数据（`mailwoman data pull places`）。地址解析和格式化无需任何数据包即可立即使用。

## 功能特性

### 托管本地服务器与统一设置（`Settings > Options > Mailwoman`）

- **Local server (managed by QGIS)** *(默认)* — 自动在 `PATH`、`nvm`、`volta`、`fnm`、Homebrew 和 Windows npm 目录中检测已安装的 `mailwoman` CLI 或 `npx`；提供 **Start / Stop / Restart** 控件管理 `http://127.0.0.1:9895`，支持可选的 `MAILWOMAN_DATA_ROOT` 目录选择器、一键 **Install Places Data** 以及可切换显示的 **Server Log**。
- **Remote or externally managed server** — 指向任意团队 Mailwoman 服务器 URL，支持 `QgsAuthManager` 凭据选择器或 Bearer 令牌回退，以及基于 `QgsTask` 的异步 **Test Connection**。
- **Advanced: Batching & Concurrency** — 可折叠配置区域，用于设置批处理大小（`1..500`，默认 `100`）、工作并发数（`1..8`，默认 `4`）和请求超时（`30s`）。

### 交互式工具（工具栏与 `Plugins > Mailwoman`）

- **Search & Inspect Panel**（Mailwoman 印章图标）— 紧凑的实时服务器状态条、异步地理编码与解析、地图中心偏置、`functional`/`legal` 配置文件与落点偏好（`auto`、`rooftop`、`entrance`、`parcel`、`access`）、**Zoom & Pin**、导出到临时图层 `Mailwoman Pins`、**Copy Coordinates** 以及 **Copy Formatted**（`POST /format`）。
- **Reverse Geocode on Map Click**（独立的十字准星图钉图标）— 点击地图画布上的任意位置，将该点转换为 WGS 84（`EPSG:4326`）并在停靠面板中查看其完整的行政区划层级。
- **Locator Bar (`Ctrl+K`)** — 输入 `mw <query>` 对 `/v1/autocomplete` 执行带防抖且可取消的搜索（自动回退到 `/geocode`）。

### 处理工具箱（`Mailwoman > Addresses`）

- **Geocode addresses (`mailwoman:geocode`)** — 计算字段或 QGIS 表达式，使用并发 keep-alive `POST /batch` 请求按有界分块流式处理要素，输出包含解析后组件、级别、认知状态、来源、署名以及可选溯源和质检列的 WGS 84（`EPSG:4326`）点要素。
- **Parse addresses into components (`mailwoman:parse`)** — 将地址字段或表达式拆分为结构化的 `mw_*` 列，同时保留几何图形和坐标系（CRS）。无需数据包即可运行。
- **Reverse geocode points (`mailwoman:reverse`)** — 将任意投影或地理坐标系的点转换为 `EPSG:4326`，使用可选的 `layers` 和 `limit` 过滤器查询 `GET /reverse`，并追加丰富的行政层级列。
- **Format and canonicalize addresses (`mailwoman:format`)** — 通过 `POST /format` 将组件列渲染为符合各国规范的邮政地址（`mw_formatted`）及去重键（`mw_canonical_key`）。无需数据包即可运行。

*(面向端口 `9895` 上的 Mailwoman v13+ 无前缀原生路由。端口 `9895` 上的 Mailwoman 统一服务器还可直接向 QGIS 内置的 WFS / OGC API Features 数据源提供 OGC API Features 和 DGGS 服务。)*

## 开发与测试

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

## 许可证

遵循 GNU General Public License, version 2 or later（[LICENSE](LICENSE)）许可。本插件是独立的 HTTP 客户端和外部进程运行器，不包含任何 Mailwoman 引擎代码。Mailwoman 服务器返回的数据保留其源许可证和署名要求（`mw_credit`）。

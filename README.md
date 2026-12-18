<p align="center">
  <a href="./README.md"><img src="https://img.shields.io/badge/lang-English-1d40bc?style=flat-square" alt="English"></a>
  <a href="./README.de.md"><img src="https://img.shields.io/badge/lang-Deutsch-334155?style=flat-square" alt="Deutsch"></a>
  <a href="./README.es.md"><img src="https://img.shields.io/badge/lang-Espa%C3%B1ol-334155?style=flat-square" alt="Español"></a>
  <a href="./README.fr.md"><img src="https://img.shields.io/badge/lang-Fran%C3%A7ais-334155?style=flat-square" alt="Français"></a>
  <a href="./README.it.md"><img src="https://img.shields.io/badge/lang-Italiano-334155?style=flat-square" alt="Italiano"></a>
  <a href="./README.pt-BR.md"><img src="https://img.shields.io/badge/lang-Portugu%C3%AAs%20(BR)-334155?style=flat-square" alt="Português (Brasil)"></a>
  <a href="./README.ar.md"><img src="https://img.shields.io/badge/lang-%D8%A7%D9%84%D8%B9%D8%B1%D8%A8%D9%8A%D8%A9-334155?style=flat-square" alt="العربية"></a>
  <a href="./README.zh-Hans.md"><img src="https://img.shields.io/badge/lang-%E7%AE%80%E4%BD%93%E4%B8%AD%E6%96%87-334155?style=flat-square" alt="简体中文"></a>
  <a href="./README.zh-Hant.md"><img src="https://img.shields.io/badge/lang-%E7%B9%81%E9%AB%94%E4%B8%AD%E6%96%87-334155?style=flat-square" alt="繁體中文"></a>
  <a href="./README.ja.md"><img src="https://img.shields.io/badge/lang-%E6%97%A5%E6%9C%AC%E8%AA%9E-334155?style=flat-square" alt="日本語"></a>
  <a href="./README.ko.md"><img src="https://img.shields.io/badge/lang-%ED%95%9C%EA%B5%AD%EC%96%B4-334155?style=flat-square" alt="한국어"></a>
</p>

# Mailwoman Address Geocoder for QGIS

A GPL-2.0-or-later pure-HTTP QGIS plugin that connects QGIS to a local QGIS-managed [Mailwoman](https://mailwoman.post) server (default port `9895`) or your organization's Mailwoman API server for interactive address inspection, click-to-reverse-geocoding, Locator search, and streaming batch Processing algorithms.

The plugin contains zero Mailwoman engine code and requires no third-party pip packages inside QGIS. It runs on QGIS 3.34 through 4.x (both Qt5 and Qt6).

## Quick Start

1. Install the Mailwoman CLI once (Node.js 24+):

```bash
npm install -g mailwoman
```

*(If you already have `npx` on your machine, the plugin can also run via `npx --yes mailwoman` automatically.)*

2. Install **Mailwoman Address Geocoder** from the QGIS Plugins Repository (`https://plugins.qgis.org/plugins/mailwoman/`) or via **Plugins > Manage and Install Plugins > Install from ZIP** using a release archive (`mailwoman-2.1.0.zip`).
3. Click the **Mailwoman** seal icon on the toolbar to open the **Search & Inspect** panel. In default **Local server (managed by QGIS)** mode, QGIS automatically starts `mailwoman serve --host 127.0.0.1 --port 9895 --cpus 1` in the background (or adopts an already-running server on port `9895`) and stops QGIS-started servers cleanly when QGIS exits.
4. Click **Install Places Data** in the panel (or in **Settings > Options > Mailwoman**) to download gazetteer data (`mailwoman data pull places`) for forward and reverse geocoding. Address parsing and formatting work immediately with zero data packs.

## Features

### Managed Local Server & Unified Settings (`Settings > Options > Mailwoman`)

- **Local server (managed by QGIS)** *(default)* — Automatically detects your installed `mailwoman` CLI or `npx` across `PATH`, `nvm`, `volta`, `fnm`, Homebrew, and Windows npm directories; manages `http://127.0.0.1:9895` with **Start / Stop / Restart** controls, optional `MAILWOMAN_DATA_ROOT` folder picker, one-click **Install Places Data**, and a toggleable **Server Log**.
- **Remote or externally managed server** — Point at any team Mailwoman server URL with `QgsAuthManager` credential picker or Bearer token fallback and async `QgsTask` **Test Connection**.
- **Advanced: Batching & Concurrency** — Collapsible section for batch size (`1..500`, default `100`), worker concurrency (`1..8`, default `4`), and request timeout (`30s`).

### Interactive Tools (Toolbar & `Plugins > Mailwoman`)

- **Search & Inspect Panel** (Mailwoman seal icon) — Compact live server status strip, async Geocode & Parse, map-center bias, `functional`/`legal` profile and placement preference (`auto`, `rooftop`, `entrance`, `parcel`, `access`), **Zoom & Pin**, scratch `Mailwoman Pins` layer export, **Copy Coordinates**, and **Copy Formatted** (`POST /format`).
- **Reverse Geocode on Map Click** (distinct crosshair-pin icon) — Click any location on the map canvas to transform the point to WGS 84 (`EPSG:4326`) and inspect its full administrative hierarchy in the dock panel.
- **Locator Bar (`Ctrl+K`)** — Type `mw <query>` for debounced, cancellable search against `/v1/autocomplete` (falling back to `/geocode`).

### Processing Toolbox (`Mailwoman > Addresses`)

- **Geocode addresses (`mailwoman:geocode`)** — Evaluates a field or QGIS expression, streams features in bounded chunks with concurrent keep-alive `POST /batch` requests, and outputs WGS 84 (`EPSG:4326`) points with parsed components, tier, epistemic status, source, credit, and optional provenance & QA columns.
- **Parse addresses into components (`mailwoman:parse`)** — Splits address fields or expressions into structured `mw_*` columns while preserving geometry and CRS. Works without data packs.
- **Reverse geocode points (`mailwoman:reverse`)** — Transforms points from any projected or geographic CRS to `EPSG:4326`, queries `GET /reverse` with optional `layers` and `limit` filters, and appends enriched hierarchy columns.
- **Format and canonicalize addresses (`mailwoman:format`)** — Renders component columns into country-formatted postal addresses (`mw_formatted`) and deduplication keys (`mw_canonical_key`) via `POST /format`. Works without data packs.

*(Targets Mailwoman v13+ unprefixed native routes on port `9895`. Mailwoman's unified server on port `9895` also exposes OGC API Features and DGGS directly to QGIS's built-in WFS / OGC API Features data source.)*

## Development & Testing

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

## License

Licensed under the GNU General Public License, version 2 or later ([LICENSE](LICENSE)). The plugin is a standalone HTTP client and external process runner and contains no Mailwoman engine code. Data returned by a Mailwoman server retains its source license and attribution (`mw_credit`).

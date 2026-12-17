# Mailwoman Address Geocoder for QGIS

A GPL-2.0-or-later pure-HTTP QGIS plugin that connects QGIS to any [Mailwoman](https://mailwoman.post) API server for interactive address inspection, click-to-reverse-geocoding, Locator search, and streaming batch Processing algorithms.

The plugin contains zero Mailwoman engine code and requires no third-party pip packages inside QGIS. It runs on QGIS 3.34 through 4.x (both Qt5 and Qt6).

## Quick Start

1. Start a local Mailwoman API server (default port `3000`) or use your team's server:

```bash
npx mailwoman serve
# Optional: pull gazetteer and address-point data packs for geocoding & reverse lookup
npx mailwoman data pull
```

2. Install **Mailwoman Address Geocoder** from the QGIS Plugins Repository (`https://plugins.qgis.org/plugins/mailwoman/`) or via **Plugins > Manage and Install Plugins > Install from ZIP** using a release archive (`mailwoman.zip`).
3. Click the **Mailwoman** toolbar icon to open the **Search & Inspect** panel, or open **Plugins > Mailwoman > Getting Started & Server Setup…** to verify your server connection.

## Features

### Interactive Tools (Toolbar & `Plugins > Mailwoman`)

- **Search & Inspect Panel** — Geocode or parse single addresses asynchronously, toggle map-center bias, choose `functional`/`legal` profile and coordinate placement preference (`auto`, `rooftop`, `entrance`, `parcel`, `access`), zoom & pin on the canvas, save points into a scratch `Mailwoman Pins` layer, copy coordinates, or copy country-formatted addresses via `POST /v1/format`.
- **Reverse Geocode on Map Click** — Click any location on the map canvas to transform the point to WGS 84 (`EPSG:4326`) and inspect its full administrative hierarchy in the dock panel.
- **Locator Bar (`Ctrl+K`)** — Type `mw <query>` for debounced, cancellable search against `/v1/autocomplete` (falling back to `/v1/geocode`). Picking a result transforms the coordinate into the project CRS, pans and zooms the map canvas, and drops a `QgsVertexMarker` pin.
- **Getting Started & Server Setup** — Copy-paste local setup commands, links to [mailwoman.post/guides/use-qgis-plugin](https://mailwoman.post/guides/use-qgis-plugin), and a live non-blocking connection check.

### Processing Toolbox (`Mailwoman > Addresses`)

- **Geocode addresses (`mailwoman:geocode`)** — Evaluates a field or QGIS expression, streams features in bounded chunks with concurrent keep-alive `POST /v1/batch` requests, and outputs WGS 84 (`EPSG:4326`) points with parsed components, tier, epistemic status, source, and credit columns. Enable **Include provenance & QA columns** to also emit `mw_dependent_locality`, `mw_placement`, `mw_kind`, `mw_altitude_m`, `mw_admin_coherence`, `mw_corroboration_status`, `mw_corroboration_m`, and `mw_support_depth`.
- **Parse addresses into components (`mailwoman:parse`)** — Splits address fields or expressions into structured `mw_*` columns while preserving the input layer's geometry and CRS. Works without geocoding data packs.
- **Reverse geocode points (`mailwoman:reverse`)** — Transforms points from any projected or geographic CRS to `EPSG:4326`, queries `GET /v1/reverse` with optional `layers` and `limit` filters, and appends `mw_wof_id`, `mw_place_name`, `mw_placetype`, `mw_neighbourhood`, `mw_locality`, `mw_county`, `mw_region`, `mw_country`, `mw_containment`, `mw_distance_km`, and `mw_error`.
- **Format and canonicalize addresses (`mailwoman:format`)** — Renders component columns (auto-matching `mw_*` columns) into country-formatted postal addresses (`mw_formatted`) and deduplication keys (`mw_canonical_key`) via `POST /v1/format`. Works without geocoding data packs.

### Settings (`Settings > Options > Mailwoman`)

- Base URL configuration defaulting to `http://127.0.0.1:3000` (`npx mailwoman serve`), plus `QgsAuthManager` credential picker and optional Bearer token fallback (`Authorization: Bearer <token>`).
- Configurable batch size (`1..500`, default `100`), worker concurrency (`1..8`, default `4`), and request timeout.
- Non-blocking **Test Connection** button backed by an asynchronous `QgsTask` reporting model and loaded data packs.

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

Licensed under the GNU General Public License, version 2 or later ([LICENSE](LICENSE)). The plugin is a standalone HTTP client and contains no Mailwoman engine code. Data returned by a Mailwoman server retains its source license and attribution (`mw_credit`).

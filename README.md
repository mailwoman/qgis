# Mailwoman for QGIS

A GPL-2.0-or-later pure-HTTP QGIS plugin that connects QGIS to any [Mailwoman](https://mailwoman.post) API server for geocoding, address parsing, reverse geocoding, and interactive Locator search.

The plugin contains zero Mailwoman engine code and requires no third-party pip packages inside QGIS. It runs on QGIS 3.34 through 4.x (both Qt5 and Qt6).

## Features

### Processing Toolbox (`Mailwoman > Addresses`)

- **Geocode addresses (`mailwoman:geocode`)** — Evaluates a single field (`"address"`) or multi-column QGIS expression (`concat("street", ', ', "city", ' ', "postcode")`), streams features in bounded chunks with concurrent keep-alive `POST /v1/batch` requests, and outputs WGS 84 (`EPSG:4326`) points with parsed components (`mw_house_number`, `mw_street`, `mw_unit`, `mw_locality`, `mw_region`, `mw_postcode`, `mw_country`, `mw_resolution_tier`, `mw_epistemic_status`, `mw_error`, plus source/credit columns).
- **Parse addresses into components (`mailwoman:parse`)** — Splits address fields or expressions into structured `mw_*` columns while preserving the input layer's geometry and CRS. Uses `POST /v1/parse/batch` with automatic fallback to `POST /v1/parse` on older servers.
- **Reverse geocode points (`mailwoman:reverse`)** — Takes any point layer, automatically transforms coordinates from projected or geographic CRSs to `EPSG:4326`, queries `GET /v1/reverse` concurrently in bounded windows, and appends hierarchy columns (`mw_place_name`, `mw_placetype`, `mw_locality`, `mw_region`, `mw_country`, `mw_containment`, `mw_error`).

### Locator Bar (`Ctrl+K`)

Type `mw <query>` in the QGIS Locator bar for debounced, cancellable search against `/v1/autocomplete` (falling back to `/v1/geocode`). Picking a result transforms the coordinate into the project CRS, pans and zooms the map canvas, and drops a `QgsVertexMarker` pin.

### Settings (`Settings > Options > Mailwoman`)

- Base URL configuration with one-click presets for the hosted demo (`https://api.mailwoman.post`) or a local server (`http://127.0.0.1:7788`).
- `QgsAuthManager` credential picker with optional Bearer token fallback (`Authorization: Bearer <token>`).
- Configurable batch size (`1..500`, default `100`), worker concurrency (`1..8`, default `4`), and request timeout.
- Non-blocking **Test Connection** button backed by an asynchronous `QgsTask`.

## Installation

1. Build or download `mailwoman_qgis.zip` (`python3 scripts/package.py --check`).
2. In QGIS: **Plugins > Manage and Install Plugins > Install from ZIP**.
3. Open **Settings > Options > Mailwoman** to configure your server URL and click **Test Connection**.

## Development & Testing

```bash
# Pure-Python unit tests (no QGIS required)
python3 -m unittest discover -s tests -p "test_client.py"
python3 -m unittest discover -s tests -p "test_streaming.py"
python3 -m unittest discover -s tests -p "test_results.py"
python3 -m unittest discover -s tests -p "test_locator_and_options.py"

# Build & validate the QGIS plugin archive
python3 scripts/package.py --check

# Headless QGIS integration tests + 10,000-row streaming benchmark
QT_QPA_PLATFORM=offscreen python3 -m unittest tests/test_qgis_headless.py
```

## License

Licensed under the GNU General Public License, version 2 or later ([LICENSE](LICENSE)). The plugin is a standalone HTTP client and contains no Mailwoman engine code. Data returned by a Mailwoman server retains its source license and attribution (`mw_credit`).

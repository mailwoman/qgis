# Mailwoman for QGIS

A QGIS plugin that geocodes and parses address tables with a [Mailwoman](https://mailwoman.post) server.

It adds two algorithms to the Processing Toolbox, under **Mailwoman › Addresses**:

- **Geocode addresses** makes a point layer (WGS 84) from a text field. Each feature keeps its input
  attributes and gets Mailwoman's answer in fields prefixed `mw_`:

  | Field | Contents |
  | --- | --- |
  | `mw_status` | `ok`, `no_match` or `error` |
  | `mw_lat`, `mw_lon` | Coordinate |
  | `mw_tier` | Resolution tier: `address_point`, `interpolated`, `street`, `postcode`, `admin`, `venue` or `plus_code` |
  | `mw_epistemic` | What may be claimed about the coordinate, e.g. `designated` or `observed` |
  | `mw_uncert_m` | Uncertainty radius in metres, when the tier reports one |
  | `mw_house` … `mw_country` | Parsed and resolved components |
  | `mw_source`, `mw_release` | Register row that supplied the coordinate, e.g. `openstreetmap:nz` |
  | `mw_credit` | Attribution the source requires (set for OpenStreetMap data) |
  | `mw_error` | Error for this row |

  Addresses go to the server in batches of up to 500, and each distinct address is sent once.
  Rows without a match keep a NULL geometry unless you uncheck *Keep rows without a match*.

- **Parse addresses into components** adds one column per component (`mw_house_number`, `mw_street`,
  `mw_locality`, `mw_postcode`, …) and keeps the layer's geometry. It looks up no coordinates, so it
  works without a gazetteer on the server.

Both run in batch mode and in graphical models like any other Processing algorithm.

## Requirements

- QGIS 4.2 or later.
- A running Mailwoman server. With Node.js 24.18 or later:

  ```bash
  npx mailwoman serve --host 127.0.0.1 --port 7788 --cpus 2
  ```

  Geocoding also needs the gazetteer on the server (`npx mailwoman data pull candidate`). See
  [Run the API server](https://mailwoman.post/docs/developers/tutorials/run-the-api-server) for details.

The server has no authentication. Bind it to `127.0.0.1` unless it sits behind something that has.

## Install

1. Download `mailwoman_qgis.zip` from the releases page.
2. In QGIS: **Plugins › Manage and Install Plugins › Install from ZIP**.
3. **Plugins › Mailwoman › Mailwoman server…**: enter the server URL (default `http://127.0.0.1:7788`).
   The plugin checks the URL against the server's `/health` route before saving it.

Each algorithm also has an advanced *Mailwoman server* parameter that overrides the setting for one run.

## Development

The HTTP client (`client.py`) and the result mapping (`results.py`) do not import QGIS. The tests use a
stand-in server that returns the same response shapes as `mailwoman serve`.

```bash
# Client and mapping tests: any Python 3.10+
python -m pytest tests/test_client.py tests/test_results.py

# Algorithm tests: QGIS's Python, headless
QT_QPA_PLATFORM=offscreen PYTHONPATH=<qgis prefix>/share/qgis/python python -m pytest
```

Build the installable zip with `python scripts/package.py`.

## License

This plugin is licensed under the GNU General Public License, version 2 or later (see `LICENSE`).
It only makes HTTP requests to a Mailwoman server and contains no Mailwoman code. Mailwoman itself is
licensed separately (AGPL-3.0 or commercial).

Data returned by the server keeps its own license. Results built from OpenStreetMap data carry the
credit in `mw_credit`; keep it when you publish maps or data made from them.

<p align="center">
  <a href="./README.md"><img src="https://img.shields.io/badge/lang-English-334155?style=flat-square" alt="English"></a>
  <a href="./README.de.md"><img src="https://img.shields.io/badge/lang-Deutsch-1d40bc?style=flat-square" alt="Deutsch"></a>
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

# Mailwoman Adress-Geocoder für QGIS

Ein reines HTTP-QGIS-Plugin unter GPL-2.0-or-later, das QGIS mit einem lokalen, von QGIS verwalteten [Mailwoman](https://mailwoman.post)-Server (Standardport `9895`) oder dem Mailwoman-API-Server Ihrer Organisation verbindet – für interaktive Adressprüfung, Klick-Rückwärts-Geokodierung, Locator-Suche und Streaming-Batch-Verarbeitungsalgorithmen.

Das Plugin enthält keinerlei Mailwoman-Engine-Code und benötigt keine Drittanbieter-pip-Pakete innerhalb von QGIS. Es läuft unter QGIS 3.34 bis 4.x (sowohl Qt5 als auch Qt6).

## Schnellstart

1. Installieren Sie die Mailwoman-CLI einmalig (Node.js 24+):

```bash
npm install -g mailwoman
```

*(Wenn `npx` bereits auf Ihrem Rechner vorhanden ist, kann das Plugin automatisch auch über `npx --yes mailwoman` ausgeführt werden.)*

2. Installieren Sie **Mailwoman Address Geocoder** über das QGIS Plugins Repository (`https://plugins.qgis.org/plugins/mailwoman/`) oder über **Plugins > Manage and Install Plugins > Install from ZIP** mit einem Release-Archiv (`mailwoman-2.1.0.zip`).
3. Klicken Sie in der Werkzeugleiste auf das **Mailwoman**-Siegel-Symbol, um das Panel **Search & Inspect** zu öffnen. Im Standardmodus **Local server (managed by QGIS)** startet QGIS automatisch `mailwoman serve --host 127.0.0.1 --port 9895 --cpus 1` im Hintergrund (oder übernimmt einen bereits laufenden Server auf Port `9895`) und beendet von QGIS gestartete Server beim Schließen von QGIS sauber.
4. Klicken Sie im Panel (oder unter **Settings > Options > Mailwoman**) auf **Install Places Data**, um Gazetteer-Daten (`mailwoman data pull places`) für die Vorwärts- und Rückwärts-Geokodierung herunterzuladen. Adress-Parsing und -Formatierung funktionieren sofort ohne Datenpakete.

## Funktionen

### Verwalteter lokaler Server & einheitliche Einstellungen (`Settings > Options > Mailwoman`)

- **Local server (managed by QGIS)** *(Standard)* — Erkennt Ihre installierte `mailwoman`-CLI oder `npx` automatisch über `PATH`, `nvm`, `volta`, `fnm`, Homebrew und Windows-npm-Verzeichnisse; verwaltet `http://127.0.0.1:9895` mit Steuerungen für **Start / Stop / Restart**, optionaler Ordnerauswahl für `MAILWOMAN_DATA_ROOT`, Ein-Klick-**Install Places Data** und umschaltbarem **Server Log**.
- **Remote or externally managed server** — Verbindet sich mit jeder beliebigen Team-Mailwoman-Server-URL über die `QgsAuthManager`-Anmeldeinformationsauswahl oder Bearer-Token-Fallback sowie asynchronem `QgsTask`-**Test Connection**.
- **Advanced: Batching & Concurrency** — Einklappbarer Abschnitt für Batchgröße (`1..500`, Standard `100`), Worker-Parallelität (`1..8`, Standard `4`) und Anfrage-Timeout (`30s`).

### Interaktive Werkzeuge (Werkzeugleiste & `Plugins > Mailwoman`)

- **Search & Inspect Panel** (Mailwoman-Siegel-Symbol) — Kompakte Live-Statusleiste des Servers, asynchrone Geokodierung & Analyse, Gewichtung zur Kartenmitte, `functional`/`legal`-Profil und Platzierungspräferenz (`auto`, `rooftop`, `entrance`, `parcel`, `access`), **Zoom & Pin**, Export in den temporären Layer `Mailwoman Pins`, **Copy Coordinates** sowie **Copy Formatted** (`POST /format`).
- **Reverse Geocode on Map Click** (eigenes Fadenkreuz-Pin-Symbol) — Klicken Sie auf eine beliebige Stelle der Kartenfläche, um den Punkt nach WGS 84 (`EPSG:4326`) zu transformieren und seine vollständige Verwaltungshierarchie im Dock-Panel anzuzeigen.
- **Locator Bar (`Ctrl+K`)** — Geben Sie `mw <query>` für eine entprellte, abbrechbare Suche gegen `/v1/autocomplete` ein (mit Fallback auf `/geocode`).

### Verarbeitungswerkzeugkiste (`Mailwoman > Addresses`)

- **Geocode addresses (`mailwoman:geocode`)** — Wertet ein Feld oder einen QGIS-Ausdruck aus, streamt Features in begrenzten Blöcken mit parallelen Keep-Alive-`POST /batch`-Anfragen und erzeugt WGS-84-(`EPSG:4326`)-Punkte mit geparsten Komponenten, Tier, epistemischem Status, Quelle, Quellenangabe sowie optionalen Provenienz- und QA-Spalten.
- **Parse addresses into components (`mailwoman:parse`)** — Zerlegt Adressfelder oder Ausdrücke in strukturierte `mw_*`-Spalten unter Beibehaltung von Geometrie und KBS. Funktioniert ohne Datenpakete.
- **Reverse geocode points (`mailwoman:reverse`)** — Transformiert Punkte aus jedem projizierten oder geografischen KBS nach `EPSG:4326`, fragt `GET /reverse` mit optionalen `layers`- und `limit`-Filtern ab und hängt angereicherte Hierarchiespalten an.
- **Format and canonicalize addresses (`mailwoman:format`)** — Formatiert Komponentenspalten über `POST /format` in länderspezifische Postadressen (`mw_formatted`) und Deduplizierungsschlüssel (`mw_canonical_key`). Funktioniert ohne Datenpakete.

*(Richtet sich an Mailwoman v13+ mit nicht präfigierten nativen Routen auf Port `9895`. Der vereinheitlichte Mailwoman-Server auf Port `9895` stellt außerdem OGC API Features und DGGS direkt für die integrierte WFS-/OGC-API-Features-Datenquelle von QGIS bereit.)*

## Entwicklung & Tests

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

## Lizenz

Lizenziert unter der GNU General Public License, version 2 or later ([LICENSE](LICENSE)). Das Plugin ist ein eigenständiger HTTP-Client und externer Prozess-Runner und enthält keinen Mailwoman-Engine-Code. Von einem Mailwoman-Server zurückgegebene Daten behalten ihre jeweilige Quellenlizenz und Quellenangabe (`mw_credit`).

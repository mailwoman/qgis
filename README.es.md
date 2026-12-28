<p align="center">
  <a href="./README.md"><img src="https://mailwoman.post/img/badges/lang-en-inactive.svg" alt="English"></a>
  <a href="./README.de.md"><img src="https://mailwoman.post/img/badges/lang-de-inactive.svg" alt="Deutsch"></a>
  <a href="./README.es.md"><img src="https://mailwoman.post/img/badges/lang-es-active.svg" alt="Español"></a>
  <a href="./README.fr.md"><img src="https://mailwoman.post/img/badges/lang-fr-inactive.svg" alt="Français"></a>
  <a href="./README.it.md"><img src="https://mailwoman.post/img/badges/lang-it-inactive.svg" alt="Italiano"></a>
  <a href="./README.pt-BR.md"><img src="https://mailwoman.post/img/badges/lang-pt-BR-inactive.svg" alt="Português (Brasil)"></a>
  <a href="./README.ar.md"><img src="https://mailwoman.post/img/badges/lang-ar-inactive.svg" alt="العربية"></a>
  <a href="./README.zh-Hans.md"><img src="https://mailwoman.post/img/badges/lang-zh-Hans-inactive.svg" alt="简体中文"></a>
  <a href="./README.zh-Hant.md"><img src="https://mailwoman.post/img/badges/lang-zh-Hant-inactive.svg" alt="繁體中文"></a>
  <a href="./README.ja.md"><img src="https://mailwoman.post/img/badges/lang-ja-inactive.svg" alt="日本語"></a>
  <a href="./README.ko.md"><img src="https://mailwoman.post/img/badges/lang-ko-inactive.svg" alt="한국어"></a>
</p>

# Geocodificador de direcciones Mailwoman para QGIS

Un complemento de QGIS puramente HTTP bajo licencia GPL-2.0-or-later que conecta QGIS a un servidor local [Mailwoman](https://mailwoman.post) administrado por QGIS (la plataforma sin conexión de inteligencia de direcciones, puerto predeterminado `9895`) o al servidor API de Mailwoman de su organización para inspección interactiva de direcciones, geocodificación inversa con un clic, búsqueda en el Localizador y algoritmos de Procesos por lotes en streaming.

El complemento no contiene código del motor de Mailwoman y no requiere paquetes pip de terceros dentro de QGIS. Funciona en QGIS 3.34 hasta 4.x (tanto Qt5 como Qt6).

## Inicio rápido

1. Instale la CLI de Mailwoman una sola vez (Node.js 24+):

```bash
npm install -g mailwoman
```

*(Si ya dispone de `npx` en su equipo, el complemento también puede ejecutarse automáticamente mediante `npx --yes mailwoman`.)*

2. Instale **Mailwoman Address Geocoder** desde el QGIS Plugins Repository (`https://plugins.qgis.org/plugins/mailwoman/`) o mediante **Plugins > Manage and Install Plugins > Install from ZIP** utilizando un archivo de lanzamiento (`mailwoman-2.1.0.zip`).
3. Haga clic en el icono del sello **Mailwoman** en la barra de herramientas para abrir el panel **Search & Inspect**. En el modo predeterminado **Local server (managed by QGIS)**, QGIS inicia automáticamente `mailwoman serve --host 127.0.0.1 --port 9895 --cpus 1` en segundo plano (o adopta un servidor que ya se esté ejecutando en el puerto `9895`) y detiene limpiamente los servidores iniciados por QGIS cuando QGIS se cierra.
4. Haga clic en **Install Places Data** en el panel (o en **Settings > Options > Mailwoman**) para descargar los datos del nomenclátor (`mailwoman data pull places`) para geocodificación directa e inversa. El análisis y el formato de direcciones funcionan de inmediato sin paquetes de datos.

## Características

### Servidor local administrado y configuración unificada (`Settings > Options > Mailwoman`)

- **Local server (managed by QGIS)** *(predeterminado)* — Detecta automáticamente su CLI de `mailwoman` instalada o `npx` en `PATH`, `nvm`, `volta`, `fnm`, Homebrew y directorios npm de Windows; administra `http://127.0.0.1:9895` con controles **Start / Stop / Restart**, selector opcional de carpeta `MAILWOMAN_DATA_ROOT`, **Install Places Data** en un clic y un **Server Log** desplegable.
- **Remote or externally managed server** — Apunte a la URL de cualquier servidor Mailwoman del equipo con selector de credenciales `QgsAuthManager` o respaldo de token Bearer y **Test Connection** asíncrono mediante `QgsTask`.
- **Advanced: Batching & Concurrency** — Sección plegable para tamaño de lote (`1..500`, predeterminado `100`), concurrencia de trabajadores (`1..8`, predeterminado `4`) y tiempo de espera de solicitud (`30s`).

### Herramientas interactivas (barra de herramientas y `Plugins > Mailwoman`)

- **Search & Inspect Panel** (icono del sello Mailwoman) — Barra compacta de estado del servidor en tiempo real, geocodificación y análisis asíncronos, sesgo al centro del mapa, perfil `functional`/`legal` y preferencia de ubicación (`auto`, `rooftop`, `entrance`, `parcel`, `access`), **Zoom & Pin**, exportación a la capa temporal `Mailwoman Pins`, **Copy Coordinates** y **Copy Formatted** (`POST /format`).
- **Reverse Geocode on Map Click** (icono distintivo de mira con chincheta) — Haga clic en cualquier ubicación del lienzo del mapa para transformar el punto a WGS 84 (`EPSG:4326`) e inspeccionar toda su jerarquía administrativa en el panel acoplable.
- **Locator Bar (`Ctrl+K`)** — Escriba `mw <query>` para realizar búsquedas con rebote controlado y cancelables contra `/v1/autocomplete` (con respaldo en `/geocode`).

### Caja de herramientas de Procesos (`Mailwoman > Addresses`)

- **Geocode addresses (`mailwoman:geocode`)** — Evalúa un campo o una expresión de QGIS, procesa entidades en streaming por bloques acotados con solicitudes `POST /batch` concurrentes con keep-alive y genera puntos WGS 84 (`EPSG:4326`) con componentes analizados, nivel, estado epistémico, fuente, atribución y columnas opcionales de procedencia y control de calidad.
- **Parse addresses into components (`mailwoman:parse`)** — Divide campos o expresiones de direcciones en columnas estructuradas `mw_*` conservando la geometría y el SRC. Funciona sin paquetes de datos.
- **Reverse geocode points (`mailwoman:reverse`)** — Transforma puntos desde cualquier SRC proyectado o geográfico a `EPSG:4326`, consulta `GET /reverse` con filtros opcionales `layers` y `limit`, y añade columnas de jerarquía enriquecidas.
- **Format and canonicalize addresses (`mailwoman:format`)** — Convierte columnas de componentes en direcciones postales formateadas según el país (`mw_formatted`) y claves de deduplicación (`mw_canonical_key`) mediante `POST /format`. Funciona sin paquetes de datos.

*(Dirigido a las rutas nativas sin prefijo de Mailwoman v13+ en el puerto `9895`. El servidor unificado de Mailwoman en el puerto `9895` también expone OGC API Features y DGGS directamente a la fuente de datos WFS / OGC API Features integrada de QGIS.)*

## Desarrollo y pruebas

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

## Licencia

Con licencia GNU General Public License, version 2 or later ([LICENSE](LICENSE)). El complemento es un cliente HTTP independiente y ejecutor de procesos externos, y no contiene código del motor de Mailwoman. Los datos devueltos por un servidor de Mailwoman conservan su licencia de origen y su atribución (`mw_credit`).

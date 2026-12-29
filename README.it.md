<p align="center">
  <a href="./README.md"><img src="https://mailwoman.post/img/badges/lang-en-inactive.svg" alt="English"></a>
  <a href="./README.de.md"><img src="https://mailwoman.post/img/badges/lang-de-inactive.svg" alt="Deutsch"></a>
  <a href="./README.es.md"><img src="https://mailwoman.post/img/badges/lang-es-inactive.svg" alt="Español"></a>
  <a href="./README.fr.md"><img src="https://mailwoman.post/img/badges/lang-fr-inactive.svg" alt="Français"></a>
  <a href="./README.it.md"><img src="https://mailwoman.post/img/badges/lang-it-active.svg" alt="Italiano"></a>
  <a href="./README.pt-BR.md"><img src="https://mailwoman.post/img/badges/lang-pt-BR-inactive.svg" alt="Português (Brasil)"></a>
  <a href="./README.ar.md"><img src="https://mailwoman.post/img/badges/lang-ar-inactive.svg" alt="العربية"></a>
  <a href="./README.zh-Hans.md"><img src="https://mailwoman.post/img/badges/lang-zh-Hans-inactive.svg" alt="简体中文"></a>
  <a href="./README.zh-Hant.md"><img src="https://mailwoman.post/img/badges/lang-zh-Hant-inactive.svg" alt="繁體中文"></a>
  <a href="./README.ja.md"><img src="https://mailwoman.post/img/badges/lang-ja-inactive.svg" alt="日本語"></a>
  <a href="./README.ko.md"><img src="https://mailwoman.post/img/badges/lang-ko-inactive.svg" alt="한국어"></a>
</p>

# Geocodificatore di indirizzi Mailwoman per QGIS

Un plugin QGIS puramente HTTP con licenza GPL-2.0-or-later che collega QGIS a un server locale [Mailwoman](https://mailwoman.post) gestito da QGIS (la piattaforma offline di intelligence per gli indirizzi, porta predefinita `9895`) o al server API Mailwoman della tua organizzazione per l'ispezione interattiva degli indirizzi, la geocodifica inversa al clic, la ricerca nella barra Locator e algoritmi di Processing batch in streaming.

Il plugin non contiene codice del motore Mailwoman e non richiede pacchetti pip di terze parti in QGIS. Funziona su QGIS dalla 3.34 alla 4.x (sia Qt5 sia Qt6).

## Avvio rapido

1. Installa la CLI Mailwoman una sola volta (Node.js 24+):

```bash
npm install -g mailwoman
```

*(Se hai già `npx` sul sistema, il plugin può anche eseguirsi automaticamente tramite `npx --yes mailwoman`.)*

2. Installa **Mailwoman Address Geocoder** dal QGIS Plugins Repository (`https://plugins.qgis.org/plugins/mailwoman/`) oppure tramite **Plugins > Manage and Install Plugins > Install from ZIP** usando un archivio di rilascio (`mailwoman-2.1.1.zip`).
3. Fai clic sull'icona del sigillo **Mailwoman** nella barra degli strumenti per aprire il pannello **Search & Inspect**. Nella modalità predefinita **Local server (managed by QGIS)**, QGIS avvia automaticamente `mailwoman serve --host 127.0.0.1 --port 9895 --cpus 1` in background (oppure utilizza un server già in esecuzione sulla porta `9895`) e arresta in modo pulito i server avviati da QGIS alla chiusura di QGIS.
4. Fai clic su **Install Places Data** nel pannello (oppure in **Settings > Options > Mailwoman**) per scaricare i dati del gazetteer (`mailwoman data pull places`) per la geocodifica diretta e inversa. Il parsing e la formattazione degli indirizzi funzionano subito senza pacchetti di dati.

## Funzionalità

### Server locale gestito e impostazioni unificate (`Settings > Options > Mailwoman`)

- **Local server (managed by QGIS)** *(predefinito)* — Rileva automaticamente la CLI `mailwoman` installata o `npx` tra `PATH`, `nvm`, `volta`, `fnm`, Homebrew e le directory npm di Windows; gestisce `http://127.0.0.1:9895` con i controlli **Start / Stop / Restart**, selettore opzionale della cartella `MAILWOMAN_DATA_ROOT`, **Install Places Data** in un clic e un **Server Log** attivabile.
- **Remote or externally managed server** — Punta a qualsiasi URL di server Mailwoman aziendale con selettore credenziali `QgsAuthManager` o fallback con token Bearer e **Test Connection** asincrono tramite `QgsTask`.
- **Advanced: Batching & Concurrency** — Sezione comprimibile per dimensione batch (`1..500`, predefinito `100`), concorrenza dei worker (`1..8`, predefinito `4`) e timeout delle richieste (`30s`).

### Strumenti interattivi (barra degli strumenti e `Plugins > Mailwoman`)

- **Search & Inspect Panel** (icona del sigillo Mailwoman) — Barra compatta dello stato live del server, geocodifica e parsing asincroni, bias sul centro mappa, profilo `functional`/`legal` e preferenza di posizionamento (`auto`, `rooftop`, `entrance`, `parcel`, `access`), **Zoom & Pin**, esportazione nel layer temporaneo `Mailwoman Pins`, **Copy Coordinates** e **Copy Formatted** (`POST /format`).
- **Reverse Geocode on Map Click** (icona dedicata con mirino e puntina) — Fai clic in qualsiasi punto dell'area mappa per trasformare il punto in WGS 84 (`EPSG:4326`) e ispezionare la sua gerarchia amministrativa completa nel pannello agganciabile.
- **Locator Bar (`Ctrl+K`)** — Digita `mw <query>` per una ricerca con debounce e annullabile verso `/v1/autocomplete` (con fallback su `/geocode`).

### Strumenti di Processing (`Mailwoman > Addresses`)

- **Geocode addresses (`mailwoman:geocode`)** — Valuta un campo o un'espressione QGIS, trasmette le feature in blocchi delimitati con richieste concorrenti `POST /batch` in keep-alive e produce punti WGS 84 (`EPSG:4326`) con componenti analizzati, tier, stato epistemico, fonte, attribuzione e colonne opzionali di provenienza e QA.
- **Parse addresses into components (`mailwoman:parse`)** — Suddivide campi o espressioni di indirizzi in colonne strutturate `mw_*` preservando geometria e SR. Funziona senza pacchetti di dati.
- **Reverse geocode points (`mailwoman:reverse`)** — Trasforma i punti da qualsiasi SR proiettato o geografico a `EPSG:4326`, interroga `GET /reverse` con filtri opzionali `layers` e `limit` e aggiunge colonne gerarchiche arricchite.
- **Format and canonicalize addresses (`mailwoman:format`)** — Converte colonne di componenti in indirizzi postali formattati per paese (`mw_formatted`) e chiavi di deduplicazione (`mw_canonical_key`) tramite `POST /format`. Funziona senza pacchetti di dati.

*(Progettato per le rotte native senza prefisso di Mailwoman v13+ sulla porta `9895`. Il server unificato di Mailwoman sulla porta `9895` espone inoltre OGC API Features e DGGS direttamente alla sorgente dati WFS / OGC API Features integrata in QGIS.)*

## Sviluppo e test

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

## Licenza

Concesso in licenza secondo la GNU General Public License, version 2 or later ([LICENSE](LICENSE)). Il plugin è un client HTTP autonomo e un esecutore di processi esterni, e non contiene alcun codice del motore Mailwoman. I dati restituiti da un server Mailwoman mantengono la propria licenza d'origine e l'attribuzione (`mw_credit`).

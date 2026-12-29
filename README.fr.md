<p align="center">
  <a href="./README.md"><img src="https://mailwoman.post/img/badges/lang-en-inactive.svg" alt="English"></a>
  <a href="./README.de.md"><img src="https://mailwoman.post/img/badges/lang-de-inactive.svg" alt="Deutsch"></a>
  <a href="./README.es.md"><img src="https://mailwoman.post/img/badges/lang-es-inactive.svg" alt="Español"></a>
  <a href="./README.fr.md"><img src="https://mailwoman.post/img/badges/lang-fr-active.svg" alt="Français"></a>
  <a href="./README.it.md"><img src="https://mailwoman.post/img/badges/lang-it-inactive.svg" alt="Italiano"></a>
  <a href="./README.pt-BR.md"><img src="https://mailwoman.post/img/badges/lang-pt-BR-inactive.svg" alt="Português (Brasil)"></a>
  <a href="./README.ar.md"><img src="https://mailwoman.post/img/badges/lang-ar-inactive.svg" alt="العربية"></a>
  <a href="./README.zh-Hans.md"><img src="https://mailwoman.post/img/badges/lang-zh-Hans-inactive.svg" alt="简体中文"></a>
  <a href="./README.zh-Hant.md"><img src="https://mailwoman.post/img/badges/lang-zh-Hant-inactive.svg" alt="繁體中文"></a>
  <a href="./README.ja.md"><img src="https://mailwoman.post/img/badges/lang-ja-inactive.svg" alt="日本語"></a>
  <a href="./README.ko.md"><img src="https://mailwoman.post/img/badges/lang-ko-inactive.svg" alt="한국어"></a>
</p>

# Géocodeur d'adresses Mailwoman pour QGIS

Une extension QGIS purement HTTP sous licence GPL-2.0-or-later qui connecte QGIS à un serveur local [Mailwoman](https://mailwoman.post) géré par QGIS (la plateforme d'intelligence d'adresses hors ligne, port par défaut `9895`) ou au serveur API Mailwoman de votre organisation, pour l'inspection interactive d'adresses, le géocodage inverse au clic, la recherche dans le Localisateur et des algorithmes de Traitement par lots en streaming.

L'extension ne contient aucun code du moteur Mailwoman et ne nécessite aucun paquet pip tiers dans QGIS. Elle fonctionne sur QGIS 3.34 à 4.x (à la fois Qt5 et Qt6).

## Démarrage rapide

1. Installez la CLI Mailwoman une seule fois (Node.js 24+) :

```bash
npm install -g mailwoman
```

*(Si `npx` est déjà installé sur votre machine, l'extension peut également s'exécuter automatiquement via `npx --yes mailwoman`.)*

2. Installez **Mailwoman Address Geocoder** depuis le dépôt officiel d'extensions QGIS (`https://plugins.qgis.org/plugins/mailwoman/`) ou via **Plugins > Manage and Install Plugins > Install from ZIP** à l'aide d'une archive de version (`mailwoman-2.1.1.zip`).
3. Cliquez sur l'icône du sceau **Mailwoman** dans la barre d'outils pour ouvrir le panneau **Search & Inspect**. En mode par défaut **Local server (managed by QGIS)**, QGIS lance automatiquement `mailwoman serve --host 127.0.0.1 --port 9895 --cpus 1` en arrière-plan (ou reprend un serveur déjà en cours d'exécution sur le port `9895`) et arrête proprement les serveurs démarrés par QGIS à sa fermeture.
4. Cliquez sur **Install Places Data** dans le panneau (ou dans **Settings > Options > Mailwoman**) pour télécharger les données de répertoire géographique (`mailwoman data pull places`) nécessaires au géocodage direct et inverse. L'analyse et le formatage d'adresses fonctionnent immédiatement sans packs de données.

## Fonctionnalités

### Serveur local géré et paramètres unifiés (`Settings > Options > Mailwoman`)

- **Local server (managed by QGIS)** *(par défaut)* — Détecte automatiquement votre CLI `mailwoman` ou `npx` via `PATH`, `nvm`, `volta`, `fnm`, Homebrew et les répertoires npm Windows ; gère `http://127.0.0.1:9895` avec les commandes **Start / Stop / Restart**, un sélecteur de dossier `MAILWOMAN_DATA_ROOT` optionnel, **Install Places Data** en un clic et un **Server Log** affichable à la demande.
- **Remote or externally managed server** — Pointez vers n'importe quelle URL de serveur Mailwoman d'équipe avec le sélecteur d'identifiants `QgsAuthManager` ou un jeton Bearer de secours, ainsi qu'un bouton **Test Connection** asynchrone basé sur `QgsTask`.
- **Advanced: Batching & Concurrency** — Section repliable pour la taille des lots (`1..500`, par défaut `100`), la concurrence des workers (`1..8`, par défaut `4`) et le délai d'expiration des requêtes (`30s`).

### Outils interactifs (barre d'outils et `Plugins > Mailwoman`)

- **Search & Inspect Panel** (icône du sceau Mailwoman) — Bandeau compact d'état du serveur en direct, géocodage et analyse asynchrones, biais centré sur la carte, profil `functional`/`legal` et préférence de placement (`auto`, `rooftop`, `entrance`, `parcel`, `access`), **Zoom & Pin**, export vers la couche temporaire `Mailwoman Pins`, **Copy Coordinates** et **Copy Formatted** (`POST /format`).
- **Reverse Geocode on Map Click** (icône distincte de réticule-épingle) — Cliquez sur n'importe quel point du canevas cartographique pour le transformer en WGS 84 (`EPSG:4326`) et inspecter l'intégralité de sa hiérarchie administrative dans le panneau ancrable.
- **Locator Bar (`Ctrl+K`)** — Saisissez `mw <query>` pour une recherche anti-rebond et annulable sur `/v1/autocomplete` (avec repli sur `/geocode`).

### Boîte à outils de Traitement (`Mailwoman > Addresses`)

- **Geocode addresses (`mailwoman:geocode`)** — Évalue un champ ou une expression QGIS, diffuse les entités par lots bornés avec des requêtes `POST /batch` concurrentes en keep-alive et produit des points WGS 84 (`EPSG:4326`) accompagnés des composants analysés, du palier, du statut épistémique, de la source, du crédit et de colonnes optionnelles de provenance et d'assurance qualité.
- **Parse addresses into components (`mailwoman:parse`)** — Découpe des champs ou expressions d'adresses en colonnes structurées `mw_*` tout en préservant la géométrie et le SCR. Fonctionne sans packs de données.
- **Reverse geocode points (`mailwoman:reverse`)** — Transforme les points depuis n'importe quel SCR projeté ou géographique vers `EPSG:4326`, interroge `GET /reverse` avec des filtres optionnels `layers` et `limit`, et ajoute des colonnes hiérarchiques enrichies.
- **Format and canonicalize addresses (`mailwoman:format`)** — Convertit les colonnes de composants en adresses postales formatées par pays (`mw_formatted`) et en clés de déduplication (`mw_canonical_key`) via `POST /format`. Fonctionne sans packs de données.

*(Cible les routes natives sans préfixe de Mailwoman v13+ sur le port `9895`. Le serveur unifié Mailwoman sur le port `9895` expose également OGC API Features et DGGS directement à la source de données WFS / OGC API Features intégrée de QGIS.)*

## Développement et tests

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

## Licence

Distribué sous licence GNU General Public License, version 2 or later ([LICENSE](LICENSE)). L'extension est un client HTTP autonome et un lanceur de processus externe, et ne contient aucun code du moteur Mailwoman. Les données renvoyées par un serveur Mailwoman conservent leur licence source et leur attribution (`mw_credit`).

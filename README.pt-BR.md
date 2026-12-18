<p align="center">
  <a href="./README.md"><img src="https://img.shields.io/badge/lang-English-334155?style=flat-square" alt="English"></a>
  <a href="./README.de.md"><img src="https://img.shields.io/badge/lang-Deutsch-334155?style=flat-square" alt="Deutsch"></a>
  <a href="./README.es.md"><img src="https://img.shields.io/badge/lang-Espa%C3%B1ol-334155?style=flat-square" alt="Español"></a>
  <a href="./README.fr.md"><img src="https://img.shields.io/badge/lang-Fran%C3%A7ais-334155?style=flat-square" alt="Français"></a>
  <a href="./README.it.md"><img src="https://img.shields.io/badge/lang-Italiano-334155?style=flat-square" alt="Italiano"></a>
  <a href="./README.pt-BR.md"><img src="https://img.shields.io/badge/lang-Portugu%C3%AAs%20(BR)-1d40bc?style=flat-square" alt="Português (Brasil)"></a>
  <a href="./README.ar.md"><img src="https://img.shields.io/badge/lang-%D8%A7%D9%84%D8%B9%D8%B1%D8%A8%D9%8A%D8%A9-334155?style=flat-square" alt="العربية"></a>
  <a href="./README.zh-Hans.md"><img src="https://img.shields.io/badge/lang-%E7%AE%80%E4%BD%93%E4%B8%AD%E6%96%87-334155?style=flat-square" alt="简体中文"></a>
  <a href="./README.zh-Hant.md"><img src="https://img.shields.io/badge/lang-%E7%B9%81%E9%AB%94%E4%B8%AD%E6%96%87-334155?style=flat-square" alt="繁體中文"></a>
  <a href="./README.ja.md"><img src="https://img.shields.io/badge/lang-%E6%97%A5%E6%9C%AC%E8%AA%9E-334155?style=flat-square" alt="日本語"></a>
  <a href="./README.ko.md"><img src="https://img.shields.io/badge/lang-%ED%95%9C%EA%B5%AD%EC%96%B4-334155?style=flat-square" alt="한국어"></a>
</p>

# Geocodificador de Endereços Mailwoman para QGIS

Um complemento QGIS puramente HTTP sob licença GPL-2.0-or-later que conecta o QGIS a um servidor local [Mailwoman](https://mailwoman.post) gerenciado pelo QGIS (porta padrão `9895`) ou ao servidor da API Mailwoman da sua organização para inspeção interativa de endereços, geocodificação reversa por clique, pesquisa no Localizador e algoritmos de Processamento em lote por streaming.

O complemento contém zero código do motor Mailwoman e não exige pacotes pip de terceiros dentro do QGIS. Funciona do QGIS 3.34 ao 4.x (tanto Qt5 quanto Qt6).

## Início rápido

1. Instale a CLI do Mailwoman uma única vez (Node.js 24+):

```bash
npm install -g mailwoman
```

*(Se você já tiver `npx` instalado na máquina, o complemento também pode ser executado automaticamente via `npx --yes mailwoman`.)*

2. Instale **Mailwoman Address Geocoder** pelo Repositório de Complementos do QGIS (`https://plugins.qgis.org/plugins/mailwoman/`) ou por **Plugins > Manage and Install Plugins > Install from ZIP** usando um arquivo de lançamento (`mailwoman-2.1.0.zip`).
3. Clique no ícone do selo **Mailwoman** na barra de ferramentas para abrir o painel **Search & Inspect**. No modo padrão **Local server (managed by QGIS)**, o QGIS inicia automaticamente `mailwoman serve --host 127.0.0.1 --port 9895 --cpus 1` em segundo plano (ou adota um servidor já em execução na porta `9895`) e encerra de forma limpa os servidores iniciados pelo QGIS ao fechar o QGIS.
4. Clique em **Install Places Data** no painel (ou em **Settings > Options > Mailwoman**) para baixar os dados do gazetteer (`mailwoman data pull places`) para geocodificação direta e reversa. A análise e a formatação de endereços funcionam imediatamente sem pacotes de dados.

## Recursos

### Servidor local gerenciado e configurações unificadas (`Settings > Options > Mailwoman`)

- **Local server (managed by QGIS)** *(padrão)* — Detecta automaticamente a CLI `mailwoman` instalada ou `npx` em `PATH`, `nvm`, `volta`, `fnm`, Homebrew e diretórios npm do Windows; gerencia `http://127.0.0.1:9895` com controles **Start / Stop / Restart**, seletor opcional de pasta `MAILWOMAN_DATA_ROOT`, **Install Places Data** em um clique e **Server Log** alternável.
- **Remote or externally managed server** — Aponte para qualquer URL de servidor Mailwoman da equipe com seletor de credenciais `QgsAuthManager` ou fallback por token Bearer e **Test Connection** assíncrono via `QgsTask`.
- **Advanced: Batching & Concurrency** — Seção recolhível para tamanho de lote (`1..500`, padrão `100`), concorrência de workers (`1..8`, padrão `4`) e tempo limite de requisição (`30s`).

### Ferramentas interativas (barra de ferramentas e `Plugins > Mailwoman`)

- **Search & Inspect Panel** (ícone do selo Mailwoman) — Barra compacta de status do servidor ao vivo, geocodificação e análise assíncronas, viés para o centro do mapa, perfil `functional`/`legal` e preferência de posicionamento (`auto`, `rooftop`, `entrance`, `parcel`, `access`), **Zoom & Pin**, exportação para a camada temporária `Mailwoman Pins`, **Copy Coordinates** e **Copy Formatted** (`POST /format`).
- **Reverse Geocode on Map Click** (ícone distinto de mira com alfinete) — Clique em qualquer ponto da tela do mapa para transformar o ponto para WGS 84 (`EPSG:4326`) e inspecionar toda a sua hierarquia administrativa no painel acoplável.
- **Locator Bar (`Ctrl+K`)** — Digite `mw <query>` para pesquisa com debounce e cancelável em `/v1/autocomplete` (com fallback para `/geocode`).

### Caixa de ferramentas de Processamento (`Mailwoman > Addresses`)

- **Geocode addresses (`mailwoman:geocode`)** — Avalia um campo ou expressão do QGIS, transmite feições em blocos limitados com requisições concorrentes `POST /batch` em keep-alive e gera pontos WGS 84 (`EPSG:4326`) com componentes analisados, nível, status epistêmico, fonte, crédito e colunas opcionais de proveniência e QA.
- **Parse addresses into components (`mailwoman:parse`)** — Divide campos ou expressões de endereços em colunas estruturadas `mw_*` preservando geometria e SRC. Funciona sem pacotes de dados.
- **Reverse geocode points (`mailwoman:reverse`)** — Transforma pontos de qualquer SRC projetado ou geográfico para `EPSG:4326`, consulta `GET /reverse` com filtros opcionais `layers` e `limit` e adiciona colunas de hierarquia enriquecidas.
- **Format and canonicalize addresses (`mailwoman:format`)** — Renderiza colunas de componentes em endereços postais formatados por país (`mw_formatted`) e chaves de deduplicação (`mw_canonical_key`) via `POST /format`. Funciona sem pacotes de dados.

*(Voltado para as rotas nativas sem prefixo do Mailwoman v13+ na porta `9895`. O servidor unificado do Mailwoman na porta `9895` também expõe OGC API Features e DGGS diretamente à fonte de dados WFS / OGC API Features nativa do QGIS.)*

## Desenvolvimento e testes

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

## Licença

Licenciado sob a GNU General Public License, version 2 or later ([LICENSE](LICENSE)). O complemento é um cliente HTTP independente e executor de processos externos, e não contém nenhum código do motor Mailwoman. Os dados retornados por um servidor Mailwoman mantêm sua licença de origem e atribuição (`mw_credit`).

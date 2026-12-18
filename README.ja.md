<p align="center">
  <a href="./README.md"><img src="https://img.shields.io/badge/lang-English-334155?style=flat-square" alt="English"></a>
  <a href="./README.de.md"><img src="https://img.shields.io/badge/lang-Deutsch-334155?style=flat-square" alt="Deutsch"></a>
  <a href="./README.es.md"><img src="https://img.shields.io/badge/lang-Espa%C3%B1ol-334155?style=flat-square" alt="Español"></a>
  <a href="./README.fr.md"><img src="https://img.shields.io/badge/lang-Fran%C3%A7ais-334155?style=flat-square" alt="Français"></a>
  <a href="./README.it.md"><img src="https://img.shields.io/badge/lang-Italiano-334155?style=flat-square" alt="Italiano"></a>
  <a href="./README.pt-BR.md"><img src="https://img.shields.io/badge/lang-Portugu%C3%AAs%20(BR)-334155?style=flat-square" alt="Português (Brasil)"></a>
  <a href="./README.ar.md"><img src="https://img.shields.io/badge/lang-%D8%A7%D9%84%D8%B9%D8%B1%D8%A8%D9%8A%D8%A9-334155?style=flat-square" alt="العربية"></a>
  <a href="./README.zh-Hans.md"><img src="https://img.shields.io/badge/lang-%E7%AE%80%E4%BD%93%E4%B8%AD%E6%96%87-334155?style=flat-square" alt="简体中文"></a>
  <a href="./README.zh-Hant.md"><img src="https://img.shields.io/badge/lang-%E7%B9%81%E9%AB%94%E4%B8%AD%E6%96%87-334155?style=flat-square" alt="繁體中文"></a>
  <a href="./README.ja.md"><img src="https://img.shields.io/badge/lang-%E6%97%A5%E6%9C%AC%E8%AA%9E-1d40bc?style=flat-square" alt="日本語"></a>
  <a href="./README.ko.md"><img src="https://img.shields.io/badge/lang-%ED%95%9C%EA%B5%AD%EC%96%B4-334155?style=flat-square" alt="한국어"></a>
</p>

# QGIS 向け Mailwoman 住所ジオコーダー

GPL-2.0-or-later ライセンスの純粋な HTTP QGIS プラグインです。QGIS をローカルの QGIS 管理 [Mailwoman](https://mailwoman.post) サーバー（デフォルトポート `9895`）または組織の Mailwoman API サーバーに接続し、対話的な住所検査、クリックによるリバースジオコーディング、ロケーター検索、およびストリーミング一括プロセシングアルゴリズムを提供します。

本プラグインには Mailwoman エンジンコードは一切含まれておらず、QGIS 内にサードパーティ製 pip パッケージも不要です。QGIS 3.34 から 4.x（Qt5・Qt6 の両方）で動作します。

## クイックスタート

1. Mailwoman CLI を一度だけインストールします（Node.js 24+）:

```bash
npm install -g mailwoman
```

*(すでにマシンに `npx` が導入されている場合、プラグインは `npx --yes mailwoman` 経由でも自動起動できます。)*

2. QGIS プラグインリポジトリ（`https://plugins.qgis.org/plugins/mailwoman/`）から **Mailwoman Address Geocoder** をインストールするか、**Plugins > Manage and Install Plugins > Install from ZIP** でリリースアーカイブ（`mailwoman-2.1.0.zip`）からインストールします。
3. ツールバーの **Mailwoman** シールアイコンをクリックして **Search & Inspect** パネルを開きます。デフォルトの **Local server (managed by QGIS)** モードでは、QGIS がバックグラウンドで `mailwoman serve --host 127.0.0.1 --port 9895 --cpus 1` を自動起動（またはポート `9895` で既に起動中のサーバーを利用）し、QGIS 終了時に QGIS が起動したサーバーを安全に停止します。
4. パネル内（または **Settings > Options > Mailwoman**）で **Install Places Data** をクリックし、フォワードおよびリバースジオコーディング用のガゼティアデータ（`mailwoman data pull places`）をダウンロードします。住所パースとフォーマットはデータパックなしですぐに利用できます。

## 機能

### 管理されたローカルサーバーと統合設定（`Settings > Options > Mailwoman`）

- **Local server (managed by QGIS)** *(デフォルト)* — `PATH`、`nvm`、`volta`、`fnm`、Homebrew、Windows npm ディレクトリからインストール済みの `mailwoman` CLI または `npx` を自動検出し、**Start / Stop / Restart** コントロール、オプションの `MAILWOMAN_DATA_ROOT` フォルダ選択、ワンクリックの **Install Places Data**、表示切替可能な **Server Log** で `http://127.0.0.1:9895` を管理します。
- **Remote or externally managed server** — `QgsAuthManager` 認証情報セレクターまたは Bearer トークンフォールバックと非同期 `QgsTask` の **Test Connection** を使って、任意のチーム Mailwoman サーバー URL に接続します。
- **Advanced: Batching & Concurrency** — バッチサイズ（`1..500`、デフォルト `100`）、ワーカー並列数（`1..8`、デフォルト `4`）、リクエストタイムアウト（`30s`）を設定できる折りたたみセクション。

### 対話ツール（ツールバーおよび `Plugins > Mailwoman`）

- **Search & Inspect Panel**（Mailwoman シールアイコン）— コンパクトなリアルタイムサーバーステータスバー、非同期のジオコーディング＆パース、地図中心バイアス、`functional`/`legal` プロファイルと配置優先度（`auto`、`rooftop`、`entrance`、`parcel`、`access`）、**Zoom & Pin**、一時レイヤー `Mailwoman Pins` への出力、**Copy Coordinates**、および **Copy Formatted**（`POST /format`）。
- **Reverse Geocode on Map Click**（専用のクロスヘアピンアイコン）— マップキャンバス上の任意の場所をクリックすると、座標を WGS 84（`EPSG:4326`）へ変換し、ドックパネルに完全な行政階層を表示します。
- **Locator Bar (`Ctrl+K`)** — `mw <query>` と入力して `/v1/autocomplete`（フォールバック先は `/geocode`）に対するデバウンス・キャンセル可能な検索を実行します。

### プロセシングツールボックス（`Mailwoman > Addresses`）

- **Geocode addresses (`mailwoman:geocode`)** — フィールドまたは QGIS 式を評価し、並列 keep-alive `POST /batch` リクエストで有界チャンク単位のストリーミング処理を行い、パース済みコンポーネント、ティア、認識ステータス、ソース、クレジット、およびオプションのプロベナンス・QA カラム付きの WGS 84（`EPSG:4326`）ポイントを出力します。
- **Parse addresses into components (`mailwoman:parse`)** — ジオメトリと CRS を保持したまま、住所フィールドまたは式を構造化された `mw_*` カラムに分割します。データパックなしで動作します。
- **Reverse geocode points (`mailwoman:reverse`)** — 任意の投影または地理 CRS のポイントを `EPSG:4326` に変換し、オプションの `layers` と `limit` フィルター付きで `GET /reverse` に問い合わせて行政階層カラムを追加します。
- **Format and canonicalize addresses (`mailwoman:format`)** — `POST /format` 経由でコンポーネントカラムを国別の郵便住所形式（`mw_formatted`）と重複排除キー（`mw_canonical_key`）に変換します。データパックなしで動作します。

*(ポート `9895` の Mailwoman v13+ 非プレフィックスネイティブルートを対象としています。ポート `9895` の Mailwoman 統合サーバーは、OGC API Features と DGGS も QGIS 組み込みの WFS / OGC API Features データソースへ直接公開します。)*

## 開発とテスト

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

## ライセンス

GNU General Public License, version 2 or later（[LICENSE](LICENSE)）の下でライセンスされています。本プラグインは独立した HTTP クライアント兼外部プロセスランナーであり、Mailwoman エンジンコードは一切含みません。Mailwoman サーバーから返されるデータは、それぞれのソースライセンスと帰属表示（`mw_credit`）を保持します。

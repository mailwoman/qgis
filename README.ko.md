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
  <a href="./README.ja.md"><img src="https://img.shields.io/badge/lang-%E6%97%A5%E6%9C%AC%E8%AA%9E-334155?style=flat-square" alt="日本語"></a>
  <a href="./README.ko.md"><img src="https://img.shields.io/badge/lang-%ED%95%9C%EA%B5%AD%EC%96%B4-1d40bc?style=flat-square" alt="한국어"></a>
</p>

# QGIS용 Mailwoman 주소 지오코더

QGIS를 로컬 QGIS 관리 [Mailwoman](https://mailwoman.post) 서버(기본 포트 `9895`) 또는 조직의 Mailwoman API 서버에 연결하여 대화형 주소 검사, 클릭 기반 역지오코딩, 로케이터(Locator) 검색, 스트리밍 일괄 처리(Processing) 알고리즘을 제공하는 GPL-2.0-or-later 라이선스의 순수 HTTP QGIS 플러그인입니다.

이 플러그인에는 Mailwoman 엔진 코드가 전혀 포함되어 있지 않으며 QGIS 내부에 서드파티 pip 패키지도 필요하지 않습니다. QGIS 3.34부터 4.x(Qt5 및 Qt6 모두)에서 동작합니다.

## 빠른 시작

1. Mailwoman CLI를 한 번 설치합니다(Node.js 24+):

```bash
npm install -g mailwoman
```

*(기기에 이미 `npx`가 설치되어 있다면 플러그인이 자동으로 `npx --yes mailwoman`을 통해 실행할 수도 있습니다.)*

2. QGIS 플러그인 저장소(`https://plugins.qgis.org/plugins/mailwoman/`) 또는 **Plugins > Manage and Install Plugins > Install from ZIP**에서 릴리스 아카이브(`mailwoman-2.1.0.zip`)를 사용해 **Mailwoman Address Geocoder**를 설치합니다.
3. 도구 모음의 **Mailwoman** 인장 아이콘을 클릭해 **Search & Inspect** 패널을 엽니다. 기본 **Local server (managed by QGIS)** 모드에서는 QGIS가 백그라운드에서 `mailwoman serve --host 127.0.0.1 --port 9895 --cpus 1`을 자동 시작(또는 포트 `9895`에서 이미 실행 중인 서버를 연결)하고, QGIS 종료 시 QGIS가 시작한 서버를 깔끔하게 중지합니다.
4. 패널(또는 **Settings > Options > Mailwoman**)에서 **Install Places Data**를 클릭해 정방향 및 역방향 지오코딩용 지명 사전 데이터(`mailwoman data pull places`)를 다운로드합니다. 주소 파싱과 포맷팅은 데이터 팩 없이도 즉시 동작합니다.

## 기능

### 관리형 로컬 서버 및 통합 설정 (`Settings > Options > Mailwoman`)

- **Local server (managed by QGIS)** *(기본값)* — `PATH`, `nvm`, `volta`, `fnm`, Homebrew, Windows npm 디렉터리 전반에서 설치된 `mailwoman` CLI 또는 `npx`를 자동 감지합니다. **Start / Stop / Restart** 제어, 선택적 `MAILWOMAN_DATA_ROOT` 폴더 선택기, 원클릭 **Install Places Data**, 토글 가능한 **Server Log**로 `http://127.0.0.1:9895`를 관리합니다.
- **Remote or externally managed server** — `QgsAuthManager` 자격 증명 선택기 또는 Bearer 토큰 폴백과 비동기 `QgsTask` 기반 **Test Connection**으로 팀의 임의 Mailwoman 서버 URL에 연결합니다.
- **Advanced: Batching & Concurrency** — 배치 크기(`1..500`, 기본값 `100`), 워커 동시성(`1..8`, 기본값 `4`), 요청 시간 제한(`30s`)을 조정할 수 있는 접이식 섹션입니다.

### 대화형 도구 (도구 모음 및 `Plugins > Mailwoman`)

- **Search & Inspect Panel** (Mailwoman 인장 아이콘) — 간결한 실시간 서버 상태 표시줄, 비동기 지오코딩 및 파싱, 지도 중심 편향, `functional`/`legal` 프로필 및 위치 배치 선호(`auto`, `rooftop`, `entrance`, `parcel`, `access`), **Zoom & Pin**, 임시 `Mailwoman Pins` 레이어 내보내기, **Copy Coordinates**, **Copy Formatted**(`POST /format`).
- **Reverse Geocode on Map Click** (전용 십자선-핀 아이콘) — 지도 캔버스의 아무 위치나 클릭하면 좌표를 WGS 84(`EPSG:4326`)로 변환하고 도킹 패널에서 전체 행정 계층을 확인합니다.
- **Locator Bar (`Ctrl+K`)** — `mw <query>`를 입력하여 `/v1/autocomplete`에 대해 디바운스 및 취소 가능한 검색을 수행합니다(`/geocode`로 자동 폴백).

### 공간 처리 툴박스 (`Mailwoman > Addresses`)

- **Geocode addresses (`mailwoman:geocode`)** — 필드 또는 QGIS 표현식을 평가하고, 동시 keep-alive `POST /batch` 요청으로 제한된 청크 단위 스트리밍 처리를 수행하여 파싱된 구성 요소, 티어, 인식 상태, 출처, 크레딧 및 선택적 출처 추적/QA 컬럼이 포함된 WGS 84(`EPSG:4326`) 포인트를 출력합니다.
- **Parse addresses into components (`mailwoman:parse`)** — 지오메트리와 CRS를 유지한 채 주소 필드나 표현식을 구조화된 `mw_*` 컬럼으로 분리합니다. 데이터 팩 없이 동작합니다.
- **Reverse geocode points (`mailwoman:reverse`)** — 모든 투영 또는 지리 CRS의 포인트를 `EPSG:4326`으로 변환하고 선택적 `layers` 및 `limit` 필터로 `GET /reverse`를 조회하여 행정 계층 컬럼을 추가합니다.
- **Format and canonicalize addresses (`mailwoman:format`)** — `POST /format`을 통해 구성 요소 컬럼을 국가별 우편 주소 형식(`mw_formatted`)과 중복 제거 키(`mw_canonical_key`)로 변환합니다. 데이터 팩 없이 동작합니다.

*(포트 `9895`의 Mailwoman v13+ 비접두사 네이티브 라우트를 대상으로 합니다. 포트 `9895`의 Mailwoman 통합 서버는 OGC API Features와 DGGS도 QGIS 내장 WFS / OGC API Features 데이터 소스에 직접 제공합니다.)*

## 개발 및 테스트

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

## 라이선스

GNU General Public License, version 2 or later([LICENSE](LICENSE))에 따라 라이선스가 부여됩니다. 이 플러그인은 독립형 HTTP 클라이언트이자 외부 프로세스 실행기이며 Mailwoman 엔진 코드를 포함하지 않습니다. Mailwoman 서버가 반환하는 데이터는 원본 라이선스와 저작자 표시(`mw_credit`)를 유지합니다.

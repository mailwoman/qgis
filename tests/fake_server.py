# SPDX-License-Identifier: GPL-2.0-or-later
"""HTTP/1.1 keep-alive stand-in Mailwoman server for unit and headless QGIS tests."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlparse

KNOWN_GEOCODES: dict[str, dict[str, Any]] = {
    "233 S Wacker Dr, Chicago, IL 60606": {
        "lat": 41.878876,
        "lon": -87.635915,
        "resolution_tier": "address_point",
        "kind": "address",
        "epistemic_status": "designated",
        "uncertainty_m": 4.0,
        "placement": "rooftop",
        "altitude_m": 182.5,
        "house_number": "233",
        "street": "S Wacker Dr",
        "unit": None,
        "dependent_locality": "Loop",
        "locality": "Chicago",
        "region": "IL",
        "postcode": "60606",
        "countryCode": "US",
        "coordinate_source": {"source": "cook_county:us-il", "release": "2026-09-01"},
        "admin_coherence": {"region": "confirmed", "country": "confirmed"},
        "corroboration": {"status": "corroborated", "distance_m": 3.2},
        "support": {"country": "US", "input": "en-Latn", "embeddedNameScripts": [], "depth": "address_point"},
    },
    "12 Queen Street, Auckland": {
        "lat": -36.8446,
        "lon": 174.7669,
        "resolution_tier": "address_point",
        "kind": "address",
        "epistemic_status": "observed",
        "uncertainty_m": 5.0,
        "house_number": "12",
        "street": "Queen Street",
        "unit": "Suite 4",
        "locality": "Auckland",
        "region": None,
        "postcode": "1010",
        "countryCode": "NZ",
        "coordinate_source": {"source": "openstreetmap:nz", "release": "2026-08-06"},
    },
    "1600 Pennsylvania Ave NW, Washington, DC 20500": {
        "lat": 38.897676,
        "lon": -77.03653,
        "resolution_tier": "address_point",
        "kind": "address",
        "epistemic_status": "designated",
        "uncertainty_m": 2.0,
        "house_number": "1600",
        "street": "Pennsylvania Ave NW",
        "unit": None,
        "locality": "Washington",
        "region": "DC",
        "postcode": "20500",
        "countryCode": "US",
        "coordinate_source": None,
    },
}

KNOWN_PARSES: dict[str, list[dict[str, str]]] = {
    "1 madison ave madison wi 53703": [
        {"tag": "house_number", "value": "1"},
        {"tag": "street", "value": "Madison"},
        {"tag": "street_suffix", "value": "Ave"},
        {"tag": "locality", "value": "Madison"},
        {"tag": "region", "value": "WI"},
        {"tag": "postcode", "value": "53703"},
    ],
    "233 S Wacker Dr, Chicago, IL 60606": [
        {"tag": "house_number", "value": "233"},
        {"tag": "street", "value": "S Wacker Dr"},
        {"tag": "locality", "value": "Chicago"},
        {"tag": "region", "value": "IL"},
        {"tag": "postcode", "value": "60606"},
    ],
}

KNOWN_REVERSE: list[tuple[float, float, dict[str, Any]]] = [
    (
        40.7128,
        -74.0060,
        {
            "containment": "polygon",
            "hierarchy": [
                {
                    "id": 85865687,
                    "name": "Civic Center",
                    "placetype": "neighbourhood",
                    "country": "US",
                    "lat": 40.7128,
                    "lon": -74.0060,
                    "distanceKm": 0.12,
                },
                {
                    "id": 85977539,
                    "name": "New York",
                    "placetype": "locality",
                    "country": "US",
                    "lat": 40.7128,
                    "lon": -74.0060,
                },
                {
                    "id": 102081863,
                    "name": "New York County",
                    "placetype": "county",
                    "country": "US",
                    "lat": 40.77,
                    "lon": -73.97,
                },
                {"id": 85688543, "name": "New York", "placetype": "region", "country": "US", "lat": 42.9, "lon": -75.5},
                {
                    "id": 85633793,
                    "name": "United States",
                    "placetype": "country",
                    "country": "US",
                    "lat": 39.8,
                    "lon": -98.5,
                },
            ],
        },
    ),
    (
        51.5074,
        -0.1278,
        {
            "containment": "polygon",
            "hierarchy": [
                {
                    "id": 101750367,
                    "name": "London",
                    "placetype": "locality",
                    "country": "GB",
                    "lat": 51.5074,
                    "lon": -0.1278,
                },
                {"id": 85683823, "name": "England", "placetype": "region", "country": "GB", "lat": 52.35, "lon": -1.17},
                {
                    "id": 85633159,
                    "name": "United Kingdom",
                    "placetype": "country",
                    "country": "GB",
                    "lat": 54.0,
                    "lon": -2.0,
                },
            ],
        },
    ),
    (
        48.8566,
        2.3522,
        {
            "containment": "approximate",
            "hierarchy": [
                {
                    "id": 101751119,
                    "name": "Paris",
                    "placetype": "locality",
                    "country": "FR",
                    "lat": 48.8566,
                    "lon": 2.3522,
                    "distanceKm": 0.45,
                },
                {
                    "id": 85683497,
                    "name": "Île-de-France",
                    "placetype": "region",
                    "country": "FR",
                    "lat": 48.85,
                    "lon": 2.35,
                },
                {"id": 85633147, "name": "France", "placetype": "country", "country": "FR", "lat": 46.2, "lon": 2.2},
            ],
        },
    ),
]

AUTOCOMPLETE_INDEX: list[dict[str, Any]] = [
    {
        "id": 85977539,
        "value": "New York, NY",
        "label": "New York, NY, United States",
        "subtitle": "New York, United States",
        "placetype": "locality",
        "country": "US",
        "lat": 40.7128,
        "lon": -74.0060,
    },
    {
        "id": 101750367,
        "value": "London",
        "label": "London, United Kingdom",
        "subtitle": "England, United Kingdom",
        "placetype": "locality",
        "country": "GB",
        "lat": 51.5074,
        "lon": -0.1278,
    },
]


def geocode_result(address: str) -> dict[str, Any]:
    if address.startswith("Bench "):
        try:
            idx = int(address.split()[1].rstrip(","))
        except (IndexError, ValueError):
            idx = 0
        return {
            "input": address,
            "lat": 40.0 + (idx % 1000) * 0.0001,
            "lon": -88.0 + (idx // 1000) * 0.001,
            "resolution_tier": "address_point",
            "epistemic_status": "designated",
            "uncertainty_m": 3.0,
            "house_number": str(idx),
            "street": "Bench Ave",
            "unit": None,
            "locality": "Testville",
            "region": "IL",
            "postcode": f"{60000 + (idx % 999):05d}",
            "countryCode": "US",
            "coordinate_source": None,
        }

    base: dict[str, Any] = {
        "input": address,
        "components": {},
        "lat": None,
        "lon": None,
        "resolution_tier": "admin",
        "epistemic_status": "unresolved",
        "uncertainty_m": None,
        "house_number": None,
        "street": None,
        "unit": None,
        "venue": None,
        "locality": None,
        "region": None,
        "postcode": None,
        "countryCode": None,
        "coordinate_source": None,
        "hierarchy": [],
        "candidates": [],
    }
    base.update(KNOWN_GEOCODES.get(address, {}))
    return base


def reverse_result(
    lat: float,
    lon: float,
    *,
    layers: list[str] | None = None,
    limit: int | None = None,
) -> dict[str, Any]:
    for ref_lat, ref_lon, payload in KNOWN_REVERSE:
        if abs(lat - ref_lat) < 0.05 and abs(lon - ref_lon) < 0.05:
            entries = list(payload["hierarchy"])
            if layers:
                allowed = {layer.lower() for layer in layers}
                entries = [entry for entry in entries if str(entry.get("placetype", "")).lower() in allowed]
            if limit is not None and limit > 0:
                entries = entries[:limit]
            return {"lat": lat, "lon": lon, "containment": payload["containment"], "hierarchy": entries}
    return {"lat": lat, "lon": lon, "containment": "approximate", "hierarchy": []}


def format_result(components: dict[str, Any], country: str) -> dict[str, Any]:
    line1 = " ".join(str(components[k]) for k in ("house_number", "street") if components.get(k)).strip()
    if components.get("unit"):
        line1 = f"{line1} {components['unit']}".strip()
    city_parts = [str(components[k]) for k in ("locality", "region", "postcode") if components.get(k)]
    line2 = " ".join(city_parts).strip()
    lines = [line for line in (line1, line2, country.upper()) if line]
    key_parts = [
        f"{k}={str(v).strip().lower()}" for k, v in sorted(components.items()) if isinstance(v, str) and v.strip()
    ]
    return {
        "formatted": "\n".join(lines),
        "canonicalKey": f"{country.upper()}|" + "|".join(key_parts),
    }


class _FakeHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True

    def __init__(self, addr: tuple[str, int], handler_cls: type[BaseHTTPRequestHandler], state: _ServerState) -> None:
        self.state = state
        super().__init__(addr, handler_cls)

    def get_request(self):
        conn, client_addr = super().get_request()
        with self.state.lock:
            self.state.connections_opened += 1
        return conn, client_addr


class _ServerState:
    def __init__(
        self,
        *,
        batch_max: int = 500,
        enable_parse_batch: bool = True,
        enable_autocomplete: bool = True,
        legacy_v1_prefix: bool = False,
        required_token: str | None = None,
        transient_failures: dict[str, list[int | tuple[int, dict[str, Any], dict[str, str]]]] | None = None,
    ) -> None:
        self.lock = threading.Lock()
        self.requests: list[tuple[str, str, Any, dict[str, str]]] = []
        self.connections_opened = 0
        self.batch_max = batch_max
        self.enable_parse_batch = enable_parse_batch
        self.enable_autocomplete = enable_autocomplete
        self.legacy_v1_prefix = legacy_v1_prefix
        self.required_token = required_token
        self.transient_failures: dict[str, list[int | tuple[int, dict[str, Any], dict[str, str]]]] = {
            k: list(v) for k, v in (transient_failures or {}).items()
        }


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args: Any) -> None:
        pass

    @property
    def _state(self) -> _ServerState:
        return self.server.state  # type: ignore[attr-defined]

    def _send(self, status: int, payload: object, extra_headers: dict[str, str] | None = None) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "keep-alive")
        if extra_headers:
            for k, v in extra_headers.items():
                self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self) -> Any:
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length > 0 else b""
        return json.loads(raw.decode("utf-8")) if raw else {}

    def _check_auth_and_transient(self, path: str) -> bool:
        state = self._state
        if state.required_token is not None:
            auth = self.headers.get("Authorization")
            if auth != f"Bearer {state.required_token}":
                self._send(401, {"error": "unauthorized", "detail": "valid Bearer token required"})
                return False
        with state.lock:
            queue = state.transient_failures.get(path)
            if queue:
                entry = queue.pop(0)
                if isinstance(entry, tuple):
                    fail_status, payload, hdrs = entry
                    self._send(fail_status, payload, hdrs)
                else:
                    self._send(entry, {"error": f"injected {entry}"}, {"Retry-After": "0"})
                return False
        return True

    def _record(self, method: str, path: str, payload: Any) -> None:
        hdrs = {k.lower(): v for k, v in self.headers.items()}
        with self._state.lock:
            self._state.requests.append((method, path, payload, hdrs))

    def _native_path(self, route: str) -> str:
        return f"/v1{route}" if self._state.legacy_v1_prefix else route

    def do_GET(self) -> None:  # noqa: N802
        url = urlparse(self.path)
        self._record("GET", url.path, url.query)
        if not self._check_auth_and_transient(url.path):
            return

        if url.path == "/health":
            self._send(
                200,
                {
                    "status": "ok",
                    "uptime_s": 1,
                    "model": {"name": "mailwoman-test", "version": "2.0.1"},
                    "data": {
                        "wof_dbs": ["admin-global-priority.db"],
                        "situs_states": ["IL", "NY"],
                        "interpolation_states": ["IL"],
                    },
                },
            )
        elif url.path == self._native_path("/parse"):
            address = parse_qs(url.query).get("address", [""])[0]
            if address == "boom":
                self._send(500, {"error": "internal error", "detail": "test failure"})
                return
            self._send(
                200,
                {"input": address, "components": KNOWN_PARSES.get(address, [{"tag": "locality", "value": address}])},
            )
        elif url.path == self._native_path("/reverse"):
            qs = parse_qs(url.query)
            try:
                lat = float(qs["lat"][0])
                lon = float(qs["lon"][0])
            except (KeyError, ValueError):
                self._send(400, {"error": "lat and lon are required"})
                return
            if lat == 0.0 and lon == 0.0:
                self._send(500, {"error": "reverse failed", "detail": "null island test"})
                return
            layers_raw = qs.get("layers", [""])[0]
            layers = [p.strip() for p in layers_raw.split(",") if p.strip()] if layers_raw else None
            limit_raw = qs.get("limit", [""])[0]
            limit = int(limit_raw) if limit_raw.isdigit() else None
            self._send(200, reverse_result(lat, lon, layers=layers, limit=limit))
        elif url.path == "/v1/autocomplete":
            if not self._state.enable_autocomplete:
                self._send(404, {"error": "not found"})
                return
            qs = parse_qs(url.query)
            q = qs.get("q", [""])[0].lower()
            matches = [item for item in AUTOCOMPLETE_INDEX if q in item["label"].lower()]
            self._send(200, {"query": q, "suggestions": matches, "attribution": "", "license": ""})
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self) -> None:  # noqa: N802
        url = urlparse(self.path)
        body = self._read_json()
        self._record("POST", url.path, body)
        if not self._check_auth_and_transient(url.path):
            return

        if url.path == self._native_path("/geocode"):
            self._send(200, geocode_result(body["address"]))
        elif url.path == self._native_path("/batch"):
            addresses = body["addresses"]
            if len(addresses) > self._state.batch_max:
                self._send(
                    413, {"error": f"batch too large: {len(addresses)} > {self._state.batch_max}", "detail": None}
                )
                return
            results = [{"input": a, "error": "row failed"} if a == "boom" else geocode_result(a) for a in addresses]
            self._send(200, {"results": results})
        elif url.path == self._native_path("/parse"):
            address = body.get("address", "")
            if address == "boom":
                self._send(500, {"error": "internal error", "detail": "test failure"})
                return
            self._send(
                200,
                {"input": address, "components": KNOWN_PARSES.get(address, [{"tag": "locality", "value": address}])},
            )
        elif url.path == self._native_path("/parse/batch"):
            if not self._state.enable_parse_batch:
                self._send(404, {"error": "not found"})
                return
            addresses = body["addresses"]
            if len(addresses) > self._state.batch_max:
                self._send(413, {"error": f"batch too large: {len(addresses)} > {self._state.batch_max}"})
                return
            results = [
                {"input": a, "error": "parse row failed"}
                if a == "boom"
                else {"input": a, "components": KNOWN_PARSES.get(a, [{"tag": "locality", "value": a}])}
                for a in addresses
            ]
            self._send(200, {"results": results})
        elif url.path == self._native_path("/format"):
            components = body.get("components")
            country = str(body.get("country") or "").strip()
            if not isinstance(components, dict) or not country:
                self._send(400, {"error": "components and country are required"})
                return
            self._send(200, format_result(components, country))
        else:
            self._send(404, {"error": "not found"})


class FakeServer:
    """Context manager running an HTTP/1.1 keep-alive mock Mailwoman API server."""

    def __init__(
        self,
        *,
        batch_max: int = 500,
        enable_parse_batch: bool = True,
        enable_autocomplete: bool = True,
        legacy_v1_prefix: bool = False,
        required_token: str | None = None,
        transient_failures: dict[str, list[int | tuple[int, dict[str, Any], dict[str, str]]]] | None = None,
    ) -> None:
        self.state = _ServerState(
            batch_max=batch_max,
            enable_parse_batch=enable_parse_batch,
            enable_autocomplete=enable_autocomplete,
            legacy_v1_prefix=legacy_v1_prefix,
            required_token=required_token,
            transient_failures=transient_failures,
        )
        self.httpd: _FakeHTTPServer | None = None
        self.thread: threading.Thread | None = None
        self.url = ""

    def __enter__(self) -> FakeServer:
        self.httpd = _FakeHTTPServer(("127.0.0.1", 0), _Handler, self.state)
        self.thread = threading.Thread(target=self.httpd.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        self.thread.start()
        host, port = self.httpd.server_address
        self.url = f"http://{host}:{port}"
        return self

    def __exit__(self, *exc: object) -> None:
        if self.httpd is not None:
            self.httpd.shutdown()
            self.httpd.server_close()

    @property
    def requests(self) -> list[tuple[str, str, Any, dict[str, str]]]:
        with self.state.lock:
            return list(self.state.requests)

    @property
    def connections_opened(self) -> int:
        with self.state.lock:
            return self.state.connections_opened

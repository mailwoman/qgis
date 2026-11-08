# SPDX-License-Identifier: GPL-2.0-or-later
"""A stand-in Mailwoman server for tests.

It answers /health, /v1/parse, /v1/geocode and /v1/batch with the shapes the real server
returns (see the Mailwoman "Run the API server" tutorial), from a small fixed table.
"""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

KNOWN = {
    "233 S Wacker Dr, Chicago, IL 60606": {
        "lat": 41.837235,
        "lon": -87.685969,
        "resolution_tier": "admin",
        "epistemic_status": "observed",
        "uncertainty_m": None,
        "house_number": "233",
        "street": "S Wacker Dr",
        "locality": "Chicago",
        "region": "IL",
        "postcode": "60606",
        "countryCode": "US",
        "coordinate_source": None,
    },
    "12 Queen Street, Auckland": {
        "lat": -36.8446,
        "lon": 174.7669,
        "resolution_tier": "address_point",
        "epistemic_status": "observed",
        "uncertainty_m": 5.0,
        "house_number": "12",
        "street": "Queen Street",
        "locality": "Auckland",
        "region": None,
        "postcode": None,
        "countryCode": "NZ",
        "coordinate_source": {"source": "openstreetmap:nz", "release": "2026-08-06"},
    },
}

PARSES = {
    "1 madison ave madison wi 53703": [
        {"tag": "house_number", "value": "1"},
        {"tag": "street", "value": "Madison"},
        {"tag": "street_suffix", "value": "Ave"},
        {"tag": "locality", "value": "Madison"},
        {"tag": "region", "value": "WI"},
        {"tag": "postcode", "value": "53703"},
    ],
}


def geocode_result(address: str) -> dict:
    base = {
        "input": address,
        "components": {},
        "dropped_components": None,
        "unfollowed_components": None,
        "lat": None,
        "lon": None,
        "resolution_tier": "admin",
        "epistemic_status": "observed",
        "uncertainty_m": None,
        "house_number": None,
        "street": None,
        "locality": None,
        "region": None,
        "postcode": None,
        "countryCode": None,
        "coordinate_source": None,
        "hierarchy": [],
        "candidates": [],
    }
    base.update(KNOWN.get(address, {}))
    return base


class Handler(BaseHTTPRequestHandler):
    requests: list[tuple[str, str, object]] = []
    batch_max = 500

    def log_message(self, *args):  # silence test output
        pass

    def _send(self, status: int, payload: object) -> None:
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _body(self) -> object:
        length = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(length) or b"null")

    def do_GET(self):  # noqa: N802
        url = urlparse(self.path)
        Handler.requests.append(("GET", url.path, url.query))
        if url.path == "/health":
            self._send(200, {"status": "ok", "uptime_s": 1, "model": {"name": "neural-weights-en-us", "version": "test"}})
        elif url.path == "/v1/parse":
            address = parse_qs(url.query).get("address", [""])[0]
            if address == "boom":
                self._send(500, {"error": "internal error", "detail": "test failure"})
                return
            self._send(200, {"input": address, "components": PARSES.get(address, [{"tag": "locality", "value": address}])})
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self):  # noqa: N802
        url = urlparse(self.path)
        body = self._body()
        Handler.requests.append(("POST", url.path, body))
        if url.path == "/v1/geocode":
            self._send(200, geocode_result(body["address"]))
        elif url.path == "/v1/batch":
            addresses = body["addresses"]
            if len(addresses) > Handler.batch_max:
                self._send(413, {"error": f"batch too large: {len(addresses)} > {Handler.batch_max}", "detail": None})
                return
            results = [
                {"input": a, "error": "row failed"} if a == "boom" else geocode_result(a) for a in addresses
            ]
            self._send(200, {"results": results})
        else:
            self._send(404, {"error": "not found"})


class FakeServer:
    def __enter__(self) -> "FakeServer":
        Handler.requests = []
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        host, port = self.httpd.server_address
        self.url = f"http://{host}:{port}"
        return self

    def __exit__(self, *exc) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()

    @property
    def requests(self):
        return Handler.requests

# SPDX-License-Identifier: GPL-2.0-or-later
"""Pure-Python unit tests for MailwomanClient, keep-alive pooling, retries, auth, and packaging."""

from __future__ import annotations

import pathlib
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor

from mailwoman_qgis.client import (
    MailwomanClient,
    MailwomanError,
    StdlibKeepAliveTransport,
    Urllib3KeepAliveTransport,
    urllib3,
)
from scripts.package import build_zip, validate_zip

from tests.fake_server import FakeServer


class TestClientKeepAliveAndAuth(unittest.TestCase):
    def test_stdlib_transport_reuses_keep_alive_connection(self) -> None:
        with FakeServer() as server:
            transport = StdlibKeepAliveTransport()
            with MailwomanClient(server.url, transport=transport) as client:
                for _ in range(12):
                    health = client.health()
                    self.assertEqual(health["status"], "ok")
            transport.close()
            self.assertEqual(server.connections_opened, 1)
            self.assertEqual(len(server.requests), 12)

    @unittest.skipIf(urllib3 is None, "urllib3 not installed in this Python environment")
    def test_urllib3_transport_reuses_keep_alive_connection(self) -> None:
        with FakeServer() as server:
            transport = Urllib3KeepAliveTransport(maxsize=4)
            with MailwomanClient(server.url, transport=transport) as client:
                for _ in range(12):
                    health = client.health()
                    self.assertEqual(health["status"], "ok")
            transport.close()
            self.assertEqual(server.connections_opened, 1)
            self.assertEqual(len(server.requests), 12)

    def test_thread_safe_concurrent_requests(self) -> None:
        with FakeServer() as server:
            with MailwomanClient(server.url) as client:
                queries = [f"Bench {i}, Testville, US" for i in range(40)]
                with ThreadPoolExecutor(max_workers=4) as pool:
                    results = list(pool.map(client.geocode, queries))
            self.assertEqual(len(results), 40)
            self.assertEqual(results[0]["house_number"], "0")
            self.assertEqual(results[39]["house_number"], "39")
            # Keep-alive pool must reuse sockets instead of opening 40 connections.
            self.assertLessEqual(server.connections_opened, 4)

    def test_bearer_token_header_enforced(self) -> None:
        with FakeServer(required_token="secret-mw-token") as server:
            with MailwomanClient(server.url) as unauthed:
                with self.assertRaises(MailwomanError) as ctx:
                    unauthed.health()
                self.assertEqual(ctx.exception.status, 401)

            with MailwomanClient(server.url, token="secret-mw-token") as authed:
                self.assertEqual(authed.health()["status"], "ok")
                geo = authed.geocode("12 Queen Street, Auckland")
                self.assertEqual(geo["countryCode"], "NZ")
            auth_headers = [r[3].get("authorization") for r in server.requests if r[1] == "/v1/geocode"]
            self.assertEqual(auth_headers, ["Bearer secret-mw-token"])

    def test_retries_on_502_503_504_then_succeeds(self) -> None:
        with FakeServer(transient_failures={"/v1/geocode": [502, 503, 504]}) as server:
            with MailwomanClient(server.url, max_retries=3, retry_backoff_s=0.0) as client:
                res = client.geocode("12 Queen Street, Auckland")
                self.assertEqual(res["countryCode"], "NZ")
            geocode_reqs = [r for r in server.requests if r[1] == "/v1/geocode"]
            self.assertEqual(len(geocode_reqs), 4)

    def test_retries_exhausted_raises_error(self) -> None:
        with FakeServer(transient_failures={"/v1/geocode": [503, 503, 503]}) as server:
            with MailwomanClient(server.url, max_retries=1, retry_backoff_s=0.0) as client:
                with self.assertRaises(MailwomanError) as ctx:
                    client.geocode("12 Queen Street, Auckland")
                self.assertEqual(ctx.exception.status, 503)

    def test_parse_batch_native_endpoint(self) -> None:
        with FakeServer(enable_parse_batch=True) as server:
            with MailwomanClient(server.url) as client:
                rows = client.parse_batch(["1 madison ave madison wi 53703", "boom"], country="us")
            self.assertEqual(len(rows), 2)
            self.assertIsNone(rows[0].error)
            self.assertEqual(rows[0].result["components"][0]["value"], "1")
            self.assertIsNone(rows[1].result)
            self.assertEqual(rows[1].error, "parse row failed")
            batch_reqs = [r for r in server.requests if r[1] == "/v1/parse/batch"]
            self.assertEqual(len(batch_reqs), 1)
            self.assertEqual(batch_reqs[0][2]["country"], "US")

    def test_parse_batch_fallback_on_404_caches_capability(self) -> None:
        with FakeServer(enable_parse_batch=False) as server:
            with MailwomanClient(server.url) as client:
                first = client.parse_batch(["1 madison ave madison wi 53703", "boom"])
                second = client.parse_batch(["233 S Wacker Dr, Chicago, IL 60606"])
            self.assertIsNone(first[0].error)
            self.assertEqual(first[0].result["components"][0]["tag"], "house_number")
            self.assertIn("internal error", first[1].error or "")
            self.assertIsNone(second[0].error)
            # Only ONE 404 probe to /v1/parse/batch across both calls.
            batch_probes = [r for r in server.requests if r[1] == "/v1/parse/batch"]
            single_parses = [r for r in server.requests if r[0] == "POST" and r[1] == "/v1/parse"]
            self.assertEqual(len(batch_probes), 1)
            self.assertEqual(len(single_parses), 3)

    def test_geocode_batch_isolates_row_errors(self) -> None:
        with FakeServer() as server:
            with MailwomanClient(server.url) as client:
                rows = client.geocode_batch(["233 S Wacker Dr, Chicago, IL 60606", "boom", "unknown"])
            self.assertEqual(rows[0].result["locality"], "Chicago")
            self.assertEqual(rows[1].error, "row failed")
            self.assertIsNone(rows[2].result["lat"])

    def test_reverse_endpoint(self) -> None:
        with FakeServer() as server:
            with MailwomanClient(server.url) as client:
                res = client.reverse(40.7128, -74.0060)
            self.assertEqual(res["containment"], "polygon")
            self.assertEqual(res["hierarchy"][0]["name"], "New York")

    def test_autocomplete_and_404_fallback(self) -> None:
        with FakeServer(enable_autocomplete=True) as server:
            with MailwomanClient(server.url) as client:
                hits = client.autocomplete("new york", near=(40.7, -74.0))
            self.assertEqual(len(hits), 1)
            self.assertEqual(hits[0]["country"], "US")

        with FakeServer(enable_autocomplete=False) as server:
            with MailwomanClient(server.url) as client:
                self.assertEqual(client.autocomplete("new york"), [])
                self.assertEqual(client.autocomplete("london"), [])
            # Capability cached after first 404.
            self.assertEqual(len([r for r in server.requests if r[1] == "/v1/autocomplete"]), 1)

    def test_invalid_endpoint_rejected(self) -> None:
        with self.assertRaises(ValueError):
            MailwomanClient("ftp://example.com")


class TestPackaging(unittest.TestCase):
    def test_package_zip_is_valid_qgis_archive(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = pathlib.Path(tmp) / "mailwoman_qgis.zip"
            built = build_zip(out)
            self.assertEqual(built, out)
            errors = validate_zip(built)
            self.assertEqual(errors, [])


if __name__ == "__main__":
    unittest.main()

# SPDX-License-Identifier: GPL-2.0-or-later
"""Pure-Python unit tests for MailwomanClient, keep-alive pooling, retries, auth, and packaging."""

from __future__ import annotations

import pathlib
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor

from mailwoman.client import (
    DEFAULT_ENDPOINT,
    USER_AGENT,
    MailwomanClient,
    MailwomanError,
    StdlibKeepAliveTransport,
    Urllib3KeepAliveTransport,
    clear_capability_cache,
    urllib3,
)
from scripts.package import build_zip, validate_zip

from tests.fake_server import FakeServer


class TestClientKeepAliveAndAuth(unittest.TestCase):
    def tearDown(self) -> None:
        clear_capability_cache()

    def test_defaults_and_user_agent(self) -> None:
        self.assertEqual(DEFAULT_ENDPOINT, "http://127.0.0.1:9895")
        self.assertEqual(USER_AGENT, "mailwoman-qgis/2.0.1")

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
            auth_headers = [r[3].get("authorization") for r in server.requests if r[1] == "/geocode"]
            self.assertEqual(auth_headers, ["Bearer secret-mw-token"])

    def test_retries_on_502_503_504_then_succeeds(self) -> None:
        with FakeServer(transient_failures={"/geocode": [502, 503, 504]}) as server:
            with MailwomanClient(server.url, max_retries=3, retry_backoff_s=0.0) as client:
                res = client.geocode("12 Queen Street, Auckland")
                self.assertEqual(res["countryCode"], "NZ")
            geocode_reqs = [r for r in server.requests if r[1] == "/geocode"]
            self.assertEqual(len(geocode_reqs), 4)

    def test_retries_transient_429_but_not_daily_quota(self) -> None:
        with FakeServer(
            transient_failures={
                "/geocode": [(429, {"error": "osm rate limit exceeded"}, {"Retry-After": "0"})],
            }
        ) as server:
            with MailwomanClient(server.url, max_retries=2, retry_backoff_s=0.0) as client:
                res = client.geocode("12 Queen Street, Auckland")
                self.assertEqual(res["countryCode"], "NZ")
            self.assertEqual(len([r for r in server.requests if r[1] == "/geocode"]), 2)

        with FakeServer(
            transient_failures={
                "/geocode": [(429, {"error": "osm daily quota exceeded"}, {"Retry-After": "0"})],
            }
        ) as server:
            with MailwomanClient(server.url, max_retries=2, retry_backoff_s=0.0) as client:
                with self.assertRaises(MailwomanError) as ctx:
                    client.geocode("12 Queen Street, Auckland")
                self.assertEqual(ctx.exception.status, 429)
            self.assertEqual(len([r for r in server.requests if r[1] == "/geocode"]), 1)

    def test_retries_exhausted_raises_error(self) -> None:
        with FakeServer(transient_failures={"/geocode": [503, 503, 503]}) as server:
            with MailwomanClient(server.url, max_retries=1, retry_backoff_s=0.0) as client:
                with self.assertRaises(MailwomanError) as ctx:
                    client.geocode("12 Queen Street, Auckland")
                self.assertEqual(ctx.exception.status, 503)

    def test_parse_batch_native_endpoint_and_input_mode(self) -> None:
        with FakeServer(enable_parse_batch=True) as server:
            with MailwomanClient(server.url) as client:
                rows = client.parse_batch(["1 madison ave madison wi 53703", "boom"], input_mode="typed")
            self.assertEqual(len(rows), 2)
            self.assertIsNone(rows[0].error)
            self.assertEqual(rows[0].result["components"][0]["value"], "1")
            self.assertIsNone(rows[1].result)
            self.assertEqual(rows[1].error, "parse row failed")
            batch_reqs = [r for r in server.requests if r[1] == "/parse/batch"]
            self.assertEqual(len(batch_reqs), 1)
            self.assertEqual(batch_reqs[0][2]["input_mode"], "typed")
            self.assertNotIn("country", batch_reqs[0][2])

    def test_parse_batch_fallback_on_404_caches_capability(self) -> None:
        with FakeServer(enable_parse_batch=False) as server:
            with MailwomanClient(server.url) as client:
                first = client.parse_batch(["1 madison ave madison wi 53703", "boom"])
                second = client.parse_batch(["233 S Wacker Dr, Chicago, IL 60606"])
            self.assertIsNone(first[0].error)
            self.assertEqual(first[0].result["components"][0]["tag"], "house_number")
            self.assertIn("internal error", first[1].error or "")
            self.assertIsNone(second[0].error)
            batch_probes = [r for r in server.requests if r[1] in ("/parse/batch", "/v1/parse/batch")]
            single_parses = [r for r in server.requests if r[0] == "POST" and r[1] == "/parse"]
            self.assertEqual(len(batch_probes), 2)  # initial /parse/batch + /v1/parse/batch probe, then cached
            self.assertEqual(len(single_parses), 3)

    def test_legacy_v1_prefix_fallback_and_caching(self) -> None:
        with FakeServer(legacy_v1_prefix=True) as server:
            with MailwomanClient(server.url) as client:
                geo = client.geocode("233 S Wacker Dr, Chicago, IL 60606")
                self.assertEqual(geo["locality"], "Chicago")
                rev = client.reverse(40.7128, -74.0060)
                self.assertEqual(rev["containment"], "polygon")
                fmt = client.format_address({"house_number": "233", "street": "S Wacker Dr"}, "US")
                self.assertIn("233 S Wacker Dr", fmt["formatted"])
            paths = [r[1] for r in server.requests]
            # First call probes /geocode -> 404 -> /v1/geocode (cached), subsequent calls go straight to /v1/*.
            self.assertEqual(paths, ["/geocode", "/v1/geocode", "/v1/reverse", "/v1/format"])

    def test_geocode_rich_options_and_batch_isolation(self) -> None:
        with FakeServer() as server:
            with MailwomanClient(server.url) as client:
                client.geocode(
                    "233 S Wacker Dr, Chicago, IL 60606",
                    input_mode="formatted",
                    profile="legal",
                    position_preference="rooftop",
                    include_positions=True,
                    include_tree=True,
                )
                rows = client.geocode_batch(["233 S Wacker Dr, Chicago, IL 60606", "boom", "unknown"])
            geo_body = [r[2] for r in server.requests if r[1] == "/geocode"][0]
            self.assertEqual(geo_body["input_mode"], "formatted")
            self.assertEqual(geo_body["profile"], "legal")
            self.assertEqual(geo_body["position_preference"], "rooftop")
            self.assertTrue(geo_body["include_positions"])
            self.assertTrue(geo_body["include_tree"])
            self.assertNotIn("country", geo_body)

            self.assertEqual(rows[0].result["locality"], "Chicago")
            self.assertEqual(rows[1].error, "row failed")
            self.assertIsNone(rows[2].result["lat"])

    def test_format_address_endpoint(self) -> None:
        with FakeServer() as server:
            with MailwomanClient(server.url) as client:
                res = client.format_address(
                    {
                        "house_number": "233",
                        "street": "S Wacker Dr",
                        "locality": "Chicago",
                        "region": "IL",
                        "postcode": "60606",
                    },
                    "us",
                )
            self.assertIn("233 S Wacker Dr", res["formatted"])
            self.assertTrue(res["canonicalKey"].startswith("US|"))

    def test_reverse_endpoint_with_layers_and_limit(self) -> None:
        with FakeServer() as server:
            with MailwomanClient(server.url) as client:
                res = client.reverse(40.7128, -74.0060, layers=["locality", "country"], limit=2)
            self.assertEqual(res["containment"], "polygon")
            self.assertEqual([h["placetype"] for h in res["hierarchy"]], ["locality", "country"])

    def test_autocomplete_404_cached_across_client_instances(self) -> None:
        with FakeServer(enable_autocomplete=True) as server:
            with MailwomanClient(server.url) as client:
                hits = client.autocomplete("new york", near=(40.7, -74.0))
            self.assertEqual(len(hits), 1)
            self.assertEqual(hits[0]["country"], "US")

        with FakeServer(enable_autocomplete=False) as server:
            with MailwomanClient(server.url) as client1:
                self.assertEqual(client1.autocomplete("new york"), [])
            with MailwomanClient(server.url) as client2:
                self.assertEqual(client2.autocomplete("london"), [])
            # Capability cached across short-lived clients keyed by endpoint URL.
            self.assertEqual(len([r for r in server.requests if r[1] == "/v1/autocomplete"]), 1)

    def test_invalid_endpoint_rejected(self) -> None:
        with self.assertRaises(ValueError):
            MailwomanClient("ftp://example.com")


class TestPackaging(unittest.TestCase):
    def test_package_zip_is_valid_qgis_archive(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = pathlib.Path(tmp) / "mailwoman.zip"
            built = build_zip(out)
            self.assertEqual(built, out)
            errors = validate_zip(built)
            self.assertEqual(errors, [])


if __name__ == "__main__":
    unittest.main()

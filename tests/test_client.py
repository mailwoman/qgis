# SPDX-License-Identifier: GPL-2.0-or-later
"""Client tests. These need no QGIS."""

import pytest

from mailwoman_qgis.client import MailwomanClient, MailwomanError, chunked
from tests.fake_server import FakeServer


def test_endpoint_is_validated_and_normalized():
    assert MailwomanClient("http://localhost:7788/").endpoint == "http://localhost:7788"
    with pytest.raises(ValueError):
        MailwomanClient("localhost:7788")


def test_chunked():
    assert [list(c) for c in chunked(["a", "b", "c"], 2)] == [["a", "b"], ["c"]]
    with pytest.raises(ValueError):
        list(chunked(["a"], 0))


def test_health_parse_geocode():
    with FakeServer() as server:
        client = MailwomanClient(server.url)
        assert client.health()["status"] == "ok"
        parsed = client.parse("1 madison ave madison wi 53703")
        assert parsed["components"][0] == {"tag": "house_number", "value": "1"}
        result = client.geocode("233 S Wacker Dr, Chicago, IL 60606")
        assert result["resolution_tier"] == "admin"


def test_batch_keeps_order_and_isolates_row_errors():
    with FakeServer() as server:
        client = MailwomanClient(server.url)
        rows = client.batch(["12 Queen Street, Auckland", "boom", "nowhere"])
        assert [r.input for r in rows] == ["12 Queen Street, Auckland", "boom", "nowhere"]
        assert rows[0].result["resolution_tier"] == "address_point"
        assert rows[1].error == "row failed" and rows[1].result is None
        assert rows[2].result["lat"] is None


def test_batch_all_splits_into_requests():
    with FakeServer() as server:
        client = MailwomanClient(server.url)
        addresses = [f"addr {i}" for i in range(7)]
        rows = list(client.batch_all(addresses, batch_size=3))
        assert [r.input for r in rows] == addresses
        batch_calls = [r for r in server.requests if r[1] == "/v1/batch"]
        assert [len(r[2]["addresses"]) for r in batch_calls] == [3, 3, 1]


def test_batch_all_stops_when_canceled():
    with FakeServer() as server:
        client = MailwomanClient(server.url)
        rows = list(client.batch_all(["a", "b", "c"], batch_size=1, is_canceled=lambda: True))
        assert rows == []


def test_http_error_uses_server_envelope():
    with FakeServer() as server:
        client = MailwomanClient(server.url)
        with pytest.raises(MailwomanError) as info:
            client.parse("boom")
        assert info.value.status == 500
        assert "internal error" in str(info.value) and "test failure" in str(info.value)


def test_unreachable_server_has_no_status():
    client = MailwomanClient("http://127.0.0.1:9", timeout=2)
    with pytest.raises(MailwomanError) as info:
        client.health()
    assert info.value.status is None

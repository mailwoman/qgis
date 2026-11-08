# SPDX-License-Identifier: GPL-2.0-or-later
"""Result-mapping tests. These need no QGIS."""

from mailwoman_qgis.results import (
    GEOCODE_FIELDS,
    OPENSTREETMAP_CREDIT,
    PARSE_FIELDS,
    geocode_attributes,
    parse_attributes,
)
from tests.fake_server import geocode_result


def test_every_geocode_field_is_filled_or_none():
    row = geocode_attributes(geocode_result("233 S Wacker Dr, Chicago, IL 60606"))
    assert set(row) == {f.name for f in GEOCODE_FIELDS}
    assert row["mw_status"] == "ok"
    assert row["mw_tier"] == "admin"
    assert row["mw_country"] == "US"
    assert row["mw_credit"] is None


def test_openstreetmap_source_carries_credit():
    row = geocode_attributes(geocode_result("12 Queen Street, Auckland"))
    assert row["mw_source"] == "openstreetmap:nz"
    assert row["mw_release"] == "2026-08-06"
    assert row["mw_credit"] == OPENSTREETMAP_CREDIT
    assert row["mw_uncert_m"] == 5.0


def test_no_coordinate_is_no_match():
    row = geocode_attributes(geocode_result("nowhere"))
    assert row["mw_status"] == "no_match"
    assert row["mw_lat"] is None


def test_error_row():
    row = geocode_attributes(None, "row failed")
    assert row["mw_status"] == "error"
    assert row["mw_error"] == "row failed"


def test_parse_columns_and_other():
    response = {
        "components": [
            {"tag": "house_number", "value": "1"},
            {"tag": "street", "value": "Madison"},
            {"tag": "prefecture", "value": "東京都"},
            {"tag": "street", "value": "Second"},
        ]
    }
    row = parse_attributes(response)
    assert set(row) == {f.name for f in PARSE_FIELDS}
    assert row["mw_house_number"] == "1"
    assert row["mw_street"] == "Madison"
    assert row["mw_other"] == "prefecture=東京都; street=Second"


def test_parse_error():
    assert parse_attributes(None, "bad")["mw_other"] == "error=bad"

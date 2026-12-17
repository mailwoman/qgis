# SPDX-License-Identifier: GPL-2.0-or-later
"""Pure-Python unit tests for attribute mapping across Geocode, Parse, Reverse, and Format."""

from __future__ import annotations

import unittest

from mailwoman.results import (
    FORMAT_FIELDS,
    GEOCODE_FIELDS,
    GEOCODE_QA_FIELDS,
    OPENSTREETMAP_CREDIT,
    PARSE_FIELDS,
    REVERSE_FIELDS,
    format_attributes,
    geocode_attributes,
    parse_attributes,
    reverse_attributes,
)


class TestResultMapping(unittest.TestCase):
    def test_geocode_attributes_full_match_with_osm_credit(self) -> None:
        row = geocode_attributes(
            {
                "lat": -36.8446,
                "lon": 174.7669,
                "resolution_tier": "address_point",
                "epistemic_status": "observed",
                "uncertainty_m": 5.0,
                "house_number": "12",
                "street": "Queen Street",
                "unit": "Suite 4",
                "locality": "Auckland",
                "postcode": "1010",
                "countryCode": "NZ",
                "coordinate_source": {"source": "openstreetmap:nz", "release": "2026-08-06"},
            }
        )
        self.assertEqual(set(row.keys()), {f.name for f in GEOCODE_FIELDS})
        self.assertEqual(row["mw_status"], "ok")
        self.assertEqual(row["mw_house_number"], "12")
        self.assertEqual(row["mw_street"], "Queen Street")
        self.assertEqual(row["mw_unit"], "Suite 4")
        self.assertEqual(row["mw_locality"], "Auckland")
        self.assertEqual(row["mw_postcode"], "1010")
        self.assertEqual(row["mw_country"], "NZ")
        self.assertEqual(row["mw_resolution_tier"], "address_point")
        self.assertEqual(row["mw_epistemic_status"], "observed")
        self.assertEqual(row["mw_credit"], OPENSTREETMAP_CREDIT)
        self.assertIsNone(row["mw_error"])

    def test_geocode_attributes_with_qa_fields(self) -> None:
        row = geocode_attributes(
            {
                "lat": 41.878876,
                "lon": -87.635915,
                "resolution_tier": "address_point",
                "kind": "address",
                "epistemic_status": "designated",
                "placement": "rooftop",
                "altitude_m": 182.5,
                "dependent_locality": "Loop",
                "admin_coherence": {"region": "confirmed", "country": "confirmed"},
                "corroboration": {"status": "corroborated", "distance_m": 3.2},
                "support": {"country": "US", "input": "en-Latn", "embeddedNameScripts": [], "depth": "address_point"},
            },
            include_qa=True,
        )
        self.assertEqual(set(row.keys()), {f.name for f in (GEOCODE_FIELDS + GEOCODE_QA_FIELDS)})
        self.assertEqual(row["mw_dependent_locality"], "Loop")
        self.assertEqual(row["mw_placement"], "rooftop")
        self.assertEqual(row["mw_kind"], "address")
        self.assertEqual(row["mw_altitude_m"], 182.5)
        self.assertEqual(row["mw_admin_coherence"], "region=confirmed, country=confirmed")
        self.assertEqual(row["mw_corroboration_status"], "corroborated")
        self.assertEqual(row["mw_corroboration_m"], 3.2)
        self.assertEqual(row["mw_support_depth"], "address_point")

    def test_geocode_attributes_no_match_and_error(self) -> None:
        no_match = geocode_attributes({"lat": None, "lon": None, "resolution_tier": "admin"})
        self.assertEqual(no_match["mw_status"], "no_match")
        self.assertIsNone(no_match["mw_error"])

        errored = geocode_attributes(None, "Empty address")
        self.assertEqual(errored["mw_status"], "error")
        self.assertEqual(errored["mw_error"], "Empty address")

    def test_parse_attributes_known_and_extra_tags(self) -> None:
        row = parse_attributes(
            {
                "components": [
                    {"tag": "house_number", "value": "1"},
                    {"tag": "street", "value": "Madison"},
                    {"tag": "street_suffix", "value": "Ave"},
                    {"tag": "locality", "value": "Madison"},
                    {"tag": "cedex", "value": "CEDEX 9"},
                ]
            }
        )
        self.assertEqual(set(row.keys()), {f.name for f in PARSE_FIELDS})
        self.assertEqual(row["mw_house_number"], "1")
        self.assertEqual(row["mw_street"], "Madison")
        self.assertEqual(row["mw_street_suffix"], "Ave")
        self.assertEqual(row["mw_locality"], "Madison")
        self.assertEqual(row["mw_other"], "cedex=CEDEX 9")
        self.assertIsNone(row["mw_error"])

    def test_parse_attributes_error(self) -> None:
        row = parse_attributes(None, "HTTP 500")
        self.assertEqual(row["mw_error"], "HTTP 500")
        self.assertIsNone(row["mw_other"])

    def test_reverse_attributes_enriched_hierarchy_and_error(self) -> None:
        row = reverse_attributes(
            {
                "containment": "polygon",
                "hierarchy": [
                    {
                        "id": 85865687,
                        "name": "Civic Center",
                        "placetype": "neighbourhood",
                        "country": "US",
                        "distanceKm": 0.12,
                    },
                    {"id": 85977539, "name": "New York", "placetype": "locality", "country": "US"},
                    {"id": 102081863, "name": "New York County", "placetype": "county", "country": "US"},
                    {"id": 85688543, "name": "New York", "placetype": "region", "country": "US"},
                    {"id": 85633793, "name": "United States", "placetype": "country", "country": "US"},
                ],
            }
        )
        self.assertEqual(set(row.keys()), {f.name for f in REVERSE_FIELDS})
        self.assertEqual(row["mw_wof_id"], "85865687")
        self.assertEqual(row["mw_place_name"], "Civic Center")
        self.assertEqual(row["mw_placetype"], "neighbourhood")
        self.assertEqual(row["mw_neighbourhood"], "Civic Center")
        self.assertEqual(row["mw_locality"], "New York")
        self.assertEqual(row["mw_county"], "New York County")
        self.assertEqual(row["mw_region"], "New York")
        self.assertEqual(row["mw_country"], "United States")
        self.assertEqual(row["mw_containment"], "polygon")
        self.assertEqual(row["mw_distance_km"], 0.12)
        self.assertIsNone(row["mw_error"])

        errored = reverse_attributes(None, "Empty geometry")
        self.assertEqual(errored["mw_error"], "Empty geometry")
        self.assertIsNone(errored["mw_place_name"])

    def test_format_attributes_ok_and_error(self) -> None:
        row = format_attributes(
            {"formatted": "233 S Wacker Dr\nChicago IL 60606", "canonicalKey": "US|233|s wacker dr"}
        )
        self.assertEqual(set(row.keys()), {f.name for f in FORMAT_FIELDS})
        self.assertEqual(row["mw_formatted"], "233 S Wacker Dr\nChicago IL 60606")
        self.assertEqual(row["mw_canonical_key"], "US|233|s wacker dr")
        self.assertIsNone(row["mw_error"])

        errored = format_attributes(None, "Country code is required")
        self.assertEqual(errored["mw_error"], "Country code is required")
        self.assertIsNone(errored["mw_formatted"])


if __name__ == "__main__":
    unittest.main()

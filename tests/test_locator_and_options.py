# SPDX-License-Identifier: GPL-2.0-or-later
"""Unit tests for Locator formatting/helpers and Options/HealthCheck logic.

Runs cleanly without PyQGIS using focused stubs, and runs real PyQGIS
widget/locator tests when PyQGIS is present (see also ``test_qgis_headless.py``).
"""

from __future__ import annotations

import importlib
import unittest

try:
    import qgis.core  # noqa: F401

    HAS_QGIS = True
except ImportError:
    HAS_QGIS = False


class TestLocatorAndOptionsMetadata(unittest.TestCase):
    def test_metadata_file_has_required_v1_fields(self) -> None:
        import configparser
        import pathlib

        meta_path = pathlib.Path(__file__).resolve().parent.parent / "mailwoman" / "metadata.txt"
        parser = configparser.ConfigParser()
        parser.read(meta_path, encoding="utf-8")
        general = parser["general"]
        self.assertEqual(general["name"], "Mailwoman Address Geocoder")
        self.assertEqual(general["version"], "2.0.1")
        self.assertEqual(general["qgisMinimumVersion"], "3.34")
        self.assertEqual(general["qgisMaximumVersion"], "4.99")
        self.assertNotIn("supportsQt6", general)
        self.assertEqual(general["email"], "hello@sister.software")
        self.assertEqual(general["repository"], "https://github.com/mailwoman/qgis")
        self.assertEqual(general["tracker"], "https://github.com/mailwoman/qgis/issues")
        self.assertEqual(general["homepage"], "https://mailwoman.post/guides/use-qgis-plugin")
        self.assertEqual(general["icon"], "icon.svg")
        self.assertIn("•", general["about"])
        self.assertNotIn("###", general["about"])

    def test_distinct_toolbar_svg_icons_exist(self) -> None:
        import pathlib

        plugin_dir = pathlib.Path(__file__).resolve().parent.parent / "mailwoman"
        seal_text = (plugin_dir / "icon.svg").read_text(encoding="utf-8")
        reverse_text = (plugin_dir / "reverse_icon.svg").read_text(encoding="utf-8")
        self.assertIn("<svg", seal_text)
        self.assertIn("<svg", reverse_text)
        self.assertNotEqual(seal_text, reverse_text)

    @unittest.skipUnless(HAS_QGIS, "PyQGIS not installed in this Python environment")
    def test_options_health_summary_and_locator_label_helpers(self) -> None:
        locator = importlib.import_module("mailwoman.locator")
        options = importlib.import_module("mailwoman.options")

        summary = options.format_health_summary(
            "http://127.0.0.1:9895",
            {"status": "ok", "model": {"name": "mw-v12", "version": "12.7.0"}},
        )
        self.assertIn("http://127.0.0.1:9895", summary)
        self.assertIn("mw-v12 12.7.0", summary)

        label = locator._format_geocode_label(
            {
                "house_number": "233",
                "street": "S Wacker Dr",
                "locality": "Chicago",
                "region": "IL",
                "postcode": "60606",
                "countryCode": "US",
            },
            "fallback",
        )
        self.assertEqual(label, "233 S Wacker Dr, Chicago, IL, 60606, US")
        self.assertLess(locator._scale_for_kind("address_point"), locator._scale_for_kind("region"))


if __name__ == "__main__":
    unittest.main()

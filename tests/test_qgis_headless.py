# SPDX-License-Identifier: GPL-2.0-or-later
"""Headless QGIS integration suite + 10,000-row streaming throughput benchmark.

Skipped automatically when ``qgis.core`` is not importable. Run inside a QGIS
container (for example ``docker.io/qgis/qgis:ltr`` or ``docker.io/qgis/qgis:latest``):

    QT_QPA_PLATFORM=offscreen python3 -m unittest -v tests/test_qgis_headless.py
"""

from __future__ import annotations

import os
import time
import unittest
from typing import Any

try:
    from qgis.core import (
        QgsApplication,
        QgsCoordinateReferenceSystem,
        QgsCoordinateTransform,
        QgsFeature,
        QgsGeometry,
        QgsLocatorContext,
        QgsPointXY,
        QgsProcessingContext,
        QgsProcessingFeedback,
        QgsProject,
        QgsVectorLayer,
    )

    HAS_QGIS = True
except ImportError:
    HAS_QGIS = False

from mailwoman.client import clear_capability_cache

from tests.fake_server import FakeServer


class _FakeFeedback:
    def __init__(self, *, canceled: bool = False) -> None:
        self._canceled = canceled

    def isCanceled(self) -> bool:
        return self._canceled


class _StubIface:
    def __init__(self, canvas: Any) -> None:
        self._canvas = canvas
        self.options_opened: list[str] = []
        self.menu_actions: list[tuple[str, Any]] = []
        self.docks: list[Any] = []
        self.locator_filters: list[Any] = []
        self.options_factories: list[Any] = []

    def mapCanvas(self) -> Any:
        return self._canvas

    def mainWindow(self) -> Any:
        return None

    def showOptionsDialog(self, _parent: Any = None, currentPage: str = "") -> None:
        self.options_opened.append(currentPage)

    def addPluginToMenu(self, menu: str, action: Any) -> None:
        self.menu_actions.append((menu, action))

    def removePluginMenu(self, menu: str, action: Any) -> None:
        self.menu_actions = [pair for pair in self.menu_actions if pair != (menu, action)]

    def addDockWidget(self, _area: Any, dock: Any) -> None:
        self.docks.append(dock)

    def removeDockWidget(self, dock: Any) -> None:
        if dock in self.docks:
            self.docks.remove(dock)

    def registerOptionsWidgetFactory(self, factory: Any) -> None:
        self.options_factories.append(factory)

    def unregisterOptionsWidgetFactory(self, factory: Any) -> None:
        if factory in self.options_factories:
            self.options_factories.remove(factory)

    def registerLocatorFilter(self, filt: Any) -> None:
        self.locator_filters.append(filt)

    def deregisterLocatorFilter(self, filt: Any) -> None:
        if filt in self.locator_filters:
            self.locator_filters.remove(filt)


@unittest.skipUnless(HAS_QGIS, "PyQGIS is not available in this Python environment")
class TestQgisHeadless(unittest.TestCase):
    qgs: Any = None
    provider: Any = None

    @classmethod
    def setUpClass(cls) -> None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from mailwoman.provider import MailwomanProvider

        cls.qgs = QgsApplication([], False)
        cls.qgs.initQgis()
        cls.provider = MailwomanProvider()
        added = cls.qgs.processingRegistry().addProvider(cls.provider)
        assert added, "Failed to register MailwomanProvider"

    @classmethod
    def tearDownClass(cls) -> None:
        if cls.qgs is not None:
            if cls.provider is not None:
                cls.qgs.processingRegistry().removeProvider(cls.provider)
            cls.qgs.exitQgis()

    def tearDown(self) -> None:
        clear_capability_cache()

    def _run_alg(self, alg_id: str, parameters: dict[str, Any], feedback: Any = None) -> Any:
        alg = self.qgs.processingRegistry().createAlgorithmById(alg_id)
        self.assertIsNotNone(alg, f"{alg_id} not registered")
        context = QgsProcessingContext()
        fb = feedback or QgsProcessingFeedback()
        ok, problem = alg.checkParameterValues(parameters, context)
        self.assertTrue(ok, problem)
        results, ok = alg.run(parameters, context, fb)
        self.assertTrue(ok, f"Algorithm {alg_id} failed")
        return context.takeResultLayer(results["OUTPUT"])

    def _address_layer(self, rows: list[tuple[int, str | None]], geometry: str = "NoGeometry") -> Any:
        sep = "&" if "?" in geometry else "?"
        uri = f"{geometry}{sep}field=id:integer&field=address:string"
        layer = QgsVectorLayer(uri, "addresses", "memory")
        self.assertTrue(layer.isValid(), uri)
        feats = []
        for idx, addr in rows:
            feat = QgsFeature(layer.fields())
            feat.setAttributes([idx, addr])
            if geometry != "NoGeometry":
                feat.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(idx, idx)))
            feats.append(feat)
        layer.dataProvider().addFeatures(feats)
        return layer

    def _multi_column_layer(self) -> Any:
        uri = "NoGeometry?field=id:integer&field=street:string&field=city:string&field=postcode:string"
        layer = QgsVectorLayer(uri, "multi_col", "memory")
        self.assertTrue(layer.isValid())
        feat = QgsFeature(layer.fields())
        feat.setAttributes([1, "233 S Wacker Dr", "Chicago, IL", "60606"])
        layer.dataProvider().addFeatures([feat])
        return layer

    def test_provider_registration_and_icon(self) -> None:
        prov = self.qgs.processingRegistry().providerById("mailwoman")
        self.assertIsNotNone(prov)
        ids = {alg.id() for alg in prov.algorithms()}
        self.assertEqual(ids, {"mailwoman:geocode", "mailwoman:parse", "mailwoman:reverse", "mailwoman:format"})
        self.assertFalse(prov.icon().isNull())

    def test_geocode_single_column_and_qa_attributes(self) -> None:
        from mailwoman.results import OPENSTREETMAP_CREDIT

        rows = [
            (0, "233 S Wacker Dr, Chicago, IL 60606"),
            (1, "12 Queen Street, Auckland"),
            (2, "nowhere"),
            (3, "boom"),
            (4, None),
            (5, "233 S Wacker Dr, Chicago, IL 60606"),
        ]
        with FakeServer() as server:
            layer = self._run_alg(
                "mailwoman:geocode",
                {
                    "INPUT": self._address_layer(rows),
                    "ADDRESS_EXPRESSION": '"address"',
                    "ENDPOINT": server.url,
                    "KEEP_UNMATCHED": True,
                    "INCLUDE_QA_FIELDS": True,
                    "BATCH_SIZE": 50,
                    "CONCURRENCY": 2,
                    "OUTPUT": "TEMPORARY_OUTPUT",
                },
            )
            batch_reqs = [r for r in server.requests if r[1] == "/v1/batch"]

        self.assertEqual(len(batch_reqs), 1)
        self.assertEqual(layer.crs().authid(), "EPSG:4326")
        by_id = {f["id"]: f for f in layer.getFeatures()}
        self.assertEqual(len(by_id), 6)

        chicago = by_id[0]
        self.assertEqual(chicago["mw_status"], "ok")
        self.assertEqual(chicago["mw_house_number"], "233")
        self.assertEqual(chicago["mw_street"], "S Wacker Dr")
        self.assertEqual(chicago["mw_locality"], "Chicago")
        self.assertEqual(chicago["mw_region"], "IL")
        self.assertEqual(chicago["mw_postcode"], "60606")
        self.assertEqual(chicago["mw_country"], "US")
        self.assertEqual(chicago["mw_resolution_tier"], "address_point")
        self.assertEqual(chicago["mw_epistemic_status"], "designated")
        self.assertEqual(chicago["mw_dependent_locality"], "Loop")
        self.assertEqual(chicago["mw_placement"], "rooftop")
        self.assertEqual(chicago["mw_kind"], "address")
        self.assertAlmostEqual(chicago["mw_altitude_m"], 182.5, places=2)
        self.assertEqual(chicago["mw_admin_coherence"], "region=confirmed, country=confirmed")
        self.assertEqual(chicago["mw_corroboration_status"], "corroborated")
        self.assertAlmostEqual(chicago["mw_corroboration_m"], 3.2, places=2)
        self.assertEqual(chicago["mw_support_depth"], "address_point")
        pt = chicago.geometry().asPoint()
        self.assertAlmostEqual(pt.x(), -87.635915, places=5)
        self.assertAlmostEqual(pt.y(), 41.878876, places=5)

        auckland = by_id[1]
        self.assertEqual(auckland["mw_unit"], "Suite 4")
        self.assertEqual(auckland["mw_credit"], OPENSTREETMAP_CREDIT)

        self.assertEqual(by_id[2]["mw_status"], "no_match")
        self.assertTrue(by_id[2].geometry().isNull())
        self.assertEqual(by_id[3]["mw_status"], "error")
        self.assertEqual(by_id[3]["mw_error"], "row failed")
        self.assertEqual(by_id[4]["mw_error"], "Empty address")
        self.assertEqual(by_id[5]["mw_locality"], "Chicago")

    def test_geocode_multi_column_expression_and_drop_unmatched(self) -> None:
        with FakeServer() as server:
            layer = self._run_alg(
                "mailwoman:geocode",
                {
                    "INPUT": self._multi_column_layer(),
                    "ADDRESS_EXPRESSION": 'concat("street", \', \', "city", \' \', "postcode")',
                    "ENDPOINT": server.url,
                    "KEEP_UNMATCHED": False,
                    "OUTPUT": "TEMPORARY_OUTPUT",
                },
            )
        feats = list(layer.getFeatures())
        self.assertEqual(len(feats), 1)
        self.assertEqual(feats[0]["mw_locality"], "Chicago")
        self.assertEqual(feats[0]["mw_postcode"], "60606")

    def test_parse_native_batch_and_fallback_preserve_geometry(self) -> None:
        rows = [(0, "1 madison ave madison wi 53703"), (1, "boom")]
        for enable_batch in (True, False):
            clear_capability_cache()
            with FakeServer(enable_parse_batch=enable_batch) as server:
                layer = self._run_alg(
                    "mailwoman:parse",
                    {
                        "INPUT": self._address_layer(rows, geometry="Point?crs=EPSG:3857"),
                        "ADDRESS_EXPRESSION": '"address"',
                        "ENDPOINT": server.url,
                        "BATCH_SIZE": 10,
                        "CONCURRENCY": 2,
                        "OUTPUT": "TEMPORARY_OUTPUT",
                    },
                )
            self.assertEqual(layer.crs().authid(), "EPSG:3857")
            feats = list(layer.getFeatures())
            self.assertEqual(len(feats), 2)
            self.assertEqual(feats[0]["mw_house_number"], "1")
            self.assertEqual(feats[0]["mw_street"], "Madison")
            self.assertEqual(feats[0]["mw_street_suffix"], "Ave")
            self.assertEqual(feats[0]["mw_locality"], "Madison")
            self.assertEqual(feats[0]["mw_region"], "WI")
            self.assertEqual(feats[0]["mw_postcode"], "53703")
            self.assertFalse(feats[0].geometry().isNull())
            self.assertTrue(bool(feats[1]["mw_error"]))

    def test_format_algorithm_auto_detects_mw_columns(self) -> None:
        uri = (
            "NoGeometry?field=id:integer&field=mw_house_number:string&field=mw_street:string"
            "&field=mw_locality:string&field=mw_region:string&field=mw_postcode:string&field=mw_country:string"
        )
        layer = QgsVectorLayer(uri, "parsed_rows", "memory")
        self.assertTrue(layer.isValid())
        f1 = QgsFeature(layer.fields())
        f1.setAttributes([1, "233", "S Wacker Dr", "Chicago", "IL", "60606", "US"])
        f2 = QgsFeature(layer.fields())
        f2.setAttributes([2, None, None, None, None, None, None])
        layer.dataProvider().addFeatures([f1, f2])

        with FakeServer() as server:
            out = self._run_alg(
                "mailwoman:format",
                {
                    "INPUT": layer,
                    "ENDPOINT": server.url,
                    "OUTPUT": "TEMPORARY_OUTPUT",
                },
            )
        by_id = {f["id"]: f for f in out.getFeatures()}
        self.assertIn("233 S Wacker Dr", by_id[1]["mw_formatted"])
        self.assertTrue(str(by_id[1]["mw_canonical_key"]).startswith("US|"))
        self.assertEqual(by_id[2]["mw_error"], "No non-empty address components")

    def test_reverse_geocode_transforms_epsg3857_and_respects_layers_limit(self) -> None:
        wgs84 = QgsCoordinateReferenceSystem("EPSG:4326")
        mercator = QgsCoordinateReferenceSystem("EPSG:3857")
        to_3857 = QgsCoordinateTransform(wgs84, mercator, QgsProject.instance())

        layer = QgsVectorLayer("Point?crs=EPSG:3857&field=id:integer", "projected_points", "memory")
        self.assertTrue(layer.isValid())

        test_points = [
            (0, QgsPointXY(-74.0060, 40.7128)),  # New York
            (1, QgsPointXY(-0.1278, 51.5074)),  # London
            (2, QgsPointXY(2.3522, 48.8566)),  # Paris
        ]
        feats = []
        for idx, pt4326 in test_points:
            feat = QgsFeature(layer.fields())
            feat.setAttributes([idx])
            feat.setGeometry(QgsGeometry.fromPointXY(to_3857.transform(pt4326)))
            feats.append(feat)
        empty_feat = QgsFeature(layer.fields())
        empty_feat.setAttributes([3])
        feats.append(empty_feat)
        layer.dataProvider().addFeatures(feats)

        with FakeServer() as server:
            out = self._run_alg(
                "mailwoman:reverse",
                {
                    "INPUT": layer,
                    "ENDPOINT": server.url,
                    "BATCH_SIZE": 2,
                    "CONCURRENCY": 2,
                    "OUTPUT": "TEMPORARY_OUTPUT",
                },
            )

        self.assertEqual(out.crs().authid(), "EPSG:3857")
        by_id = {f["id"]: f for f in out.getFeatures()}
        self.assertEqual(by_id[0]["mw_wof_id"], "85865687")
        self.assertEqual(by_id[0]["mw_place_name"], "Civic Center")
        self.assertEqual(by_id[0]["mw_placetype"], "neighbourhood")
        self.assertEqual(by_id[0]["mw_neighbourhood"], "Civic Center")
        self.assertEqual(by_id[0]["mw_locality"], "New York")
        self.assertEqual(by_id[0]["mw_county"], "New York County")
        self.assertEqual(by_id[0]["mw_region"], "New York")
        self.assertEqual(by_id[0]["mw_country"], "United States")
        self.assertEqual(by_id[0]["mw_containment"], "polygon")
        self.assertAlmostEqual(by_id[0]["mw_distance_km"], 0.12, places=2)

        self.assertEqual(by_id[1]["mw_place_name"], "London")
        self.assertEqual(by_id[1]["mw_country"], "United Kingdom")

        self.assertEqual(by_id[2]["mw_place_name"], "Paris")
        self.assertEqual(by_id[2]["mw_containment"], "approximate")

        self.assertEqual(by_id[3]["mw_error"], "Empty geometry")

        # Verify LAYERS and LIMIT parameters pass through cleanly.
        with FakeServer() as server:
            filtered = self._run_alg(
                "mailwoman:reverse",
                {
                    "INPUT": layer,
                    "LAYERS": "locality,country",
                    "LIMIT": 2,
                    "ENDPOINT": server.url,
                    "OUTPUT": "TEMPORARY_OUTPUT",
                },
            )
        f_by_id = {f["id"]: f for f in filtered.getFeatures()}
        self.assertEqual(f_by_id[0]["mw_place_name"], "New York")
        self.assertEqual(f_by_id[0]["mw_placetype"], "locality")

    def test_locator_filter_search_fallback_error_and_trigger(self) -> None:
        from mailwoman.compat import locator_result_user_data
        from mailwoman.locator import MailwomanLocatorFilter
        from qgis.gui import QgsMapCanvas

        canvas = QgsMapCanvas()
        canvas.setDestinationCrs(QgsCoordinateReferenceSystem("EPSG:3857"))
        canvas.resize(400, 300)
        iface = _StubIface(canvas)

        with FakeServer(enable_autocomplete=True) as server:
            filt = MailwomanLocatorFilter(iface, endpoint_override=server.url, debounce_ms=0)
            self.assertEqual(filt.prefix(), "mw")
            cloned = filt.clone()
            fetched: list[Any] = []
            cloned.resultFetched.connect(fetched.append)
            cloned.fetchResults("New York", QgsLocatorContext(), _FakeFeedback())

            self.assertEqual(len(fetched), 1)
            data = locator_result_user_data(fetched[0])
            self.assertAlmostEqual(data["lat"], 40.7128, places=4)
            self.assertAlmostEqual(data["lon"], -74.0060, places=4)

            cloned.triggerResult(fetched[0])
            center = canvas.center()
            self.assertAlmostEqual(center.x(), -8238310.24, delta=50.0)
            self.assertAlmostEqual(center.y(), 4970071.58, delta=50.0)
            self.assertIsNotNone(filt._marker_state.marker)

            filt.clear_marker()
            self.assertIsNone(filt._marker_state.marker)

        # Fallback to /v1/geocode when autocomplete is 404.
        with FakeServer(enable_autocomplete=False) as server:
            filt = MailwomanLocatorFilter(iface, endpoint_override=server.url, debounce_ms=0)
            fetched = []
            filt.resultFetched.connect(fetched.append)
            filt.fetchResults("233 S Wacker Dr, Chicago, IL 60606", QgsLocatorContext(), _FakeFeedback())
            self.assertEqual(len(fetched), 1)
            self.assertIn("233 S Wacker Dr", fetched[0].displayString)

        # Actionable error result opens Settings when triggered.
        err_filt = MailwomanLocatorFilter(iface, endpoint_override="http://127.0.0.1:9", debounce_ms=0)
        err_fetched: list[Any] = []
        err_filt.resultFetched.connect(err_fetched.append)
        err_filt.fetchResults("Chicago", QgsLocatorContext(), _FakeFeedback())
        self.assertEqual(len(err_fetched), 1)
        self.assertEqual(locator_result_user_data(err_fetched[0]), {"action": "open_settings"})
        err_filt.triggerResult(err_fetched[0])
        self.assertEqual(iface.options_opened, ["Mailwoman"])

    def test_dock_map_tool_and_plugin_lifecycle(self) -> None:
        from mailwoman import settings
        from mailwoman.dock import PINS_LAYER_NAME, MailwomanDockWidget
        from mailwoman.map_tool import transform_point_to_wgs84
        from mailwoman.plugin import MailwomanPlugin
        from qgis.gui import QgsMapCanvas

        canvas = QgsMapCanvas()
        canvas.setDestinationCrs(QgsCoordinateReferenceSystem("EPSG:3857"))
        canvas.resize(400, 300)
        iface = _StubIface(canvas)

        # CRS transform helper for click-to-reverse tool.
        mercator = QgsCoordinateReferenceSystem("EPSG:3857")
        to_3857 = QgsCoordinateTransform(QgsCoordinateReferenceSystem("EPSG:4326"), mercator, QgsProject.instance())
        nyc_3857 = to_3857.transform(QgsPointXY(-74.0060, 40.7128))
        lat, lon = transform_point_to_wgs84(nyc_3857, mercator)
        self.assertAlmostEqual(lat, 40.7128, places=4)
        self.assertAlmostEqual(lon, -74.0060, places=4)

        # Dock widget search + add to Mailwoman Pins layer + reverse display.
        with FakeServer() as server:
            dock = MailwomanDockWidget(iface, endpoint_override=server.url)
            dock.address_edit.setText("233 S Wacker Dr, Chicago, IL 60606")
            task = dock.run_geocode()
            self.assertIsNotNone(task)
            assert task is not None
            ok = task.run()
            self.assertTrue(ok)
            task.finished(ok)
            self.assertTrue(dock.zoom_btn.isEnabled())
            self.assertTrue(dock.add_layer_btn.isEnabled())
            self.assertTrue(dock.copy_formatted_btn.isEnabled())

            pins_layer = dock.add_last_result_to_layer()
            self.assertIsNotNone(pins_layer)
            assert pins_layer is not None
            self.assertEqual(pins_layer.name(), PINS_LAYER_NAME)
            self.assertEqual(pins_layer.featureCount(), 1)

            # Reverse tab display and add-to-pins.
            dock.rev_coord_edit.setText("40.7128, -74.0060")
            rev_task = dock.run_manual_reverse()
            self.assertIsNotNone(rev_task)
            assert rev_task is not None
            rev_ok = rev_task.run()
            self.assertTrue(rev_ok)
            rev_task.finished(rev_ok)
            self.assertGreaterEqual(dock.reverse_table.rowCount(), 3)
            dock.add_last_reverse_to_layer()
            self.assertEqual(pins_layer.featureCount(), 2)
            dock.cleanup()
            QgsProject.instance().removeMapLayer(pins_layer.id())

        # Disable auto-start during headless lifecycle test so no external CLI is spawned.
        settings.set_auto_start_server(False)

        # Full plugin initGui() / unload() lifecycle leaves no leaked registrations.
        # removeProvider deletes the C++ QgsProcessingProvider instance, so recreate
        # the class-level provider afterward for subsequent tests.
        from mailwoman.provider import MailwomanProvider

        self.qgs.processingRegistry().removeProvider(type(self).provider)
        type(self).provider = None
        try:
            plugin = MailwomanPlugin(iface)
            plugin.initGui()
            self.assertGreaterEqual(len(iface.menu_actions), 8)
            self.assertEqual(len(iface.docks), 1)
            self.assertIsNotNone(plugin.reverse_tool)
            self.assertIsNotNone(plugin.server_manager)
            self.assertIsNotNone(plugin.dock_action)
            self.assertIsNotNone(plugin.reverse_tool_action)
            assert plugin.dock_action is not None and plugin.reverse_tool_action is not None
            self.assertFalse(plugin.dock_action.icon().isNull())
            self.assertFalse(plugin.reverse_tool_action.icon().isNull())
            plugin.unload()
            self.assertEqual(len(iface.menu_actions), 0)
            self.assertEqual(len(iface.docks), 0)
            self.assertEqual(len(iface.locator_filters), 0)
            self.assertEqual(len(iface.options_factories), 0)
            self.assertIsNone(plugin.server_manager)
        finally:
            settings.set_auto_start_server(True)
            type(self).provider = MailwomanProvider()
            self.qgs.processingRegistry().addProvider(type(self).provider)

    def test_unreachable_server_fails_geocode(self) -> None:
        alg = self.qgs.processingRegistry().createAlgorithmById("mailwoman:geocode")
        context = QgsProcessingContext()
        _, ok = alg.run(
            {
                "INPUT": self._address_layer([(0, "somewhere")]),
                "ADDRESS_EXPRESSION": '"address"',
                "ENDPOINT": "http://127.0.0.1:9",
                "OUTPUT": "TEMPORARY_OUTPUT",
            },
            context,
            QgsProcessingFeedback(),
        )
        self.assertFalse(ok)

    def test_options_page_modes_and_async_health_check_task(self) -> None:
        from mailwoman import settings
        from mailwoman.client import DEFAULT_PORT
        from mailwoman.options import HealthCheckTask, MailwomanOptionsFactory

        factory = MailwomanOptionsFactory()
        self.assertFalse(factory.icon().isNull())
        page = factory.createWidget(None)

        # Managed local mode defaults to port 9895.
        page.managed_radio.setChecked(True)
        page.port_spin.setValue(DEFAULT_PORT)
        page.batch_size_spin.setValue(200)
        page.concurrency_spin.setValue(3)
        page.apply()
        self.assertEqual(settings.server_mode(), settings.SERVER_MODE_MANAGED)
        self.assertEqual(settings.local_port(), 9895)
        self.assertEqual(settings.endpoint(), "http://127.0.0.1:9895")
        self.assertEqual(settings.batch_size(), 200)
        self.assertEqual(settings.concurrency(), 3)

        # Remote mode switches active endpoint cleanly.
        page.remote_radio.setChecked(True)
        page.endpoint_edit.setText("https://geo.example.com")
        page.apply()
        self.assertEqual(settings.server_mode(), settings.SERVER_MODE_REMOTE)
        self.assertEqual(settings.endpoint(), "https://geo.example.com")

        # Restore managed default for clean state.
        settings.set_server_mode(settings.SERVER_MODE_MANAGED)

        with FakeServer() as server:
            done_payload: list[tuple[bool, Any, Any]] = []
            task = HealthCheckTask(
                server.url,
                on_done=lambda ok, health, err: done_payload.append((ok, health, err)),
            )
            ok = task.run()
            self.assertTrue(ok)
            task.finished(ok)
            self.assertEqual(len(done_payload), 1)
            self.assertTrue(done_payload[0][0])
            self.assertEqual(done_payload[0][1]["status"], "ok")

    def test_streaming_10k_row_throughput_benchmark(self) -> None:
        """Stream 10,000 rows concurrently and assert throughput, accuracy, and throttled progress."""
        row_count = 10_000
        uri = "NoGeometry?field=id:integer&field=address:string"
        layer = QgsVectorLayer(uri, "bench_10k", "memory")
        self.assertTrue(layer.isValid())

        feats = []
        fields = layer.fields()
        for i in range(row_count):
            f = QgsFeature(fields)
            f.setAttributes([i, f"Bench {i}, Testville, US"])
            feats.append(f)
        layer.dataProvider().addFeatures(feats)

        progress_updates: list[float] = []

        class _CountingFeedback(QgsProcessingFeedback):
            def setProgress(self, progress: float) -> None:
                progress_updates.append(progress)
                super().setProgress(progress)

        with FakeServer() as server:
            t0 = time.perf_counter()
            out = self._run_alg(
                "mailwoman:geocode",
                {
                    "INPUT": layer,
                    "ADDRESS_EXPRESSION": '"address"',
                    "ENDPOINT": server.url,
                    "BATCH_SIZE": 250,
                    "CONCURRENCY": 4,
                    "OUTPUT": "TEMPORARY_OUTPUT",
                },
                feedback=_CountingFeedback(),
            )
            elapsed = time.perf_counter() - t0
            batch_reqs = len([r for r in server.requests if r[1] == "/v1/batch"])
            conns = server.connections_opened

        out_count = out.featureCount()
        rows_per_sec = row_count / max(elapsed, 1e-6)
        print(
            f"\n[BENCHMARK] 10,000 rows geocoded in {elapsed:.3f}s "
            f"({rows_per_sec:,.0f} rows/s) | batch_requests={batch_reqs} | "
            f"tcp_connections={conns} | progress_updates={len(progress_updates)}"
        )
        self.assertEqual(out_count, row_count)
        self.assertEqual(batch_reqs, 40)
        self.assertLessEqual(conns, 6)
        self.assertLessEqual(len(progress_updates), 200)


if __name__ == "__main__":
    unittest.main()

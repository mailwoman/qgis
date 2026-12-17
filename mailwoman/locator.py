# SPDX-License-Identifier: GPL-2.0-or-later
"""QGIS Locator bar filter (``mw`` prefix) for interactive address/place search."""

from __future__ import annotations

import logging
import time
from typing import Any

from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsLocatorFilter,
    QgsLocatorResult,
    QgsMessageLog,
    QgsPointXY,
    QgsProject,
    QgsRectangle,
)
from qgis.PyQt.QtGui import QColor

from . import settings
from .client import MailwomanError
from .compat import (
    MESSAGE_LEVEL_WARNING,
    locator_result_user_data,
    set_locator_result_user_data,
    vertex_marker_icon_cross,
)
from .errors import format_user_error

WGS84 = "EPSG:4326"
DEFAULT_DEBOUNCE_MS = 150
_DEBOUNCE_SLICE_S = 0.02

_SCALE_BY_KIND: dict[str, float] = {
    "address_point": 2_000.0,
    "address": 2_000.0,
    "interpolated": 3_000.0,
    "venue": 3_000.0,
    "street": 5_000.0,
    "postcode": 25_000.0,
    "neighbourhood": 15_000.0,
    "borough": 50_000.0,
    "locality": 50_000.0,
    "county": 150_000.0,
    "region": 500_000.0,
    "country": 5_000_000.0,
}


def _scale_for_kind(kind: str | None) -> float:
    if not kind:
        return 5_000.0
    return _SCALE_BY_KIND.get(kind.lower(), 10_000.0)


def _format_geocode_label(result: dict[str, Any], fallback_query: str) -> str:
    parts: list[str] = []
    house = result.get("house_number")
    street = result.get("street")
    if house and street:
        parts.append(f"{house} {street}")
    elif street:
        parts.append(str(street))
    elif result.get("venue"):
        parts.append(str(result["venue"]))
    for key in ("locality", "region", "postcode", "countryCode"):
        val = result.get(key)
        if val:
            parts.append(str(val))
    return ", ".join(parts) if parts else fallback_query


_LOG = logging.getLogger(__name__)


class _MarkerState:
    """Shared pin holder so cloned locator filters reuse and clean up one canvas marker."""

    def __init__(self) -> None:
        self.marker: Any = None
        self.canvas: Any = None

    def clear(self) -> None:
        if self.marker is not None and self.canvas is not None:
            try:
                scene = self.canvas.scene()
                if scene is not None:
                    scene.removeItem(self.marker)
            except Exception as exc:
                _LOG.debug("Ignoring canvas marker cleanup error: %s", exc)
        self.marker = None
        self.canvas = None

    def place(self, canvas: Any, point: QgsPointXY) -> Any:
        self.clear()
        try:
            from qgis.gui import QgsVertexMarker
        except ImportError:  # pragma: no cover - headless environments without qgis.gui
            return None
        marker = QgsVertexMarker(canvas)
        marker.setCenter(point)
        marker.setColor(QColor("#1d4ed8"))
        marker.setIconSize(14)
        marker.setIconType(vertex_marker_icon_cross(QgsVertexMarker))
        marker.setPenWidth(3)
        self.marker = marker
        self.canvas = canvas
        return marker


class MailwomanLocatorFilter(QgsLocatorFilter):
    """QGIS Ctrl+K Locator filter prefixed with ``mw``."""

    def __init__(
        self,
        iface: Any = None,
        *,
        endpoint_override: str | None = None,
        debounce_ms: int = DEFAULT_DEBOUNCE_MS,
        _marker_state: _MarkerState | None = None,
    ) -> None:
        super().__init__()
        self.iface = iface
        self._endpoint_override = endpoint_override
        self._debounce_ms = max(0, int(debounce_ms))
        self._marker_state = _marker_state if _marker_state is not None else _MarkerState()

    def name(self) -> str:
        return "mailwoman"

    def displayName(self) -> str:
        return "Mailwoman Geocoder"

    def prefix(self) -> str:
        return "mw"

    def clone(self) -> MailwomanLocatorFilter:
        return MailwomanLocatorFilter(
            self.iface,
            endpoint_override=self._endpoint_override,
            debounce_ms=self._debounce_ms,
            _marker_state=self._marker_state,
        )

    def clear_marker(self) -> None:
        """Remove any map pin marker placed by this locator filter."""
        self._marker_state.clear()

    def _viewport_center_wgs84(self, context: Any) -> tuple[float, float] | None:
        extent = getattr(context, "targetExtent", None)
        crs = getattr(context, "targetExtentCrs", None)
        if extent is None or crs is None:
            return None
        try:
            if extent.isEmpty() or not crs.isValid():
                return None
            center = extent.center()
            wgs84 = QgsCoordinateReferenceSystem(WGS84)
            if crs != wgs84:
                transform = QgsCoordinateTransform(crs, wgs84, QgsProject.instance())
                center = transform.transform(center)
            lat, lon = float(center.y()), float(center.x())
            if -90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0:
                return (lat, lon)
        except Exception as exc:
            _LOG.debug("Ignoring locator viewport CRS transform error: %s", exc)
            return None
        return None

    def _debounce(self, feedback: Any) -> bool:
        """Wait ``_debounce_ms`` in short slices; return ``False`` if canceled."""
        remaining = self._debounce_ms / 1000.0
        while remaining > 0.0:
            if feedback.isCanceled():
                return False
            step = min(_DEBOUNCE_SLICE_S, remaining)
            time.sleep(step)
            remaining -= step
        return not feedback.isCanceled()

    def fetchResults(self, string: str, context: Any, feedback: Any) -> None:
        query = (string or "").strip()
        if len(query) < 2 or feedback.isCanceled():
            return
        if not self._debounce(feedback):
            return

        near = self._viewport_center_wgs84(context)
        timeout = min(10.0, settings.timeout_s())
        endpoint = self._endpoint_override or settings.endpoint()

        try:
            with settings.client(self._endpoint_override, timeout_override=timeout) as client:
                client.max_retries = 1
                suggestions = client.autocomplete(query, limit=8, near=near)
                if feedback.isCanceled():
                    return

                emitted = 0
                for item in suggestions:
                    if feedback.isCanceled():
                        return
                    lat = item.get("lat")
                    lon = item.get("lon")
                    if lat is None or lon is None:
                        continue
                    label = str(item.get("label") or item.get("value") or query)
                    subtitle = str(item.get("subtitle") or item.get("placetype") or "")
                    kind = str(item.get("placetype") or item.get("kind") or "")
                    result = QgsLocatorResult()
                    result.filter = self
                    result.displayString = label
                    result.description = subtitle
                    set_locator_result_user_data(
                        result,
                        {
                            "lat": float(lat),
                            "lon": float(lon),
                            "label": label,
                            "kind": kind,
                        },
                    )
                    self.resultFetched.emit(result)
                    emitted += 1

                if emitted == 0 and not feedback.isCanceled():
                    bias = [{"lat": near[0], "lon": near[1]}] if near is not None else None
                    geo = client.geocode(query, bias=bias)
                    if feedback.isCanceled():
                        return
                    lat = geo.get("lat")
                    lon = geo.get("lon")
                    if lat is not None and lon is not None:
                        label = _format_geocode_label(geo, query)
                        tier = str(geo.get("resolution_tier") or "")
                        country = str(geo.get("countryCode") or "")
                        desc = " · ".join(part for part in (tier, country) if part)
                        result = QgsLocatorResult()
                        result.filter = self
                        result.displayString = label
                        result.description = desc
                        set_locator_result_user_data(
                            result,
                            {
                                "lat": float(lat),
                                "lon": float(lon),
                                "label": label,
                                "kind": tier,
                            },
                        )
                        self.resultFetched.emit(result)
        except MailwomanError as error:
            friendly = format_user_error(error, endpoint)
            QgsMessageLog.logMessage(f"Mailwoman locator error: {friendly}", "Mailwoman", MESSAGE_LEVEL_WARNING)
            if not feedback.isCanceled():
                err_result = QgsLocatorResult()
                err_result.filter = self
                err_result.displayString = "Mailwoman: open Settings to configure server"
                err_result.description = friendly
                set_locator_result_user_data(err_result, {"action": "open_settings"})
                self.resultFetched.emit(err_result)

    def triggerResult(self, result: QgsLocatorResult) -> None:
        if self.iface is None:
            return
        data = locator_result_user_data(result)
        if not isinstance(data, dict):
            return
        if data.get("action") == "open_settings":
            show_options = getattr(self.iface, "showOptionsDialog", None)
            if callable(show_options):
                show_options(self.iface.mainWindow(), currentPage="Mailwoman")
            return

        lat = data.get("lat")
        lon = data.get("lon")
        if lat is None or lon is None:
            return

        canvas = self.iface.mapCanvas()
        if canvas is None:
            return

        point = QgsPointXY(float(lon), float(lat))
        wgs84 = QgsCoordinateReferenceSystem(WGS84)
        dest_crs = canvas.mapSettings().destinationCrs()
        if not dest_crs.isValid():
            dest_crs = QgsProject.instance().crs()
        if dest_crs.isValid() and dest_crs != wgs84:
            transform = QgsCoordinateTransform(wgs84, dest_crs, QgsProject.instance())
            point = transform.transform(point)

        # Ensure the canvas has a finite non-empty extent before zoomScale (e.g. blank project).
        if canvas.extent().isEmpty():
            delta = 0.005 if (not dest_crs.isValid() or dest_crs.isGeographic()) else 500.0
            canvas.setExtent(QgsRectangle(point.x() - delta, point.y() - delta, point.x() + delta, point.y() + delta))
        canvas.setCenter(point)
        canvas.zoomScale(_scale_for_kind(data.get("kind")))
        self._marker_state.place(canvas, point)
        canvas.refresh()

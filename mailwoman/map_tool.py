# SPDX-License-Identifier: GPL-2.0-or-later
"""Interactive map canvas tool: click any point to reverse-geocode via ``GET /v1/reverse``."""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from qgis.core import (
    QgsApplication,
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsPointXY,
    QgsProject,
    QgsTask,
)
from qgis.gui import QgsMapToolEmitPoint
from qgis.PyQt.QtGui import QColor, QCursor

from . import settings
from .client import MailwomanError
from .compat import CURSOR_CROSS, MESSAGE_LEVEL_WARNING, TASK_FLAG_CAN_CANCEL, vertex_marker_icon_cross
from .errors import format_user_error

WGS84 = "EPSG:4326"
_LOG = logging.getLogger(__name__)


def transform_point_to_wgs84(point: QgsPointXY, source_crs: QgsCoordinateReferenceSystem) -> tuple[float, float]:
    """Transform a canvas ``QgsPointXY`` from ``source_crs`` to WGS 84 ``(lat, lon)``."""
    wgs84 = QgsCoordinateReferenceSystem(WGS84)
    out = point
    if source_crs.isValid() and source_crs != wgs84:
        transform = QgsCoordinateTransform(source_crs, wgs84, QgsProject.instance())
        out = transform.transform(point)
    return float(out.y()), float(out.x())


class ReversePointTask(QgsTask):
    """Background ``QgsTask`` calling ``GET /v1/reverse`` without blocking the UI thread."""

    def __init__(
        self,
        lat: float,
        lon: float,
        *,
        endpoint_override: str | None = None,
        on_done: Callable[[float, float, dict[str, Any] | None, str | None], None] | None = None,
    ) -> None:
        super().__init__("Mailwoman: reverse geocode clicked point", TASK_FLAG_CAN_CANCEL)
        self.lat = lat
        self.lon = lon
        self.endpoint_override = endpoint_override
        self._on_done = on_done
        self.payload: dict[str, Any] | None = None
        self.error_message: str | None = None

    def run(self) -> bool:
        if self.isCanceled():
            return False
        endpoint = self.endpoint_override or settings.endpoint()
        try:
            with settings.client(self.endpoint_override, timeout_override=min(15.0, settings.timeout_s())) as client:
                client.max_retries = 1
                self.payload = client.reverse(self.lat, self.lon)
                return True
        except (ValueError, MailwomanError) as error:
            self.error_message = format_user_error(error, endpoint)
            return False
        except Exception as error:  # pragma: no cover - defensive worker guard
            self.error_message = format_user_error(error, endpoint)
            return False

    def finished(self, result: bool) -> None:
        if self._on_done is not None:
            self._on_done(self.lat, self.lon, self.payload if result else None, self.error_message)


class MailwomanReverseMapTool(QgsMapToolEmitPoint):
    """Map tool that reverse-geocodes clicked canvas locations asynchronously."""

    def __init__(
        self,
        canvas: Any,
        *,
        iface: Any = None,
        on_result: Callable[[float, float, dict[str, Any] | None, str | None], None] | None = None,
        endpoint_override: str | None = None,
    ) -> None:
        super().__init__(canvas)
        self._canvas = canvas
        self._iface = iface
        self._on_result = on_result
        self._endpoint_override = endpoint_override
        self._marker: Any = None
        self._active_task: ReversePointTask | None = None
        self.setCursor(QCursor(CURSOR_CROSS))

    def clear_marker(self) -> None:
        if self._marker is not None and self._canvas is not None:
            try:
                scene = self._canvas.scene()
                if scene is not None:
                    scene.removeItem(self._marker)
            except Exception as exc:
                _LOG.debug("Ignoring reverse map tool marker cleanup error: %s", exc)
        self._marker = None

    def _place_marker(self, point: QgsPointXY) -> None:
        self.clear_marker()
        try:
            from qgis.gui import QgsVertexMarker
        except ImportError:  # pragma: no cover
            return
        marker = QgsVertexMarker(self._canvas)
        marker.setCenter(point)
        marker.setColor(QColor("#c026d3"))
        marker.setIconSize(14)
        marker.setIconType(vertex_marker_icon_cross(QgsVertexMarker))
        marker.setPenWidth(3)
        self._marker = marker

    def deactivate(self) -> None:
        if self._active_task is not None:
            self._active_task.cancel()
        self.clear_marker()
        super().deactivate()

    def canvasReleaseEvent(self, event: Any) -> None:
        map_point = self.toMapCoordinates(event.pos())
        self.inspect_canvas_point(map_point)

    def inspect_canvas_point(self, map_point: QgsPointXY) -> ReversePointTask:
        """Transform ``map_point`` to WGS 84, place a marker, and launch ``ReversePointTask``."""
        dest_crs = self._canvas.mapSettings().destinationCrs()
        if not dest_crs.isValid():
            dest_crs = QgsProject.instance().crs()
        lat, lon = transform_point_to_wgs84(map_point, dest_crs)
        self._place_marker(map_point)

        if self._iface is not None:
            status_bar = getattr(self._iface, "statusBarIface", None)
            if callable(status_bar):
                bar = status_bar()
                if bar is not None:
                    bar.showMessage(f"Mailwoman: reverse geocoding ({lat:.6f}, {lon:.6f})…", 4000)

        def _done(res_lat: float, res_lon: float, payload: dict[str, Any] | None, err: str | None) -> None:
            self._active_task = None
            if err and self._iface is not None:
                msg_bar = getattr(self._iface, "messageBar", None)
                if callable(msg_bar):
                    bar = msg_bar()
                    if bar is not None:
                        bar.pushMessage("Mailwoman", err, level=MESSAGE_LEVEL_WARNING, duration=6)
            if self._on_result is not None:
                self._on_result(res_lat, res_lon, payload, err)

        task = ReversePointTask(
            lat,
            lon,
            endpoint_override=self._endpoint_override,
            on_done=_done,
        )
        self._active_task = task
        QgsApplication.taskManager().addTask(task)
        return task

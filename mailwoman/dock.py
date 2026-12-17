# SPDX-License-Identifier: GPL-2.0-or-later
"""Dockable Search & Inspect panel for interactive geocoding, parsing, formatting, and reverse inspection."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from typing import Any

from qgis.core import (
    QgsApplication,
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsFeature,
    QgsGeometry,
    QgsPointXY,
    QgsProject,
    QgsRectangle,
    QgsTask,
    QgsVectorLayer,
)
from qgis.gui import QgsDockWidget
from qgis.PyQt.QtGui import QColor
from qgis.PyQt.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from . import settings
from .client import GEOCODE_PROFILES, POSITION_PREFERENCES, MailwomanError
from .compat import (
    EDIT_TRIGGERS_NONE,
    HEADER_RESIZE_STRETCH,
    HEADER_RESIZE_TO_CONTENTS,
    SELECTION_BEHAVIOR_ROWS,
    TASK_FLAG_CAN_CANCEL,
    vertex_marker_icon_cross,
)
from .errors import format_health_summary, format_user_error
from .fields import to_qgs_field
from .options import HealthCheckTask
from .results import GEOCODE_FIELDS, GEOCODE_QA_FIELDS, geocode_attributes, reverse_attributes
from .server_discovery import has_geocoding_data
from .server_manager import (
    STATE_ERROR,
    STATE_EXTERNAL,
    STATE_NOT_INSTALLED,
    STATE_RUNNING,
    STATE_STARTING,
    STATE_STOPPED,
    STATE_STOPPING,
    MailwomanServerManager,
    get_shared_server_manager,
)

WGS84 = "EPSG:4326"
PINS_LAYER_NAME = "Mailwoman Pins"
_LOG = logging.getLogger(__name__)
_INSTALL_CMD = "npm install -g mailwoman"

_DOT_COLOR: dict[str, str] = {
    STATE_RUNNING: "#16a34a",
    STATE_EXTERNAL: "#16a34a",
    STATE_STARTING: "#d97706",
    STATE_STOPPING: "#d97706",
    STATE_STOPPED: "#6b7280",
    STATE_NOT_INSTALLED: "#dc2626",
    STATE_ERROR: "#dc2626",
}


def _extract_component_rows(payload: Mapping[str, Any]) -> list[tuple[str, str]]:
    """Return ordered ``(tag, value)`` pairs from a ``/v1/geocode`` or ``/v1/parse`` payload."""
    rows: list[tuple[str, str]] = []
    components = payload.get("components")
    if isinstance(components, list):
        for comp in components:
            if isinstance(comp, Mapping):
                tag = str(comp.get("tag") or "").strip()
                val = str(comp.get("value") or "").strip()
                if tag and val:
                    rows.append((tag, val))
        if rows:
            return rows
    elif isinstance(components, Mapping):
        for tag, raw in components.items():
            key = str(tag).strip()
            if not key:
                continue
            if isinstance(raw, list):
                for item in raw:
                    val = str(item).strip()
                    if val:
                        rows.append((key, val))
            elif raw is not None and str(raw).strip():
                rows.append((key, str(raw).strip()))
        if rows:
            return rows

    for key in (
        "venue",
        "unit",
        "house_number",
        "street",
        "dependent_locality",
        "locality",
        "region",
        "postcode",
        "countryCode",
    ):
        raw_val = payload.get(key)
        if raw_val is not None and str(raw_val).strip():
            rows.append(("country" if key == "countryCode" else key, str(raw_val).strip()))
    return rows


def _extract_component_dict(payload: Mapping[str, Any]) -> dict[str, str]:
    out: dict[str, str] = {}
    for tag, value in _extract_component_rows(payload):
        if tag not in out:
            out[tag] = value
    return out


def ensure_pins_layer(project: QgsProject | None = None) -> QgsVectorLayer:
    """Return (or create) the scratch WGS 84 ``Mailwoman Pins`` memory layer in the current project."""
    proj = project if project is not None else QgsProject.instance()
    for layer in proj.mapLayers().values():
        if isinstance(layer, QgsVectorLayer) and layer.name() == PINS_LAYER_NAME and layer.isValid():
            return layer

    layer = QgsVectorLayer(f"Point?crs={WGS84}", PINS_LAYER_NAME, "memory")
    provider = layer.dataProvider()
    fields = [to_qgs_field(spec) for spec in (GEOCODE_FIELDS + GEOCODE_QA_FIELDS)]
    provider.addAttributes(fields)
    layer.updateFields()
    proj.addMapLayer(layer)
    return layer


def append_geocode_pin(
    result: Mapping[str, Any],
    *,
    project: QgsProject | None = None,
) -> QgsVectorLayer | None:
    """Append one geocoded result with coordinates into the ``Mailwoman Pins`` scratch layer."""
    attrs_map = geocode_attributes(result, include_qa=True)
    lat = attrs_map.get("mw_lat")
    lon = attrs_map.get("mw_lon")
    if lat is None or lon is None:
        return None
    layer = ensure_pins_layer(project=project)
    feat = QgsFeature(layer.fields())
    values = [attrs_map.get(field.name()) for field in layer.fields()]
    feat.setAttributes(values)
    feat.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(float(lon), float(lat))))
    layer.dataProvider().addFeatures([feat])
    layer.updateExtents()
    layer.triggerRepaint()
    return layer


def append_reverse_pin(
    lat: float,
    lon: float,
    response: Mapping[str, Any] | None,
    *,
    project: QgsProject | None = None,
) -> QgsVectorLayer:
    """Append a reverse-geocoded coordinate into the ``Mailwoman Pins`` scratch layer."""
    rev = reverse_attributes(response)
    layer = ensure_pins_layer(project=project)
    feat = QgsFeature(layer.fields())
    mapped: dict[str, Any] = {
        "mw_status": "ok",
        "mw_lat": float(lat),
        "mw_lon": float(lon),
        "mw_locality": rev.get("mw_locality") or rev.get("mw_place_name"),
        "mw_region": rev.get("mw_region"),
        "mw_country": rev.get("mw_country"),
        "mw_resolution_tier": rev.get("mw_placetype") or "admin",
        "mw_epistemic_status": rev.get("mw_containment"),
        "mw_source": f"wof:{rev['mw_wof_id']}" if rev.get("mw_wof_id") else None,
    }
    feat.setAttributes([mapped.get(field.name()) for field in layer.fields()])
    feat.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(float(lon), float(lat))))
    layer.dataProvider().addFeatures([feat])
    layer.updateExtents()
    layer.triggerRepaint()
    return layer


class _SingleInspectTask(QgsTask):
    """Background task executing ``POST /v1/geocode`` or ``POST /v1/parse``."""

    def __init__(
        self,
        mode: str,
        address: str,
        *,
        endpoint_override: str | None = None,
        bias: list[dict[str, float]] | None = None,
        profile: str = "functional",
        position_preference: str = "auto",
        on_done: Callable[[str, dict[str, Any] | None, str | None], None] | None = None,
    ) -> None:
        super().__init__(f"Mailwoman: {mode} address", TASK_FLAG_CAN_CANCEL)
        self.mode = mode
        self.address = address
        self.endpoint_override = endpoint_override
        self.bias = bias
        self.profile = profile
        self.position_preference = position_preference
        self._on_done = on_done
        self.payload: dict[str, Any] | None = None
        self.error_message: str | None = None

    def run(self) -> bool:
        if self.isCanceled():
            return False
        endpoint = self.endpoint_override or settings.endpoint()
        try:
            with settings.client(self.endpoint_override, timeout_override=min(20.0, settings.timeout_s())) as client:
                client.max_retries = 1
                if self.mode == "parse":
                    self.payload = client.parse(self.address)
                else:
                    self.payload = client.geocode(
                        self.address,
                        bias=self.bias,
                        profile=self.profile,
                        position_preference=self.position_preference,
                        include_positions=True,
                    )
                return True
        except (ValueError, MailwomanError) as error:
            self.error_message = format_user_error(error, endpoint)
            return False
        except Exception as error:  # pragma: no cover - worker guard
            self.error_message = format_user_error(error, endpoint)
            return False

    def finished(self, result: bool) -> None:
        if self._on_done is not None:
            self._on_done(self.mode, self.payload if result else None, self.error_message)


class _FormatCopyTask(QgsTask):
    """Background task executing ``POST /v1/format`` for the Copy Formatted button."""

    def __init__(
        self,
        components: Mapping[str, str],
        country: str,
        *,
        endpoint_override: str | None = None,
        on_done: Callable[[dict[str, Any] | None, str | None], None] | None = None,
    ) -> None:
        super().__init__("Mailwoman: format address", TASK_FLAG_CAN_CANCEL)
        self.components = dict(components)
        self.country = country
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
                self.payload = client.format_address(self.components, self.country)
                return True
        except (ValueError, MailwomanError) as error:
            self.error_message = format_user_error(error, endpoint)
            return False
        except Exception as error:  # pragma: no cover - worker guard
            self.error_message = format_user_error(error, endpoint)
            return False

    def finished(self, result: bool) -> None:
        if self._on_done is not None:
            self._on_done(self.payload if result else None, self.error_message)


class MailwomanDockWidget(QgsDockWidget):
    """Dockable interactive panel for geocoding, parsing, formatting, and reverse-geocoding."""

    def __init__(
        self,
        iface: Any = None,
        parent: Any = None,
        *,
        on_open_settings: Callable[[], None] | None = None,
        endpoint_override: str | None = None,
        server_manager: MailwomanServerManager | None = None,
    ) -> None:
        super().__init__("Mailwoman", parent)
        self.setObjectName("MailwomanDockWidget")
        self.iface = iface
        self._on_open_settings = on_open_settings
        self._endpoint_override = endpoint_override
        self._server_manager = server_manager if server_manager is not None else get_shared_server_manager()

        self._active_tasks: list[QgsTask] = []
        self._marker: Any = None
        self._last_result: dict[str, Any] | None = None
        self._last_reverse: tuple[float, float, dict[str, Any] | None] | None = None

        container = QWidget(self)
        root = QVBoxLayout(container)
        root.setSpacing(8)

        # --- Compact Server Status Strip ---
        health_row = QHBoxLayout()
        self.health_label = QLabel(f"Server: {self._endpoint()}", container)
        self.health_label.setWordWrap(True)
        health_row.addWidget(self.health_label, 1)

        self.server_action_btn = QPushButton("Start", container)
        self.server_action_btn.clicked.connect(self._handle_server_action)
        health_row.addWidget(self.server_action_btn)

        self.settings_btn = QPushButton("Settings…", container)
        self.settings_btn.clicked.connect(self._handle_open_settings)
        health_row.addWidget(self.settings_btn)
        root.addLayout(health_row)

        # --- Contextual Inline Setup / Data Notice Banner (hidden when healthy with data) ---
        self.notice_frame = QFrame(container)
        notice_layout = QVBoxLayout(self.notice_frame)
        notice_layout.setContentsMargins(6, 6, 6, 6)
        self.notice_label = QLabel("", self.notice_frame)
        self.notice_label.setWordWrap(True)
        notice_layout.addWidget(self.notice_label)

        notice_btn_row = QHBoxLayout()
        self.install_data_btn = QPushButton("Install Candidate Data", self.notice_frame)
        self.install_data_btn.clicked.connect(self._handle_install_data)
        notice_btn_row.addWidget(self.install_data_btn)

        self.copy_install_btn = QPushButton("Copy Install Command", self.notice_frame)
        self.copy_install_btn.clicked.connect(self._copy_install_command)
        notice_btn_row.addWidget(self.copy_install_btn)
        notice_btn_row.addStretch(1)
        notice_layout.addLayout(notice_btn_row)
        self.notice_frame.hide()
        root.addWidget(self.notice_frame)

        # --- Tabs: Forward Search / Reverse Inspect ---
        self.tabs = QTabWidget(container)
        self._build_search_tab()
        self._build_reverse_tab()
        root.addWidget(self.tabs, 1)

        self.setWidget(container)

        if self._server_manager is not None and self._endpoint_override is None:
            self._server_manager.stateChanged.connect(self._on_manager_state_changed)
            self._server_manager.healthUpdated.connect(self._on_manager_health_updated)
            self._server_manager.dataPullStateChanged.connect(self._on_data_pull_changed)
            self._sync_server_strip()
        else:
            self.server_action_btn.setText("Check")

    def _endpoint(self) -> str:
        return self._endpoint_override or settings.endpoint()

    def _sync_server_strip(self) -> None:
        if self._endpoint_override is not None or settings.server_mode() != settings.SERVER_MODE_MANAGED:
            self.health_label.setText(f"Remote: {self._endpoint()}")
            self.server_action_btn.setText("Check")
            self.server_action_btn.setEnabled(True)
            self.notice_frame.hide()
            return

        mgr = self._server_manager
        if mgr is None:
            self.health_label.setText(f"Local: {self._endpoint()}")
            self.server_action_btn.setText("Check")
            self.notice_frame.hide()
            return

        state = mgr.state
        color = _DOT_COLOR.get(state, "#6b7280")
        port = settings.local_port()
        if state == STATE_RUNNING:
            self.health_label.setText(f'<span style="color:{color};">●</span> Local server (:{port})')
            self.server_action_btn.setText("Stop")
            self.server_action_btn.setEnabled(True)
        elif state == STATE_EXTERNAL:
            self.health_label.setText(f'<span style="color:{color};">●</span> Local server (:{port}, external)')
            self.server_action_btn.setText("Check")
            self.server_action_btn.setEnabled(True)
        elif state == STATE_STARTING:
            self.health_label.setText(f'<span style="color:{color};">●</span> Starting local server (:{port})…')
            self.server_action_btn.setText("Starting…")
            self.server_action_btn.setEnabled(False)
        elif state == STATE_STOPPING:
            self.health_label.setText(f'<span style="color:{color};">●</span> Stopping local server…')
            self.server_action_btn.setText("Stopping…")
            self.server_action_btn.setEnabled(False)
        elif state == STATE_NOT_INSTALLED:
            self.health_label.setText(f'<span style="color:{color};">●</span> Mailwoman CLI not found')
            self.server_action_btn.setText("Retry")
            self.server_action_btn.setEnabled(True)
        elif state == STATE_ERROR:
            self.health_label.setText(f'<span style="color:{color};">●</span> Server error (see Settings)')
            self.server_action_btn.setText("Start")
            self.server_action_btn.setEnabled(True)
        else:
            self.health_label.setText(f'<span style="color:{color};">●</span> Local server stopped')
            self.server_action_btn.setText("Start")
            self.server_action_btn.setEnabled(True)

        # Inline guidance banner
        if state == STATE_NOT_INSTALLED:
            self.notice_label.setText(
                f"Install Node.js and run <code>{_INSTALL_CMD}</code> so QGIS can manage the local server, "
                "or switch to a Remote server in Settings."
            )
            self.install_data_btn.hide()
            self.copy_install_btn.show()
            self.notice_frame.show()
        elif state in (STATE_RUNNING, STATE_EXTERNAL) and mgr.health is not None and not has_geocoding_data(mgr.health):
            self.notice_label.setText(
                "Parse & Format are ready. Download candidate gazetteer data to enable forward and reverse geocoding."
            )
            self.install_data_btn.show()
            self.install_data_btn.setEnabled(not mgr.is_pulling_data)
            self.copy_install_btn.hide()
            self.notice_frame.show()
        else:
            self.notice_frame.hide()

    def _on_manager_state_changed(self, _state: str, _message: str) -> None:
        self._sync_server_strip()

    def _on_manager_health_updated(self, _health: Any) -> None:
        self._sync_server_strip()

    def _on_data_pull_changed(self, running: bool, message: str) -> None:
        self.install_data_btn.setEnabled(not running)
        if message:
            self.notice_label.setText(message)
            self.notice_frame.show()
        if not running:
            self._sync_server_strip()

    def _handle_server_action(self) -> None:
        if self._endpoint_override is not None or settings.server_mode() != settings.SERVER_MODE_MANAGED:
            self.refresh_health()
            return
        mgr = self._server_manager
        if mgr is None:
            self.refresh_health()
            return
        if mgr.state == STATE_RUNNING:
            mgr.stop(wait_ms=1500)
        elif mgr.state == STATE_EXTERNAL:
            mgr.refresh_health()
        else:
            mgr.start()

    def _handle_install_data(self) -> None:
        if self._server_manager is not None:
            self._server_manager.pull_candidate_data()

    def _copy_install_command(self) -> None:
        clipboard = QgsApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(_INSTALL_CMD)
            self.notice_label.setText(f"Copied <code>{_INSTALL_CMD}</code>. After installing, click Retry.")

    def _build_search_tab(self) -> None:
        tab = QWidget(self.tabs)
        layout = QVBoxLayout(tab)

        self.address_edit = QLineEdit(tab)
        self.address_edit.setPlaceholderText("Enter an address (e.g. 233 S Wacker Dr, Chicago, IL 60606)")
        self.address_edit.returnPressed.connect(self.run_geocode)
        layout.addWidget(self.address_edit)

        action_row = QHBoxLayout()
        self.geocode_btn = QPushButton("Geocode", tab)
        self.geocode_btn.clicked.connect(self.run_geocode)
        action_row.addWidget(self.geocode_btn)

        self.parse_btn = QPushButton("Parse Only", tab)
        self.parse_btn.clicked.connect(self.run_parse)
        action_row.addWidget(self.parse_btn)
        action_row.addStretch(1)
        layout.addLayout(action_row)

        options_row = QHBoxLayout()
        self.bias_checkbox = QCheckBox("Bias to map center", tab)
        self.bias_checkbox.setChecked(True)
        options_row.addWidget(self.bias_checkbox)

        options_row.addWidget(QLabel("Profile:", tab))
        self.profile_combo = QComboBox(tab)
        self.profile_combo.addItems(list(GEOCODE_PROFILES))
        options_row.addWidget(self.profile_combo)

        options_row.addWidget(QLabel("Placement:", tab))
        self.position_combo = QComboBox(tab)
        self.position_combo.addItems(list(POSITION_PREFERENCES))
        options_row.addWidget(self.position_combo)
        layout.addLayout(options_row)

        self.summary_label = QLabel("Enter an address and click Geocode or Parse Only.", tab)
        self.summary_label.setWordWrap(True)
        layout.addWidget(self.summary_label)

        self.components_table = QTableWidget(0, 2, tab)
        self.components_table.setHorizontalHeaderLabels(["Component", "Value"])
        self.components_table.setEditTriggers(EDIT_TRIGGERS_NONE)
        self.components_table.setSelectionBehavior(SELECTION_BEHAVIOR_ROWS)
        header = self.components_table.horizontalHeader()
        header.setSectionResizeMode(0, HEADER_RESIZE_TO_CONTENTS)
        header.setSectionResizeMode(1, HEADER_RESIZE_STRETCH)
        layout.addWidget(self.components_table, 1)

        btn_row1 = QHBoxLayout()
        self.zoom_btn = QPushButton("Zoom & Pin", tab)
        self.zoom_btn.setEnabled(False)
        self.zoom_btn.clicked.connect(self.zoom_to_last_result)
        btn_row1.addWidget(self.zoom_btn)

        self.add_layer_btn = QPushButton("Add to Pins Layer", tab)
        self.add_layer_btn.setEnabled(False)
        self.add_layer_btn.clicked.connect(self.add_last_result_to_layer)
        btn_row1.addWidget(self.add_layer_btn)
        layout.addLayout(btn_row1)

        btn_row2 = QHBoxLayout()
        self.copy_coords_btn = QPushButton("Copy Coordinates", tab)
        self.copy_coords_btn.setEnabled(False)
        self.copy_coords_btn.clicked.connect(self.copy_last_coordinates)
        btn_row2.addWidget(self.copy_coords_btn)

        self.copy_formatted_btn = QPushButton("Copy Formatted", tab)
        self.copy_formatted_btn.setEnabled(False)
        self.copy_formatted_btn.clicked.connect(self.copy_formatted_address)
        btn_row2.addWidget(self.copy_formatted_btn)
        layout.addLayout(btn_row2)

        self.tabs.addTab(tab, "Geocode & Parse")

    def _build_reverse_tab(self) -> None:
        tab = QWidget(self.tabs)
        layout = QVBoxLayout(tab)

        coord_group = QGroupBox("Coordinate (WGS 84)", tab)
        coord_row = QHBoxLayout(coord_group)
        self.rev_coord_edit = QLineEdit(coord_group)
        self.rev_coord_edit.setPlaceholderText("lat, lon (or click the map with the Reverse tool)")
        self.rev_coord_edit.returnPressed.connect(self.run_manual_reverse)
        coord_row.addWidget(self.rev_coord_edit, 1)

        self.rev_lookup_btn = QPushButton("Inspect", coord_group)
        self.rev_lookup_btn.clicked.connect(self.run_manual_reverse)
        coord_row.addWidget(self.rev_lookup_btn)
        layout.addWidget(coord_group)

        self.reverse_status_label = QLabel(
            "Activate the crosshair pin tool on the toolbar and click the map, or enter lat, lon above.", tab
        )
        self.reverse_status_label.setWordWrap(True)
        layout.addWidget(self.reverse_status_label)

        self.reverse_table = QTableWidget(0, 4, tab)
        self.reverse_table.setHorizontalHeaderLabels(["Placetype", "Name", "Country", "WOF ID"])
        self.reverse_table.setEditTriggers(EDIT_TRIGGERS_NONE)
        self.reverse_table.setSelectionBehavior(SELECTION_BEHAVIOR_ROWS)
        rev_header = self.reverse_table.horizontalHeader()
        rev_header.setSectionResizeMode(0, HEADER_RESIZE_TO_CONTENTS)
        rev_header.setSectionResizeMode(1, HEADER_RESIZE_STRETCH)
        rev_header.setSectionResizeMode(2, HEADER_RESIZE_TO_CONTENTS)
        rev_header.setSectionResizeMode(3, HEADER_RESIZE_TO_CONTENTS)
        layout.addWidget(self.reverse_table, 1)

        rev_btn_row = QHBoxLayout()
        self.rev_add_layer_btn = QPushButton("Add Point to Pins Layer", tab)
        self.rev_add_layer_btn.setEnabled(False)
        self.rev_add_layer_btn.clicked.connect(self.add_last_reverse_to_layer)
        rev_btn_row.addWidget(self.rev_add_layer_btn)

        self.rev_copy_btn = QPushButton("Copy Summary", tab)
        self.rev_copy_btn.setEnabled(False)
        self.rev_copy_btn.clicked.connect(self.copy_reverse_summary)
        rev_btn_row.addWidget(self.rev_copy_btn)
        layout.addLayout(rev_btn_row)

        self.tabs.addTab(tab, "Reverse Inspect")

    def _track_task(self, task: QgsTask) -> QgsTask:
        self._active_tasks.append(task)
        QgsApplication.taskManager().addTask(task)
        return task

    def _release_task(self, task: QgsTask) -> None:
        if task in self._active_tasks:
            self._active_tasks.remove(task)

    def clear_marker(self) -> None:
        if self._marker is not None and self.iface is not None:
            canvas = self.iface.mapCanvas()
            if canvas is not None:
                try:
                    scene = canvas.scene()
                    if scene is not None:
                        scene.removeItem(self._marker)
                except Exception as exc:
                    _LOG.debug("Ignoring dock marker cleanup error: %s", exc)
        self._marker = None

    def cleanup(self) -> None:
        for task in list(self._active_tasks):
            task.cancel()
        self._active_tasks.clear()
        self.clear_marker()

    def _handle_open_settings(self) -> None:
        if self._on_open_settings is not None:
            self._on_open_settings()

    def refresh_health(self) -> HealthCheckTask:
        endpoint = self._endpoint()
        self.server_action_btn.setEnabled(False)
        self.health_label.setText(f"Checking {endpoint}…")

        task_holder: list[HealthCheckTask] = []

        def _on_done(ok: bool, health: dict[str, Any] | None, err: str | None) -> None:
            if task_holder:
                self._release_task(task_holder[0])
            self.server_action_btn.setEnabled(True)
            if ok:
                self.health_label.setText(format_health_summary(endpoint, health))
            else:
                self.health_label.setText(format_user_error(err or "Connection failed", endpoint))

        task = HealthCheckTask(endpoint, timeout_s=min(10.0, settings.timeout_s()), on_done=_on_done)
        task_holder.append(task)
        self._track_task(task)
        return task

    def _canvas_center_wgs84(self) -> list[dict[str, float]] | None:
        if not self.bias_checkbox.isChecked() or self.iface is None:
            return None
        canvas = self.iface.mapCanvas()
        if canvas is None:
            return None
        try:
            extent = canvas.extent()
            if extent.isEmpty():
                return None
            center = extent.center()
            src_crs = canvas.mapSettings().destinationCrs()
            wgs84 = QgsCoordinateReferenceSystem(WGS84)
            if src_crs.isValid() and src_crs != wgs84:
                center = QgsCoordinateTransform(src_crs, wgs84, QgsProject.instance()).transform(center)
            lat, lon = float(center.y()), float(center.x())
            if -90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0:
                return [{"lat": lat, "lon": lon}]
        except Exception as exc:
            _LOG.debug("Skipping canvas bias calculation: %s", exc)
        return None

    def run_geocode(self) -> _SingleInspectTask | None:
        return self._run_inspect("geocode")

    def run_parse(self) -> _SingleInspectTask | None:
        return self._run_inspect("parse")

    def _run_inspect(self, mode: str) -> _SingleInspectTask | None:
        address = self.address_edit.text().strip()
        if not address:
            self.summary_label.setText("Enter an address first.")
            return None

        self.geocode_btn.setEnabled(False)
        self.parse_btn.setEnabled(False)
        self.summary_label.setText(f"Running {mode}…")

        task_holder: list[_SingleInspectTask] = []

        def _done(res_mode: str, payload: dict[str, Any] | None, err: str | None) -> None:
            if task_holder:
                self._release_task(task_holder[0])
            self.geocode_btn.setEnabled(True)
            self.parse_btn.setEnabled(True)
            self._apply_inspect_result(res_mode, payload, err)

        task = _SingleInspectTask(
            mode,
            address,
            endpoint_override=self._endpoint_override,
            bias=self._canvas_center_wgs84() if mode == "geocode" else None,
            profile=self.profile_combo.currentText(),
            position_preference=self.position_combo.currentText(),
            on_done=_done,
        )
        task_holder.append(task)
        self._track_task(task)
        return task

    def _apply_inspect_result(self, mode: str, payload: dict[str, Any] | None, err: str | None) -> None:
        if err is not None or payload is None:
            self._last_result = None
            self.components_table.setRowCount(0)
            self.zoom_btn.setEnabled(False)
            self.add_layer_btn.setEnabled(False)
            self.copy_coords_btn.setEnabled(False)
            self.copy_formatted_btn.setEnabled(False)
            self.summary_label.setText(err or "No result")
            return

        self._last_result = payload
        rows = _extract_component_rows(payload)
        self.components_table.setRowCount(len(rows))
        for idx, (tag, value) in enumerate(rows):
            self.components_table.setItem(idx, 0, QTableWidgetItem(tag))
            self.components_table.setItem(idx, 1, QTableWidgetItem(value))

        has_components = bool(rows)
        self.copy_formatted_btn.setEnabled(has_components)

        if mode == "parse":
            self.zoom_btn.setEnabled(False)
            self.add_layer_btn.setEnabled(False)
            self.copy_coords_btn.setEnabled(False)
            self.summary_label.setText(f"Parsed {len(rows)} component(s).")
            return

        attrs = geocode_attributes(payload, include_qa=True)
        lat = attrs.get("mw_lat")
        lon = attrs.get("mw_lon")
        has_coord = lat is not None and lon is not None
        self.zoom_btn.setEnabled(has_coord)
        self.add_layer_btn.setEnabled(has_coord)
        self.copy_coords_btn.setEnabled(has_coord)

        if has_coord:
            meta: list[str] = [f"{lat:.6f}, {lon:.6f}"]
            if attrs.get("mw_resolution_tier"):
                meta.append(str(attrs["mw_resolution_tier"]))
            if attrs.get("mw_epistemic_status"):
                meta.append(str(attrs["mw_epistemic_status"]))
            if attrs.get("mw_placement"):
                meta.append(f"placement: {attrs['mw_placement']}")
            if attrs.get("mw_source"):
                meta.append(f"source: {attrs['mw_source']}")
            summary = " · ".join(meta)
            if attrs.get("mw_credit"):
                summary += f"\nAttribution: {attrs['mw_credit']}"
            self.summary_label.setText(summary)
        else:
            self.summary_label.setText("No coordinate matched for this address.")

    def zoom_to_last_result(self) -> None:
        if self._last_result is None or self.iface is None:
            return
        lat = self._last_result.get("lat")
        lon = self._last_result.get("lon")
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
            point = QgsCoordinateTransform(wgs84, dest_crs, QgsProject.instance()).transform(point)
        if canvas.extent().isEmpty():
            delta = 0.005 if (not dest_crs.isValid() or dest_crs.isGeographic()) else 500.0
            canvas.setExtent(QgsRectangle(point.x() - delta, point.y() - delta, point.x() + delta, point.y() + delta))
        canvas.setCenter(point)
        canvas.zoomScale(2_500.0)
        self.clear_marker()
        try:
            from qgis.gui import QgsVertexMarker

            marker = QgsVertexMarker(canvas)
            marker.setCenter(point)
            marker.setColor(QColor("#1d4ed8"))
            marker.setIconSize(14)
            marker.setIconType(vertex_marker_icon_cross(QgsVertexMarker))
            marker.setPenWidth(3)
            self._marker = marker
        except ImportError:  # pragma: no cover
            _LOG.debug("QgsVertexMarker unavailable in headless mode")
        canvas.refresh()

    def add_last_result_to_layer(self) -> QgsVectorLayer | None:
        if self._last_result is None:
            return None
        layer = append_geocode_pin(self._last_result)
        if layer is not None:
            self.summary_label.setText(f"Added point to '{layer.name()}' ({layer.featureCount()} features).")
        return layer

    def copy_last_coordinates(self) -> None:
        if self._last_result is None:
            return
        lat = self._last_result.get("lat")
        lon = self._last_result.get("lon")
        if lat is None or lon is None:
            return
        clipboard = QgsApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(f"{float(lat):.6f}, {float(lon):.6f}")
            self.summary_label.setText(f"Copied coordinates: {float(lat):.6f}, {float(lon):.6f}")

    def copy_formatted_address(self) -> _FormatCopyTask | None:
        if self._last_result is None:
            return None
        components = _extract_component_dict(self._last_result)
        country = str(self._last_result.get("countryCode") or components.get("country") or "US").strip().upper()
        if len(country) != 2:
            country = "US"

        self.copy_formatted_btn.setEnabled(False)
        task_holder: list[_FormatCopyTask] = []

        def _done(payload: dict[str, Any] | None, err: str | None) -> None:
            if task_holder:
                self._release_task(task_holder[0])
            self.copy_formatted_btn.setEnabled(True)
            if err is not None or payload is None:
                self.summary_label.setText(err or "Format failed.")
                return
            formatted = str(payload.get("formatted") or "").strip()
            clipboard = QgsApplication.clipboard()
            if clipboard is not None and formatted:
                clipboard.setText(formatted)
            self.summary_label.setText(f"Copied formatted address: {formatted.replace(chr(10), ' / ')}")

        task = _FormatCopyTask(components, country, endpoint_override=self._endpoint_override, on_done=_done)
        task_holder.append(task)
        self._track_task(task)
        return task

    # --- Reverse tab ---

    def run_manual_reverse(self) -> QgsTask | None:
        from .map_tool import ReversePointTask

        raw = self.rev_coord_edit.text().strip()
        parts = [p.strip() for p in raw.replace(";", ",").split(",") if p.strip()]
        if len(parts) != 2:
            self.reverse_status_label.setText("Enter coordinates as 'lat, lon' (for example: 40.7128, -74.0060).")
            return None
        try:
            lat = float(parts[0])
            lon = float(parts[1])
        except ValueError:
            self.reverse_status_label.setText("Coordinates must be numeric decimal degrees.")
            return None
        if not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
            self.reverse_status_label.setText("Latitude must be in [-90, 90] and longitude in [-180, 180].")
            return None

        self.rev_lookup_btn.setEnabled(False)
        self.reverse_status_label.setText(f"Inspecting ({lat:.6f}, {lon:.6f})…")
        task_holder: list[ReversePointTask] = []

        def _done(res_lat: float, res_lon: float, payload: dict[str, Any] | None, err: str | None) -> None:
            if task_holder:
                self._release_task(task_holder[0])
            self.rev_lookup_btn.setEnabled(True)
            self.show_reverse_result(res_lat, res_lon, payload, err)

        task = ReversePointTask(lat, lon, endpoint_override=self._endpoint_override, on_done=_done)
        task_holder.append(task)
        self._track_task(task)
        return task

    def show_reverse_result(
        self,
        lat: float,
        lon: float,
        payload: dict[str, Any] | None,
        error: str | None = None,
    ) -> None:
        """Display reverse-geocoding hierarchy in the Reverse Inspect tab."""
        self.tabs.setCurrentIndex(1)
        self.rev_coord_edit.setText(f"{lat:.6f}, {lon:.6f}")

        if error is not None or payload is None:
            self._last_reverse = None
            self.reverse_table.setRowCount(0)
            self.rev_add_layer_btn.setEnabled(False)
            self.rev_copy_btn.setEnabled(False)
            self.reverse_status_label.setText(error or "No reverse-geocoding result.")
            return

        self._last_reverse = (lat, lon, payload)
        containment = str(payload.get("containment") or "unknown")
        hierarchy = payload.get("hierarchy")
        entries = [e for e in hierarchy if isinstance(e, Mapping)] if isinstance(hierarchy, list) else []

        self.reverse_table.setRowCount(len(entries))
        for idx, entry in enumerate(entries):
            self.reverse_table.setItem(idx, 0, QTableWidgetItem(str(entry.get("placetype") or "")))
            self.reverse_table.setItem(idx, 1, QTableWidgetItem(str(entry.get("name") or "")))
            self.reverse_table.setItem(idx, 2, QTableWidgetItem(str(entry.get("country") or "")))
            self.reverse_table.setItem(idx, 3, QTableWidgetItem(str(entry.get("id") or "")))

        rev = reverse_attributes(payload)
        headline = rev.get("mw_place_name") or "No containing place"
        self.reverse_status_label.setText(f"{headline} ({containment} containment · {len(entries)} levels)")
        self.rev_add_layer_btn.setEnabled(True)
        self.rev_copy_btn.setEnabled(True)

    def add_last_reverse_to_layer(self) -> QgsVectorLayer | None:
        if self._last_reverse is None:
            return None
        lat, lon, payload = self._last_reverse
        layer = append_reverse_pin(lat, lon, payload)
        self.reverse_status_label.setText(f"Added reverse point to '{layer.name()}' ({layer.featureCount()} features).")
        return layer

    def copy_reverse_summary(self) -> None:
        if self._last_reverse is None:
            return
        lat, lon, payload = self._last_reverse
        rev = reverse_attributes(payload)
        parts = [
            p
            for p in (rev.get("mw_place_name"), rev.get("mw_locality"), rev.get("mw_region"), rev.get("mw_country"))
            if p
        ]
        deduped: list[str] = []
        for part in parts:
            if part not in deduped:
                deduped.append(part)
        summary = f"{', '.join(deduped)} ({lat:.6f}, {lon:.6f})" if deduped else f"{lat:.6f}, {lon:.6f}"
        clipboard = QgsApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(summary)
            self.reverse_status_label.setText(f"Copied: {summary}")

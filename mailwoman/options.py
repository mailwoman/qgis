# SPDX-License-Identifier: GPL-2.0-or-later
"""Unified QGIS Settings -> Options -> Mailwoman panel (Managed Local & Remote modes)."""

from __future__ import annotations

import logging
import os
from collections.abc import Callable
from typing import Any

from qgis.core import QgsApplication, QgsTask
from qgis.gui import QgsOptionsPageWidget, QgsOptionsWidgetFactory
from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import (
    QCheckBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

try:
    from qgis.gui import QgsAuthConfigSelect
except ImportError:  # pragma: no cover - optional when built without auth GUI widgets
    QgsAuthConfigSelect = None

try:
    from qgis.gui import QgsCollapsibleGroupBox
except ImportError:  # pragma: no cover - fallback for minimal PyQGIS builds
    QgsCollapsibleGroupBox = None

from . import settings
from .client import DEFAULT_ENDPOINT, MAX_BATCH_SIZE, MailwomanError, clear_capability_cache
from .compat import ECHO_MODE_NORMAL, ECHO_MODE_PASSWORD, TASK_FLAG_CAN_CANCEL, TEXT_INTERACTION_LINKS
from .errors import DOCS_QGIS_URL, format_health_summary, format_user_error
from .server_discovery import detect_mailwoman_runtime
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

_ICON_PATH = os.path.join(os.path.dirname(__file__), "icon.svg")
_LOG = logging.getLogger(__name__)

_DOT_COLOR: dict[str, str] = {
    STATE_RUNNING: "#16a34a",
    STATE_EXTERNAL: "#16a34a",
    STATE_STARTING: "#d97706",
    STATE_STOPPING: "#d97706",
    STATE_STOPPED: "#6b7280",
    STATE_NOT_INSTALLED: "#dc2626",
    STATE_ERROR: "#dc2626",
}


class HealthCheckTask(QgsTask):
    """Background ``QgsTask`` that tests ``GET /health`` without blocking the QGIS UI thread."""

    def __init__(
        self,
        endpoint: str,
        *,
        auth_cfg: str = "",
        bearer_token: str = "",
        timeout_s: float = 10.0,
        on_done: Callable[[bool, dict[str, Any] | None, str | None], None] | None = None,
    ) -> None:
        super().__init__("Mailwoman: test server connection", TASK_FLAG_CAN_CANCEL)
        self.endpoint = endpoint
        self.auth_cfg = auth_cfg
        self.bearer_token = bearer_token
        self.timeout_s = timeout_s
        self._on_done = on_done
        self.health_data: dict[str, Any] | None = None
        self.error_message: str | None = None

    def run(self) -> bool:
        if self.isCanceled():
            return False
        try:
            with settings.client(
                self.endpoint,
                auth_cfg_override=self.auth_cfg,
                token_override=self.bearer_token,
                timeout_override=self.timeout_s,
            ) as client:
                client.max_retries = 0
                self.health_data = client.health()
                return True
        except (ValueError, MailwomanError) as error:
            self.error_message = format_user_error(error, self.endpoint)
            return False
        except Exception as error:  # pragma: no cover - defensive guard for worker thread
            self.error_message = format_user_error(error, self.endpoint)
            return False

    def finished(self, result: bool) -> None:
        if self._on_done is not None:
            self._on_done(bool(result), self.health_data, self.error_message)


class MailwomanOptionsPage(QgsOptionsPageWidget):
    """Unified Settings page mounted at Settings -> Options -> Mailwoman."""

    def __init__(
        self,
        parent: Any = None,
        *,
        server_manager: MailwomanServerManager | None = None,
    ) -> None:
        super().__init__(parent)
        self._server_manager = server_manager if server_manager is not None else get_shared_server_manager()
        self._active_task: HealthCheckTask | None = None

        root = QVBoxLayout(self)
        root.setSpacing(10)

        # --- Connection Mode Switcher ---
        mode_group = QGroupBox("Server Mode", self)
        mode_layout = QVBoxLayout(mode_group)

        self.managed_radio = QRadioButton("Local server (managed automatically by QGIS)", mode_group)
        self.remote_radio = QRadioButton("Remote or externally managed server", mode_group)
        mode_layout.addWidget(self.managed_radio)
        mode_layout.addWidget(self.remote_radio)
        root.addWidget(mode_group)

        # --- Stacked Mode Pages ---
        self.mode_stack = QStackedWidget(self)
        self._build_managed_page()
        self._build_remote_page()
        root.addWidget(self.mode_stack)

        self.managed_radio.toggled.connect(self._on_mode_toggled)
        is_managed = settings.server_mode() == settings.SERVER_MODE_MANAGED
        self.managed_radio.setChecked(is_managed)
        self.remote_radio.setChecked(not is_managed)
        self.mode_stack.setCurrentIndex(0 if is_managed else 1)

        # --- Advanced Batching & Concurrency (collapsed by default) ---
        if QgsCollapsibleGroupBox is not None:
            perf_group: QGroupBox = QgsCollapsibleGroupBox("Advanced: Batching & Concurrency", self)
            perf_group.setCollapsed(True)
        else:
            perf_group = QGroupBox("Advanced: Batching & Concurrency", self)
        perf_layout = QFormLayout(perf_group)

        self.batch_size_spin = QSpinBox(perf_group)
        self.batch_size_spin.setRange(1, MAX_BATCH_SIZE)
        self.batch_size_spin.setValue(settings.batch_size())
        perf_layout.addRow("Batch size (rows/request):", self.batch_size_spin)

        self.concurrency_spin = QSpinBox(perf_group)
        self.concurrency_spin.setRange(1, settings.MAX_CONCURRENCY)
        self.concurrency_spin.setValue(settings.concurrency())
        perf_layout.addRow("Concurrent workers:", self.concurrency_spin)

        self.timeout_spin = QDoubleSpinBox(perf_group)
        self.timeout_spin.setRange(1.0, 300.0)
        self.timeout_spin.setDecimals(1)
        self.timeout_spin.setSuffix(" s")
        self.timeout_spin.setValue(settings.timeout_s())
        perf_layout.addRow("Request timeout:", self.timeout_spin)

        root.addWidget(perf_group)

        docs_link = QLabel(
            f'Need help setting up Mailwoman or installing data packs? <a href="{DOCS_QGIS_URL}">Read the QGIS guide</a>',
            self,
        )
        docs_link.setOpenExternalLinks(True)
        docs_link.setTextInteractionFlags(TEXT_INTERACTION_LINKS)
        root.addWidget(docs_link)
        root.addStretch(1)

        # Hook live server manager updates if present.
        if self._server_manager is not None:
            self._server_manager.stateChanged.connect(self._on_manager_state_changed)
            self._server_manager.logUpdated.connect(self._on_manager_log_updated)
            self._server_manager.dataPullStateChanged.connect(self._on_data_pull_state_changed)
            self._sync_manager_ui(self._server_manager.state, self._server_manager.status_message)
            existing_log = self._server_manager.log_text()
            if existing_log:
                self.server_log_edit.setPlainText(existing_log)
        else:
            self._refresh_detected_runtime()

    def _build_managed_page(self) -> None:
        page = QWidget(self.mode_stack)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)

        group = QGroupBox("Local Mailwoman Server", page)
        group_layout = QVBoxLayout(group)

        # Live status strip
        status_row = QHBoxLayout()
        self.managed_status_label = QLabel("Checking local Mailwoman server…", group)
        self.managed_status_label.setWordWrap(True)
        status_row.addWidget(self.managed_status_label, 1)

        self.start_stop_btn = QPushButton("Start", group)
        self.start_stop_btn.clicked.connect(self._toggle_managed_server)
        status_row.addWidget(self.start_stop_btn)

        self.restart_btn = QPushButton("Restart", group)
        self.restart_btn.clicked.connect(self._restart_managed_server)
        status_row.addWidget(self.restart_btn)
        group_layout.addLayout(status_row)

        form = QFormLayout()

        self.port_spin = QSpinBox(group)
        self.port_spin.setRange(1024, 65535)
        self.port_spin.setValue(settings.local_port())
        form.addRow("Local port:", self.port_spin)

        self.autostart_checkbox = QCheckBox("Start local server automatically when QGIS opens", group)
        self.autostart_checkbox.setChecked(settings.auto_start_server())
        form.addRow("Startup:", self.autostart_checkbox)

        # CLI executable detection + override
        cli_row = QHBoxLayout()
        self.executable_edit = QLineEdit(settings.executable_path(), group)
        self.executable_edit.setPlaceholderText("Auto-detect (mailwoman or npx)")
        self.executable_edit.textChanged.connect(self._refresh_detected_runtime)
        cli_row.addWidget(self.executable_edit, 1)

        browse_cli_btn = QPushButton("Browse…", group)
        browse_cli_btn.clicked.connect(self._browse_executable)
        cli_row.addWidget(browse_cli_btn)
        form.addRow("CLI executable:", cli_row)

        self.detected_cli_label = QLabel("", group)
        self.detected_cli_label.setWordWrap(True)
        form.addRow("", self.detected_cli_label)

        # Optional MAILWOMAN_DATA_ROOT folder
        data_row = QHBoxLayout()
        self.data_root_edit = QLineEdit(settings.data_root(), group)
        self.data_root_edit.setPlaceholderText("Default Mailwoman data directory")
        data_row.addWidget(self.data_root_edit, 1)

        browse_data_btn = QPushButton("Browse…", group)
        browse_data_btn.clicked.connect(self._browse_data_root)
        data_row.addWidget(browse_data_btn)
        form.addRow("Data folder:", data_row)

        group_layout.addLayout(form)

        # Actions row: Pull candidate data + toggle log
        tools_row = QHBoxLayout()
        self.pull_data_btn = QPushButton("Install Candidate Data", group)
        self.pull_data_btn.setToolTip("Downloads the candidate gazetteer so forward and reverse geocoding work locally")
        self.pull_data_btn.clicked.connect(self._pull_candidate_data)
        tools_row.addWidget(self.pull_data_btn)

        self.toggle_log_btn = QPushButton("Show Server Log", group)
        self.toggle_log_btn.setCheckable(True)
        self.toggle_log_btn.toggled.connect(self._toggle_server_log)
        tools_row.addWidget(self.toggle_log_btn)
        tools_row.addStretch(1)
        group_layout.addLayout(tools_row)

        self.data_pull_status_label = QLabel("", group)
        self.data_pull_status_label.setWordWrap(True)
        self.data_pull_status_label.hide()
        group_layout.addWidget(self.data_pull_status_label)

        self.server_log_edit = QPlainTextEdit(group)
        self.server_log_edit.setReadOnly(True)
        self.server_log_edit.setFixedHeight(130)
        self.server_log_edit.setPlaceholderText("Server startup and runtime output will appear here.")
        self.server_log_edit.hide()
        group_layout.addWidget(self.server_log_edit)

        layout.addWidget(group)
        self.mode_stack.addWidget(page)
        self._refresh_detected_runtime()

    def _build_remote_page(self) -> None:
        page = QWidget(self.mode_stack)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)

        group = QGroupBox("Remote or Existing Server", page)
        form = QFormLayout(group)

        self.endpoint_edit = QLineEdit(settings.remote_endpoint(), group)
        self.endpoint_edit.setEchoMode(ECHO_MODE_NORMAL)
        self.endpoint_edit.setPlaceholderText(DEFAULT_ENDPOINT)
        form.addRow("Server URL:", self.endpoint_edit)

        self.auth_select: Any = None
        if QgsAuthConfigSelect is not None:
            try:
                self.auth_select = QgsAuthConfigSelect(group)
                saved_cfg = settings.auth_config_id()
                if saved_cfg:
                    self.auth_select.setConfigId(saved_cfg)
                form.addRow("QGIS Authentication:", self.auth_select)
            except Exception as exc:
                _LOG.debug("Skipping QgsAuthConfigSelect initialization: %s", exc)
                self.auth_select = None

        self.token_edit = QLineEdit(settings.bearer_token(), group)
        self.token_edit.setEchoMode(ECHO_MODE_PASSWORD)
        self.token_edit.setPlaceholderText("Optional Bearer token (used when no QGIS Auth Config is selected)")
        form.addRow("Bearer Token:", self.token_edit)

        test_row = QHBoxLayout()
        self.test_btn = QPushButton("Test Connection", group)
        self.test_btn.clicked.connect(self.start_connection_test)
        test_row.addWidget(self.test_btn)

        self.status_label = QLabel("", group)
        self.status_label.setWordWrap(True)
        test_row.addWidget(self.status_label, 1)
        form.addRow("", test_row)

        layout.addWidget(group)
        self.mode_stack.addWidget(page)

    def _on_mode_toggled(self, managed_checked: bool) -> None:
        self.mode_stack.setCurrentIndex(0 if managed_checked else 1)

    def _refresh_detected_runtime(self) -> None:
        runtime = detect_mailwoman_runtime(self.executable_edit.text().strip())
        if runtime is not None:
            self.detected_cli_label.setText(f"Detected: <code>{runtime.display}</code>")
        else:
            self.detected_cli_label.setText(
                "Not detected automatically. Install Node.js and run <code>npm install -g mailwoman</code>, "
                "or select a binary with Browse…"
            )

    def _browse_executable(self) -> None:
        chosen, _ = QFileDialog.getOpenFileName(self, "Select mailwoman or npx executable")
        if chosen:
            self.executable_edit.setText(chosen)

    def _browse_data_root(self) -> None:
        chosen = QFileDialog.getExistingDirectory(self, "Select Mailwoman data directory")
        if chosen:
            self.data_root_edit.setText(chosen)

    def _toggle_server_log(self, checked: bool) -> None:
        self.server_log_edit.setVisible(checked)
        self.toggle_log_btn.setText("Hide Server Log" if checked else "Show Server Log")

    def _sync_manager_ui(self, state: str, message: str) -> None:
        color = _DOT_COLOR.get(state, "#6b7280")
        self.managed_status_label.setText(f'<span style="color:{color};">●</span> {message}')
        is_running = state == STATE_RUNNING
        is_external = state == STATE_EXTERNAL
        is_busy = state in (STATE_STARTING, STATE_STOPPING)
        if is_running:
            self.start_stop_btn.setText("Stop")
            self.start_stop_btn.setEnabled(True)
            self.restart_btn.setEnabled(True)
        elif is_external:
            self.start_stop_btn.setText("Refresh")
            self.start_stop_btn.setEnabled(True)
            self.restart_btn.setEnabled(False)
        else:
            self.start_stop_btn.setText("Start")
            self.start_stop_btn.setEnabled(not is_busy)
            self.restart_btn.setEnabled(False)

    def _on_manager_state_changed(self, state: str, message: str) -> None:
        self._sync_manager_ui(state, message)

    def _on_manager_log_updated(self, chunk: str) -> None:
        self.server_log_edit.appendPlainText(chunk)

    def _on_data_pull_state_changed(self, running: bool, message: str) -> None:
        self.pull_data_btn.setEnabled(not running)
        self.data_pull_status_label.setText(message)
        self.data_pull_status_label.setVisible(bool(message))

    def _persist_local_fields(self) -> None:
        settings.set_server_mode(settings.SERVER_MODE_MANAGED)
        settings.set_local_port(self.port_spin.value())
        settings.set_auto_start_server(self.autostart_checkbox.isChecked())
        settings.set_executable_path(self.executable_edit.text().strip())
        settings.set_data_root(self.data_root_edit.text().strip())

    def _toggle_managed_server(self) -> None:
        if self._server_manager is None:
            return
        self._persist_local_fields()
        if self._server_manager.state == STATE_RUNNING:
            self._server_manager.stop(wait_ms=1500)
        elif self._server_manager.state == STATE_EXTERNAL:
            self._server_manager.refresh_health()
        else:
            self._server_manager.start()

    def _restart_managed_server(self) -> None:
        if self._server_manager is None:
            return
        self._persist_local_fields()
        self._server_manager.start(force_restart=True)

    def _pull_candidate_data(self) -> None:
        if self._server_manager is None:
            return
        self._persist_local_fields()
        self._server_manager.pull_candidate_data()

    def current_auth_config_id(self) -> str:
        if self.auth_select is not None:
            try:
                return str(self.auth_select.configId() or "").strip()
            except Exception as exc:
                _LOG.debug("Could not read QgsAuthConfigSelect configId: %s", exc)
                return ""
        return ""

    def start_connection_test(self) -> HealthCheckTask:
        """Start an asynchronous ``HealthCheckTask`` via ``QgsApplication.taskManager()``."""
        endpoint = self.endpoint_edit.text().strip()
        if not endpoint:
            self.status_label.setText("Enter a Mailwoman server URL first.")
            return HealthCheckTask(DEFAULT_ENDPOINT)

        self.test_btn.setEnabled(False)
        self.status_label.setText(f"Testing connection to {endpoint}…")

        def _on_done(ok: bool, health: dict[str, Any] | None, error: str | None) -> None:
            self._active_task = None
            self.test_btn.setEnabled(True)
            if ok:
                self.status_label.setText(format_health_summary(endpoint, health))
            else:
                self.status_label.setText(error or "Connection failed.")

        task = HealthCheckTask(
            endpoint,
            auth_cfg=self.current_auth_config_id(),
            bearer_token=self.token_edit.text().strip(),
            timeout_s=min(15.0, float(self.timeout_spin.value())),
            on_done=_on_done,
        )
        self._active_task = task
        QgsApplication.taskManager().addTask(task)
        return task

    def apply(self) -> None:
        """Persist widget values to ``QgsSettings`` when the user clicks OK or Apply."""
        prev_mode = settings.server_mode()
        prev_port = settings.local_port()
        prev_exe = settings.executable_path()
        prev_data = settings.data_root()

        new_mode = settings.SERVER_MODE_MANAGED if self.managed_radio.isChecked() else settings.SERVER_MODE_REMOTE
        new_port = self.port_spin.value()
        new_exe = self.executable_edit.text().strip()
        new_data = self.data_root_edit.text().strip()

        settings.set_server_mode(new_mode)
        settings.set_local_port(new_port)
        settings.set_auto_start_server(self.autostart_checkbox.isChecked())
        settings.set_executable_path(new_exe)
        settings.set_data_root(new_data)

        url = self.endpoint_edit.text().strip()
        if url:
            settings.set_endpoint(url)
        clear_capability_cache()

        settings.set_auth_config_id(self.current_auth_config_id())
        settings.set_bearer_token(self.token_edit.text().strip())
        settings.set_batch_size(self.batch_size_spin.value())
        settings.set_concurrency(self.concurrency_spin.value())
        settings.set_timeout_s(self.timeout_spin.value())

        if self._server_manager is not None:
            if new_mode == settings.SERVER_MODE_REMOTE:
                if self._server_manager.is_managed_running():
                    self._server_manager.stop(wait_ms=1500)
            else:
                config_changed = prev_port != new_port or prev_exe != new_exe or prev_data != new_data
                if self._server_manager.is_managed_running() and config_changed:
                    self._server_manager.start(force_restart=True)
                elif prev_mode != settings.SERVER_MODE_MANAGED and self.autostart_checkbox.isChecked():
                    self._server_manager.start()


class MailwomanOptionsFactory(QgsOptionsWidgetFactory):
    """Factory registering ``MailwomanOptionsPage`` in QGIS Settings -> Options."""

    def __init__(self, server_manager: MailwomanServerManager | None = None) -> None:
        super().__init__("Mailwoman", QIcon(_ICON_PATH))
        self._server_manager = server_manager

    def icon(self) -> QIcon:
        return QIcon(_ICON_PATH)

    def createWidget(self, parent: Any) -> MailwomanOptionsPage:
        return MailwomanOptionsPage(parent, server_manager=self._server_manager)


__all__ = [
    "HealthCheckTask",
    "MailwomanOptionsFactory",
    "MailwomanOptionsPage",
    "format_health_summary",
]

# SPDX-License-Identifier: GPL-2.0-or-later
"""QGIS Settings -> Options -> Mailwoman panel with async ``QgsTask`` health check."""

from __future__ import annotations

import os
from collections.abc import Callable
from typing import Any

from qgis.core import QgsApplication, QgsTask
from qgis.gui import QgsOptionsPageWidget, QgsOptionsWidgetFactory
from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import (
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
)

try:
    from qgis.gui import QgsAuthConfigSelect
except ImportError:  # pragma: no cover - optional when built without auth GUI widgets
    QgsAuthConfigSelect = None

from . import settings
from .client import DEFAULT_ENDPOINT, HOSTED_DEMO_ENDPOINT, MAX_BATCH_SIZE, MailwomanError
from .compat import ECHO_MODE_NORMAL, ECHO_MODE_PASSWORD, TASK_FLAG_CAN_CANCEL

_ICON_PATH = os.path.join(os.path.dirname(__file__), "icon.svg")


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
            self.error_message = str(error)
            return False
        except Exception as error:  # pragma: no cover - defensive guard for worker thread
            self.error_message = str(error)
            return False

    def finished(self, result: bool) -> None:
        if self._on_done is not None:
            self._on_done(bool(result), self.health_data, self.error_message)


def format_health_summary(endpoint: str, health: dict[str, Any] | None) -> str:
    """Format a concise human-readable connection status message from ``/health``."""
    data = health or {}
    model_raw = data.get("model")
    model: dict[str, Any] = model_raw if isinstance(model_raw, dict) else {}
    parts = [f"Connected to {endpoint}"]
    if model.get("name") or model.get("version"):
        parts.append(f"model: {model.get('name', '')} {model.get('version', '')}".strip())
    elif data.get("modelVersion"):
        parts.append(f"model: {data['modelVersion']}")
    elif data.get("status"):
        parts.append(f"status: {data['status']}")
    elif data.get("backend"):
        parts.append(f"backend: {data['backend']}")
    return " — ".join(parts)


class MailwomanOptionsPage(QgsOptionsPageWidget):
    """Settings page mounted at Settings -> Options -> Mailwoman."""

    def __init__(self, parent: Any = None) -> None:
        super().__init__(parent)
        self._active_task: HealthCheckTask | None = None

        root = QVBoxLayout(self)

        # --- Server group ---
        server_group = QGroupBox("Server Connection", self)
        server_layout = QFormLayout(server_group)

        self.endpoint_edit = QLineEdit(settings.endpoint(), server_group)
        self.endpoint_edit.setEchoMode(ECHO_MODE_NORMAL)
        self.endpoint_edit.setPlaceholderText(DEFAULT_ENDPOINT)
        server_layout.addRow("Base URL:", self.endpoint_edit)

        preset_row = QHBoxLayout()
        self.hosted_demo_btn = QPushButton("Use Hosted Demo (api.mailwoman.post)", server_group)
        self.hosted_demo_btn.clicked.connect(self._apply_hosted_demo)
        preset_row.addWidget(self.hosted_demo_btn)

        self.local_btn = QPushButton("Use Local (127.0.0.1:7788)", server_group)
        self.local_btn.clicked.connect(self._apply_local_default)
        preset_row.addWidget(self.local_btn)
        preset_row.addStretch(1)
        server_layout.addRow("Presets:", preset_row)

        # QgsAuthConfigSelect when available, plus Bearer token fallback.
        self.auth_select: Any = None
        if QgsAuthConfigSelect is not None:
            try:
                self.auth_select = QgsAuthConfigSelect(server_group)
                saved_cfg = settings.auth_config_id()
                if saved_cfg:
                    self.auth_select.setConfigId(saved_cfg)
                server_layout.addRow("QGIS Authentication:", self.auth_select)
            except Exception:
                self.auth_select = None

        self.token_edit = QLineEdit(settings.bearer_token(), server_group)
        self.token_edit.setEchoMode(ECHO_MODE_PASSWORD)
        self.token_edit.setPlaceholderText("Optional Bearer token (used when no QGIS Auth Config is selected)")
        server_layout.addRow("Bearer Token:", self.token_edit)

        test_row = QHBoxLayout()
        self.test_btn = QPushButton("Test Connection", server_group)
        self.test_btn.clicked.connect(self.start_connection_test)
        test_row.addWidget(self.test_btn)

        self.status_label = QLabel("", server_group)
        self.status_label.setWordWrap(True)
        test_row.addWidget(self.status_label, 1)
        server_layout.addRow("", test_row)

        root.addWidget(server_group)

        # --- Streaming / Performance group ---
        perf_group = QGroupBox("Batching & Concurrency", self)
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
        root.addStretch(1)

    def _apply_hosted_demo(self) -> None:
        self.endpoint_edit.setText(HOSTED_DEMO_ENDPOINT)

    def _apply_local_default(self) -> None:
        self.endpoint_edit.setText(DEFAULT_ENDPOINT)

    def current_auth_config_id(self) -> str:
        if self.auth_select is not None:
            try:
                return str(self.auth_select.configId() or "").strip()
            except Exception:
                return ""
        return ""

    def start_connection_test(self) -> HealthCheckTask:
        """Start an asynchronous ``HealthCheckTask`` via ``QgsApplication.taskManager()``."""
        endpoint = self.endpoint_edit.text().strip()
        if not endpoint:
            self.status_label.setText("Enter a Mailwoman server URL first.")
            task = HealthCheckTask(DEFAULT_ENDPOINT)
            return task

        self.test_btn.setEnabled(False)
        self.status_label.setText(f"Testing connection to {endpoint}…")

        def _on_done(ok: bool, health: dict[str, Any] | None, error: str | None) -> None:
            self._active_task = None
            self.test_btn.setEnabled(True)
            if ok:
                self.status_label.setText(format_health_summary(endpoint, health))
            else:
                self.status_label.setText(f"Connection failed: {error or 'Unknown error'}")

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
        url = self.endpoint_edit.text().strip()
        if url:
            settings.set_endpoint(url)
        settings.set_auth_config_id(self.current_auth_config_id())
        settings.set_bearer_token(self.token_edit.text().strip())
        settings.set_batch_size(self.batch_size_spin.value())
        settings.set_concurrency(self.concurrency_spin.value())
        settings.set_timeout_s(self.timeout_spin.value())


class MailwomanOptionsFactory(QgsOptionsWidgetFactory):
    """Factory registering ``MailwomanOptionsPage`` in QGIS Settings -> Options."""

    def __init__(self) -> None:
        super().__init__("Mailwoman", QIcon(_ICON_PATH))

    def icon(self) -> QIcon:
        return QIcon(_ICON_PATH)

    def createWidget(self, parent: Any) -> MailwomanOptionsPage:
        return MailwomanOptionsPage(parent)

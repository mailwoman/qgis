# SPDX-License-Identifier: GPL-2.0-or-later
"""Getting Started & Server Setup dialog for users discovering Mailwoman via QGIS."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from qgis.core import QgsApplication
from qgis.PyQt.QtWidgets import (
    QDialog,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
)

from . import settings
from .client import DEFAULT_ENDPOINT
from .compat import TEXT_INTERACTION_LINKS
from .errors import DOCS_DATA_URL, DOCS_QGIS_URL, DOCS_START_URL, format_health_summary, format_user_error
from .options import HealthCheckTask

_SETUP_COMMANDS = """# 1. Start a local Mailwoman HTTP API server (default port 3000)
npx mailwoman serve

# 2. Optional: download gazetteer and address-point data packs for geocoding
#    (Parsing and address formatting work immediately without data packs)
npx mailwoman data pull"""


class MailwomanWelcomeDialog(QDialog):
    """Guides QGIS-first users through connecting to a local or team Mailwoman server."""

    def __init__(
        self,
        parent: Any = None,
        *,
        on_open_settings: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(parent)
        self._on_open_settings = on_open_settings
        self._active_task: HealthCheckTask | None = None

        self.setWindowTitle("Mailwoman — Getting Started & Server Setup")
        self.setMinimumWidth(560)

        root = QVBoxLayout(self)

        intro = QLabel(
            "<b>Mailwoman Address Geocoder</b> is a pure HTTP client plugin for QGIS. "
            "Point it at a local <code>mailwoman serve</code> process "
            f"(default <code>{DEFAULT_ENDPOINT}</code>) or your organization's Mailwoman server.",
            self,
        )
        intro.setWordWrap(True)
        root.addWidget(intro)

        # --- Quick-start commands ---
        cmd_group = QGroupBox("Start a Local Server", self)
        cmd_layout = QVBoxLayout(cmd_group)

        self.commands_edit = QPlainTextEdit(_SETUP_COMMANDS, cmd_group)
        self.commands_edit.setReadOnly(True)
        self.commands_edit.setFixedHeight(112)
        cmd_layout.addWidget(self.commands_edit)

        copy_row = QHBoxLayout()
        self.copy_cmd_btn = QPushButton("Copy Commands", cmd_group)
        self.copy_cmd_btn.clicked.connect(self._copy_commands)
        copy_row.addWidget(self.copy_cmd_btn)

        self.copy_status = QLabel("", cmd_group)
        copy_row.addWidget(self.copy_status, 1)
        cmd_layout.addLayout(copy_row)
        root.addWidget(cmd_group)

        # --- What's included ---
        features_group = QGroupBox("Tools Included in This Plugin", self)
        features_layout = QVBoxLayout(features_group)
        features_label = QLabel(
            "• <b>Search &amp; Inspect Panel</b> (toolbar icon): geocode, parse, and format single addresses; "
            "zoom, pin, or save results to a temporary memory layer.<br>"
            "• <b>Reverse Geocode on Map Click</b> (toolbar icon): click any point on the map canvas to inspect "
            "its containing administrative hierarchy.<br>"
            "• <b>Locator Bar (Ctrl+K)</b>: type <code>mw </code> followed by an address or place name to pan, zoom, and pin.<br>"
            "• <b>Processing Toolbox (Mailwoman &gt; Addresses)</b>: batch Geocode, Parse, Reverse Geocode, and "
            "Format &amp; Canonicalize layers with streaming concurrency.",
            features_group,
        )
        features_label.setWordWrap(True)
        features_layout.addWidget(features_label)
        root.addWidget(features_group)

        # --- Docs links ---
        links = QLabel(
            f'Documentation: <a href="{DOCS_QGIS_URL}">QGIS Plugin Guide</a> · '
            f'<a href="{DOCS_START_URL}">Quickstart</a> · '
            f'<a href="{DOCS_DATA_URL}">Data Packs &amp; Locales</a>',
            self,
        )
        links.setOpenExternalLinks(True)
        links.setTextInteractionFlags(TEXT_INTERACTION_LINKS)
        root.addWidget(links)

        # --- Live connection test ---
        status_row = QHBoxLayout()
        self.test_btn = QPushButton("Test Current Server", self)
        self.test_btn.clicked.connect(self.start_health_check)
        status_row.addWidget(self.test_btn)

        self.status_label = QLabel(f"Configured endpoint: {settings.endpoint()}", self)
        self.status_label.setWordWrap(True)
        status_row.addWidget(self.status_label, 1)
        root.addLayout(status_row)

        # --- Bottom buttons ---
        btn_row = QHBoxLayout()
        self.settings_btn = QPushButton("Open Settings…", self)
        self.settings_btn.clicked.connect(self._handle_open_settings)
        btn_row.addWidget(self.settings_btn)
        btn_row.addStretch(1)

        self.close_btn = QPushButton("Close", self)
        self.close_btn.clicked.connect(self.accept)
        btn_row.addWidget(self.close_btn)
        root.addLayout(btn_row)

    def _copy_commands(self) -> None:
        clipboard = QgsApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(_SETUP_COMMANDS)
            self.copy_status.setText("Copied to clipboard.")

    def _handle_open_settings(self) -> None:
        if self._on_open_settings is not None:
            self._on_open_settings()

    def start_health_check(self) -> HealthCheckTask:
        """Run an asynchronous ``GET /health`` check against the configured endpoint."""
        endpoint = settings.endpoint()
        self.test_btn.setEnabled(False)
        self.status_label.setText(f"Testing {endpoint}…")

        def _on_done(ok: bool, health: dict[str, Any] | None, error: str | None) -> None:
            self._active_task = None
            self.test_btn.setEnabled(True)
            if ok:
                self.status_label.setText(format_health_summary(endpoint, health))
            else:
                self.status_label.setText(format_user_error(error or "Connection failed", endpoint))

        task = HealthCheckTask(endpoint, timeout_s=min(10.0, settings.timeout_s()), on_done=_on_done)
        self._active_task = task
        QgsApplication.taskManager().addTask(task)
        return task

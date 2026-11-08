# SPDX-License-Identifier: GPL-2.0-or-later
"""Plugin entry point: registers the Processing provider and a settings dialog."""

from __future__ import annotations

from qgis.core import QgsApplication
from qgis.PyQt.QtGui import QAction
from qgis.PyQt.QtWidgets import QInputDialog, QLineEdit, QMessageBox

from . import settings
from .client import MailwomanError
from .provider import MailwomanProvider


class MailwomanPlugin:
    def __init__(self, iface) -> None:
        self.iface = iface
        self.provider: MailwomanProvider | None = None
        self.action: QAction | None = None

    def initProcessing(self) -> None:
        self.provider = MailwomanProvider()
        QgsApplication.processingRegistry().addProvider(self.provider)

    def initGui(self) -> None:
        self.initProcessing()
        self.action = QAction("Mailwoman server…", self.iface.mainWindow())
        self.action.triggered.connect(self.configure)
        self.iface.addPluginToMenu("&Mailwoman", self.action)

    def unload(self) -> None:
        if self.action is not None:
            self.iface.removePluginMenu("&Mailwoman", self.action)
            self.action = None
        if self.provider is not None:
            QgsApplication.processingRegistry().removeProvider(self.provider)
            self.provider = None

    def configure(self) -> None:
        parent = self.iface.mainWindow()
        value, ok = QInputDialog.getText(
            parent,
            "Mailwoman server",
            "URL of the Mailwoman server (started with: npx mailwoman serve --host 127.0.0.1 --port 7788):",
            QLineEdit.EchoMode.Normal,
            settings.endpoint(),
        )
        if not ok or not value.strip():
            return
        try:
            client = settings.client(value)
            health = client.health()
        except (ValueError, MailwomanError) as error:
            QMessageBox.warning(parent, "Mailwoman server", f"Could not use {value}:\n{error}")
            return
        settings.set_endpoint(client.endpoint)
        model = (health or {}).get("model") or {}
        QMessageBox.information(
            parent,
            "Mailwoman server",
            f"Connected to {client.endpoint}\nModel: {model.get('name')} {model.get('version')}",
        )

# SPDX-License-Identifier: GPL-2.0-or-later
"""Plugin entry point: registers Processing provider, Locator filter, and Options tab."""

from __future__ import annotations

import os
from typing import Any

from qgis.core import QgsApplication
from qgis.PyQt.QtGui import QIcon

from .compat import QAction
from .locator import MailwomanLocatorFilter
from .options import MailwomanOptionsFactory
from .provider import MailwomanProvider

_ICON_PATH = os.path.join(os.path.dirname(__file__), "icon.svg")


class MailwomanPlugin:
    def __init__(self, iface: Any) -> None:
        self.iface = iface
        self.provider: MailwomanProvider | None = None
        self.locator_filter: MailwomanLocatorFilter | None = None
        self.options_factory: MailwomanOptionsFactory | None = None
        self.settings_action: QAction | None = None

    def initProcessing(self) -> None:
        self.provider = MailwomanProvider()
        QgsApplication.processingRegistry().addProvider(self.provider)

    def initGui(self) -> None:
        self.initProcessing()

        self.options_factory = MailwomanOptionsFactory()
        self.iface.registerOptionsWidgetFactory(self.options_factory)

        self.locator_filter = MailwomanLocatorFilter(self.iface)
        self.iface.registerLocatorFilter(self.locator_filter)

        self.settings_action = QAction(QIcon(_ICON_PATH), "Mailwoman Settings…", self.iface.mainWindow())
        self.settings_action.triggered.connect(self.open_settings)
        self.iface.addPluginToMenu("&Mailwoman", self.settings_action)

    def open_settings(self) -> None:
        show_options = getattr(self.iface, "showOptionsDialog", None)
        if callable(show_options):
            show_options(self.iface.mainWindow(), currentPage="Mailwoman")

    def unload(self) -> None:
        if self.settings_action is not None:
            self.iface.removePluginMenu("&Mailwoman", self.settings_action)
            self.settings_action = None
        if self.locator_filter is not None:
            self.locator_filter.clear_marker()
            self.iface.deregisterLocatorFilter(self.locator_filter)
            self.locator_filter = None
        if self.options_factory is not None:
            self.iface.unregisterOptionsWidgetFactory(self.options_factory)
            self.options_factory = None
        if self.provider is not None:
            QgsApplication.processingRegistry().removeProvider(self.provider)
            self.provider = None

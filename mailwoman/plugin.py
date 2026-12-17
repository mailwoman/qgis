# SPDX-License-Identifier: GPL-2.0-or-later
"""Plugin entry point: toolbar, dock panel, click-to-reverse map tool, Processing provider, Locator, and Options."""

from __future__ import annotations

import logging
import os
from typing import Any

from qgis.core import QgsApplication
from qgis.PyQt.QtGui import QIcon

from .compat import DOCK_WIDGET_AREA_RIGHT, MESSAGE_LEVEL_WARNING, QAction
from .dock import MailwomanDockWidget
from .locator import MailwomanLocatorFilter
from .map_tool import MailwomanReverseMapTool
from .options import MailwomanOptionsFactory
from .provider import MailwomanProvider
from .welcome import MailwomanWelcomeDialog

_ICON_PATH = os.path.join(os.path.dirname(__file__), "icon.svg")
_LOG = logging.getLogger(__name__)
_MENU_NAME = "&Mailwoman"


class MailwomanPlugin:
    def __init__(self, iface: Any) -> None:
        self.iface = iface
        self.provider: MailwomanProvider | None = None
        self.locator_filter: MailwomanLocatorFilter | None = None
        self.options_factory: MailwomanOptionsFactory | None = None
        self.dock_widget: MailwomanDockWidget | None = None
        self.reverse_tool: MailwomanReverseMapTool | None = None
        self.toolbar: Any = None
        self.menu_actions: list[QAction] = []
        self.dock_action: QAction | None = None
        self.reverse_tool_action: QAction | None = None
        self.settings_action: QAction | None = None
        self.welcome_action: QAction | None = None

    def initProcessing(self) -> None:
        self.provider = MailwomanProvider()
        QgsApplication.processingRegistry().addProvider(self.provider)

    def _add_menu_action(self, action: QAction) -> None:
        self.iface.addPluginToMenu(_MENU_NAME, action)
        self.menu_actions.append(action)

    def initGui(self) -> None:
        self.initProcessing()

        self.options_factory = MailwomanOptionsFactory()
        self.iface.registerOptionsWidgetFactory(self.options_factory)

        self.locator_filter = MailwomanLocatorFilter(self.iface)
        self.iface.registerLocatorFilter(self.locator_filter)

        icon = QIcon(_ICON_PATH)
        parent = self.iface.mainWindow()

        # --- Dockable Search & Inspect Panel ---
        self.dock_widget = MailwomanDockWidget(
            self.iface,
            parent,
            on_open_settings=self.open_settings,
            on_open_welcome=self.open_welcome,
        )
        add_dock = getattr(self.iface, "addDockWidget", None)
        if callable(add_dock):
            add_dock(DOCK_WIDGET_AREA_RIGHT, self.dock_widget)
        self.dock_widget.hide()

        # --- Toolbar ---
        add_toolbar = getattr(self.iface, "addToolBar", None)
        if callable(add_toolbar):
            self.toolbar = add_toolbar("Mailwoman")
            if self.toolbar is not None:
                self.toolbar.setObjectName("MailwomanToolbar")

        self.dock_action = QAction(icon, "Search && Inspect Panel", parent)
        self.dock_action.setCheckable(True)
        self.dock_action.setToolTip("Open or close the Mailwoman Search & Inspect panel")
        self.dock_action.triggered.connect(self.toggle_dock)
        self.dock_widget.visibilityChanged.connect(self.dock_action.setChecked)
        self._add_menu_action(self.dock_action)
        if self.toolbar is not None:
            self.toolbar.addAction(self.dock_action)

        # --- Interactive Reverse Geocode Map Tool ---
        self.reverse_tool_action = QAction(icon, "Reverse Geocode on Map Click", parent)
        self.reverse_tool_action.setCheckable(True)
        self.reverse_tool_action.setToolTip("Click any location on the map to inspect its administrative hierarchy")
        self.reverse_tool_action.triggered.connect(self.toggle_reverse_tool)
        self._add_menu_action(self.reverse_tool_action)
        if self.toolbar is not None:
            self.toolbar.addAction(self.reverse_tool_action)

        canvas = getattr(self.iface, "mapCanvas", lambda: None)()
        if canvas is not None:
            self.reverse_tool = MailwomanReverseMapTool(
                canvas,
                iface=self.iface,
                on_result=self._on_reverse_click_result,
            )
            self.reverse_tool.setAction(self.reverse_tool_action)

        # --- Direct Processing Algorithm Shortcuts ---
        for label, alg_id in (
            ("Geocode Address Layer…", "mailwoman:geocode"),
            ("Parse Address Layer…", "mailwoman:parse"),
            ("Reverse Geocode Point Layer…", "mailwoman:reverse"),
            ("Format && Canonicalize Addresses…", "mailwoman:format"),
        ):
            alg_action = QAction(icon, label, parent)
            alg_action.triggered.connect(lambda _checked=False, aid=alg_id: self.open_algorithm(aid))
            self._add_menu_action(alg_action)

        # --- Settings & Getting Started ---
        self.settings_action = QAction(icon, "Mailwoman Settings…", parent)
        self.settings_action.triggered.connect(self.open_settings)
        self._add_menu_action(self.settings_action)

        self.welcome_action = QAction(icon, "Getting Started && Server Setup…", parent)
        self.welcome_action.triggered.connect(self.open_welcome)
        self._add_menu_action(self.welcome_action)

    def toggle_dock(self, checked: bool = True) -> None:
        if self.dock_widget is None:
            return
        if checked or not self.dock_widget.isVisible():
            self.dock_widget.show()
            self.dock_widget.raise_()
        else:
            self.dock_widget.hide()

    def toggle_reverse_tool(self, checked: bool = True) -> None:
        canvas = getattr(self.iface, "mapCanvas", lambda: None)()
        if canvas is None or self.reverse_tool is None:
            return
        if checked:
            canvas.setMapTool(self.reverse_tool)
        elif canvas.mapTool() is self.reverse_tool:
            canvas.unsetMapTool(self.reverse_tool)

    def _on_reverse_click_result(
        self,
        lat: float,
        lon: float,
        payload: dict[str, Any] | None,
        error: str | None,
    ) -> None:
        if self.dock_widget is not None:
            self.dock_widget.show()
            self.dock_widget.raise_()
            self.dock_widget.show_reverse_result(lat, lon, payload, error)

    def open_algorithm(self, alg_id: str) -> None:
        try:
            import processing

            processing.execAlgorithmDialog(alg_id, {})
        except Exception as exc:
            _LOG.debug("Could not launch Processing dialog for %s: %s", alg_id, exc)
            msg_bar = getattr(self.iface, "messageBar", None)
            if callable(msg_bar):
                bar = msg_bar()
                if bar is not None:
                    bar.pushMessage(
                        "Mailwoman",
                        f"Open Processing Toolbox -> Mailwoman -> Addresses to run {alg_id}.",
                        level=MESSAGE_LEVEL_WARNING,
                        duration=5,
                    )

    def open_settings(self) -> None:
        show_options = getattr(self.iface, "showOptionsDialog", None)
        if callable(show_options):
            show_options(self.iface.mainWindow(), currentPage="Mailwoman")

    def open_welcome(self) -> None:
        dialog = MailwomanWelcomeDialog(self.iface.mainWindow(), on_open_settings=self.open_settings)
        exec_fn = getattr(dialog, "exec", None) or getattr(dialog, "exec_", None)
        if callable(exec_fn):
            exec_fn()

    def unload(self) -> None:
        canvas = getattr(self.iface, "mapCanvas", lambda: None)()
        if self.reverse_tool is not None:
            if canvas is not None and canvas.mapTool() is self.reverse_tool:
                canvas.unsetMapTool(self.reverse_tool)
            self.reverse_tool.clear_marker()
            self.reverse_tool = None

        if self.dock_widget is not None:
            self.dock_widget.cleanup()
            remove_dock = getattr(self.iface, "removeDockWidget", None)
            if callable(remove_dock):
                remove_dock(self.dock_widget)
            self.dock_widget.deleteLater()
            self.dock_widget = None

        for action in self.menu_actions:
            self.iface.removePluginMenu(_MENU_NAME, action)
        self.menu_actions.clear()
        self.dock_action = None
        self.reverse_tool_action = None
        self.settings_action = None
        self.welcome_action = None

        if self.toolbar is not None:
            self.toolbar.deleteLater()
            self.toolbar = None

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

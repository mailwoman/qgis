# SPDX-License-Identifier: GPL-2.0-or-later
"""Plugin entry point: managed local server, toolbar, dock panel, map tool, Processing provider, Locator, and Options."""

from __future__ import annotations

import logging
import os
from typing import Any

from qgis.core import QgsApplication
from qgis.PyQt.QtCore import QTimer
from qgis.PyQt.QtGui import QIcon

from . import settings
from .compat import DOCK_WIDGET_AREA_RIGHT, MESSAGE_LEVEL_WARNING, QAction
from .dock import MailwomanDockWidget
from .locator import MailwomanLocatorFilter
from .map_tool import MailwomanReverseMapTool
from .options import MailwomanOptionsFactory
from .provider import MailwomanProvider
from .server_manager import (
    STATE_RUNNING,
    MailwomanServerManager,
    set_shared_server_manager,
)

_DIR = os.path.dirname(__file__)
_ICON_PATH = os.path.join(_DIR, "icon.svg")
_REVERSE_ICON_PATH = os.path.join(_DIR, "reverse_icon.svg")
_LOG = logging.getLogger(__name__)
_MENU_NAME = "&Mailwoman"


class MailwomanPlugin:
    def __init__(self, iface: Any) -> None:
        self.iface = iface
        self.provider: MailwomanProvider | None = None
        self.server_manager: MailwomanServerManager | None = None
        self.locator_filter: MailwomanLocatorFilter | None = None
        self.options_factory: MailwomanOptionsFactory | None = None
        self.dock_widget: MailwomanDockWidget | None = None
        self.reverse_tool: MailwomanReverseMapTool | None = None
        self.toolbar: Any = None
        self.menu_actions: list[QAction] = []
        self.dock_action: QAction | None = None
        self.reverse_tool_action: QAction | None = None
        self.server_toggle_action: QAction | None = None
        self.settings_action: QAction | None = None

    def initProcessing(self) -> None:
        self.provider = MailwomanProvider()
        QgsApplication.processingRegistry().addProvider(self.provider)

    def _add_menu_action(self, action: QAction) -> None:
        self.iface.addPluginToMenu(_MENU_NAME, action)
        self.menu_actions.append(action)

    def initGui(self) -> None:
        self.initProcessing()

        # --- Managed local server controller ---
        self.server_manager = MailwomanServerManager()
        set_shared_server_manager(self.server_manager)
        app = QgsApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self._shutdown_server)

        self.options_factory = MailwomanOptionsFactory(server_manager=self.server_manager)
        self.iface.registerOptionsWidgetFactory(self.options_factory)

        self.locator_filter = MailwomanLocatorFilter(self.iface)
        self.iface.registerLocatorFilter(self.locator_filter)

        seal_icon = QIcon(_ICON_PATH)
        reverse_icon = QIcon(_REVERSE_ICON_PATH)
        parent = self.iface.mainWindow()

        # --- Dockable Search & Inspect Panel ---
        self.dock_widget = MailwomanDockWidget(
            self.iface,
            parent,
            on_open_settings=self.open_settings,
            server_manager=self.server_manager,
        )
        add_dock = getattr(self.iface, "addDockWidget", None)
        if callable(add_dock):
            add_dock(DOCK_WIDGET_AREA_RIGHT, self.dock_widget)
        self.dock_widget.hide()

        # --- Toolbar (two distinct icons) ---
        add_toolbar = getattr(self.iface, "addToolBar", None)
        if callable(add_toolbar):
            self.toolbar = add_toolbar("Mailwoman")
            if self.toolbar is not None:
                self.toolbar.setObjectName("MailwomanToolbar")

        self.dock_action = QAction(seal_icon, "Search && Inspect Panel", parent)
        self.dock_action.setCheckable(True)
        self.dock_action.setToolTip("Open or close the Mailwoman Search & Inspect panel")
        self.dock_action.triggered.connect(self.toggle_dock)
        self.dock_widget.visibilityChanged.connect(self.dock_action.setChecked)
        self._add_menu_action(self.dock_action)
        if self.toolbar is not None:
            self.toolbar.addAction(self.dock_action)

        # --- Interactive Reverse Geocode Map Tool (distinct crosshair+pin icon) ---
        self.reverse_tool_action = QAction(reverse_icon, "Reverse Geocode on Map Click", parent)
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
        for label, alg_id, icon in (
            ("Geocode Address Layer…", "mailwoman:geocode", seal_icon),
            ("Parse Address Layer…", "mailwoman:parse", seal_icon),
            ("Reverse Geocode Point Layer…", "mailwoman:reverse", reverse_icon),
            ("Format && Canonicalize Addresses…", "mailwoman:format", seal_icon),
        ):
            alg_action = QAction(icon, label, parent)
            alg_action.triggered.connect(lambda _checked=False, aid=alg_id: self.open_algorithm(aid))
            self._add_menu_action(alg_action)

        # --- Local Server Toggle & Unified Settings ---
        self.server_toggle_action = QAction(seal_icon, "Start Local Mailwoman Server", parent)
        self.server_toggle_action.triggered.connect(self.toggle_local_server)
        self._add_menu_action(self.server_toggle_action)
        self.server_manager.stateChanged.connect(self._sync_server_menu_action)

        self.settings_action = QAction(seal_icon, "Mailwoman Settings…", parent)
        self.settings_action.triggered.connect(self.open_settings)
        self._add_menu_action(self.settings_action)

        # Auto-start local server asynchronously after QGIS finishes GUI setup.
        if settings.server_mode() == settings.SERVER_MODE_MANAGED and settings.auto_start_server():
            QTimer.singleShot(0, self.server_manager.ensure_started)

    def _sync_server_menu_action(self, state: str, _message: str) -> None:
        if self.server_toggle_action is None:
            return
        if state == STATE_RUNNING:
            self.server_toggle_action.setText("Stop Local Mailwoman Server")
        else:
            self.server_toggle_action.setText("Start Local Mailwoman Server")

    def toggle_local_server(self) -> None:
        if self.server_manager is None:
            return
        if settings.server_mode() != settings.SERVER_MODE_MANAGED:
            self.open_settings()
            return
        if self.server_manager.state == STATE_RUNNING:
            self.server_manager.stop(wait_ms=1500)
        else:
            self.server_manager.start()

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

    def _shutdown_server(self) -> None:
        if self.server_manager is not None:
            self.server_manager.stop(wait_ms=2500)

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
        self.server_toggle_action = None
        self.settings_action = None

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

        if self.server_manager is not None:
            self.server_manager.stop(wait_ms=2500)
            set_shared_server_manager(None)
            self.server_manager = None

        if self.provider is not None:
            QgsApplication.processingRegistry().removeProvider(self.provider)
            self.provider = None

# SPDX-License-Identifier: GPL-2.0-or-later
"""QGIS plugin for the Mailwoman address parser and geocoder."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .plugin import MailwomanPlugin


def classFactory(iface: Any) -> MailwomanPlugin:  # noqa: N802 - name required by QGIS
    from .plugin import MailwomanPlugin

    return MailwomanPlugin(iface)

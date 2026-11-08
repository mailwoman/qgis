# SPDX-License-Identifier: GPL-2.0-or-later
"""QGIS plugin for the Mailwoman address parser and geocoder."""


def classFactory(iface):  # noqa: N802 - name required by QGIS
    from .plugin import MailwomanPlugin

    return MailwomanPlugin(iface)

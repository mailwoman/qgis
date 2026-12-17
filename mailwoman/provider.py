# SPDX-License-Identifier: GPL-2.0-or-later
"""Processing provider registering all Mailwoman algorithms in the QGIS Toolbox."""

from __future__ import annotations

import os

from qgis.core import QgsProcessingProvider
from qgis.PyQt.QtGui import QIcon

from .algorithms.format import FormatAlgorithm
from .algorithms.geocode import GeocodeAlgorithm
from .algorithms.parse import ParseAlgorithm
from .algorithms.reverse import ReverseGeocodeAlgorithm

_ICON_PATH = os.path.join(os.path.dirname(__file__), "icon.svg")


class MailwomanProvider(QgsProcessingProvider):
    def id(self) -> str:
        return "mailwoman"

    def name(self) -> str:
        return "Mailwoman"

    def longName(self) -> str:
        return "Mailwoman address parser and geocoder"

    def icon(self) -> QIcon:
        return QIcon(_ICON_PATH)

    def loadAlgorithms(self) -> None:
        self.addAlgorithm(GeocodeAlgorithm())
        self.addAlgorithm(ParseAlgorithm())
        self.addAlgorithm(ReverseGeocodeAlgorithm())
        self.addAlgorithm(FormatAlgorithm())

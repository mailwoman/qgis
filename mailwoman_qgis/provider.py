# SPDX-License-Identifier: GPL-2.0-or-later
"""Processing provider that groups the Mailwoman algorithms in the Toolbox."""

from __future__ import annotations

from qgis.core import QgsProcessingProvider

from .algorithms.geocode import GeocodeAlgorithm
from .algorithms.parse import ParseAlgorithm


class MailwomanProvider(QgsProcessingProvider):
    def id(self) -> str:
        return "mailwoman"

    def name(self) -> str:
        return "Mailwoman"

    def longName(self) -> str:
        return "Mailwoman address parser and geocoder"

    def loadAlgorithms(self) -> None:
        self.addAlgorithm(GeocodeAlgorithm())
        self.addAlgorithm(ParseAlgorithm())

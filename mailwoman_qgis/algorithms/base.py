# SPDX-License-Identifier: GPL-2.0-or-later
"""Shared parameters and helpers for the Mailwoman Processing algorithms."""

from __future__ import annotations

from typing import Any

from qgis.core import (
    Qgis,
    QgsProcessingAlgorithm,
    QgsProcessingParameterFeatureSource,
    QgsProcessingParameterField,
    QgsProcessingParameterString,
)

from .. import settings


class MailwomanAlgorithm(QgsProcessingAlgorithm):
    INPUT = "INPUT"
    ADDRESS_FIELD = "ADDRESS_FIELD"
    ENDPOINT = "ENDPOINT"
    OUTPUT = "OUTPUT"

    def group(self) -> str:
        return "Addresses"

    def groupId(self) -> str:
        return "addresses"

    def add_common_parameters(self, geometry_types: list[Any]) -> None:
        self.addParameter(
            QgsProcessingParameterFeatureSource(self.INPUT, "Input layer", geometry_types)
        )
        self.addParameter(
            QgsProcessingParameterField(
                self.ADDRESS_FIELD,
                "Address field",
                parentLayerParameterName=self.INPUT,
                type=Qgis.ProcessingFieldParameterDataType.String,
            )
        )
        endpoint = QgsProcessingParameterString(
            self.ENDPOINT,
            "Mailwoman server (leave empty to use the plugin setting)",
            defaultValue="",
            optional=True,
        )
        endpoint.setFlags(endpoint.flags() | Qgis.ProcessingParameterFlag.Advanced)
        self.addParameter(endpoint)

    def client_for(self, parameters, context):
        override = self.parameterAsString(parameters, self.ENDPOINT, context)
        return settings.client(override or None)


def address_text(value: Any) -> str:
    """The address in an attribute value, or an empty string for NULL."""
    if value is None:
        return ""
    # A QGIS NULL is a QVariant-like object whose str() is "NULL"; isNull() is the reliable test.
    is_null = getattr(value, "isNull", None)
    if callable(is_null) and is_null():
        return ""
    return str(value).strip()

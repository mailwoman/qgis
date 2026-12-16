# SPDX-License-Identifier: GPL-2.0-or-later
"""Shared parameters, expression helpers, and client wiring for Processing algorithms."""

from __future__ import annotations

from typing import Any

from qgis.core import (
    QgsExpression,
    QgsProcessingAlgorithm,
    QgsProcessingException,
    QgsProcessingParameterExpression,
    QgsProcessingParameterFeatureSource,
    QgsProcessingParameterNumber,
    QgsProcessingParameterString,
)

from .. import settings
from ..client import MAX_BATCH_SIZE, MailwomanClient
from ..compat import PARAM_FLAG_ADVANCED, PARAM_NUMBER_INTEGER


def _mark_advanced(param: Any) -> Any:
    param.setFlags(param.flags() | PARAM_FLAG_ADVANCED)
    return param


class MailwomanAlgorithm(QgsProcessingAlgorithm):
    """Base class for all Mailwoman Processing algorithms."""

    INPUT = "INPUT"
    ADDRESS_EXPRESSION = "ADDRESS_EXPRESSION"
    COUNTRY = "COUNTRY"
    ENDPOINT = "ENDPOINT"
    BATCH_SIZE = "BATCH_SIZE"
    CONCURRENCY = "CONCURRENCY"
    OUTPUT = "OUTPUT"

    def group(self) -> str:
        return "Addresses"

    def groupId(self) -> str:
        return "addresses"

    def add_address_parameters(self, geometry_types: list[Any]) -> None:
        self.addParameter(QgsProcessingParameterFeatureSource(self.INPUT, "Input layer", geometry_types))
        self.addParameter(
            QgsProcessingParameterExpression(
                self.ADDRESS_EXPRESSION,
                "Address field or expression",
                defaultValue="",
                parentLayerParameterName=self.INPUT,
            )
        )
        self.addParameter(
            QgsProcessingParameterString(
                self.COUNTRY,
                "Optional ISO 3166-1 alpha-2 country hint (e.g. US, GB, DE)",
                defaultValue="",
                optional=True,
            )
        )
        self.add_connection_parameters()

    def add_connection_parameters(self) -> None:
        self.addParameter(
            _mark_advanced(
                QgsProcessingParameterString(
                    self.ENDPOINT,
                    "Mailwoman server URL (leave empty to use plugin setting)",
                    defaultValue="",
                    optional=True,
                )
            )
        )
        self.addParameter(
            _mark_advanced(
                QgsProcessingParameterNumber(
                    self.BATCH_SIZE,
                    "Batch size (0 uses plugin setting)",
                    type=PARAM_NUMBER_INTEGER,
                    defaultValue=0,
                    optional=True,
                    minValue=0,
                    maxValue=MAX_BATCH_SIZE,
                )
            )
        )
        self.addParameter(
            _mark_advanced(
                QgsProcessingParameterNumber(
                    self.CONCURRENCY,
                    "Concurrent workers (0 uses plugin setting)",
                    type=PARAM_NUMBER_INTEGER,
                    defaultValue=0,
                    optional=True,
                    minValue=0,
                    maxValue=settings.MAX_CONCURRENCY,
                )
            )
        )

    def client_for(self, parameters: dict[str, Any], context: Any) -> MailwomanClient:
        override = self.parameterAsString(parameters, self.ENDPOINT, context).strip()
        return settings.client(override or None)

    def resolve_batch_size(self, parameters: dict[str, Any], context: Any) -> int:
        raw = self.parameterAsInt(parameters, self.BATCH_SIZE, context)
        if raw and raw > 0:
            return max(1, min(MAX_BATCH_SIZE, raw))
        return settings.batch_size()

    def resolve_concurrency(self, parameters: dict[str, Any], context: Any) -> int:
        raw = self.parameterAsInt(parameters, self.CONCURRENCY, context)
        if raw and raw > 0:
            return max(1, min(settings.MAX_CONCURRENCY, raw))
        return settings.concurrency()

    def resolve_country(self, parameters: dict[str, Any], context: Any) -> str | None:
        raw = self.parameterAsString(parameters, self.COUNTRY, context).strip().upper()
        return raw or None

    def prepare_expression(self, parameters: dict[str, Any], context: Any, source: Any) -> tuple[QgsExpression, Any]:
        expr_text = self.parameterAsExpression(parameters, self.ADDRESS_EXPRESSION, context).strip()
        if not expr_text:
            raise QgsProcessingException("Address field or expression must not be empty.")
        # If the user passed a bare field name (e.g. from CLI/script) that exists on the source,
        # quote it as a column identifier so spaces/special characters evaluate cleanly.
        if source.fields().indexOf(expr_text) >= 0 and not (expr_text.startswith('"') and expr_text.endswith('"')):
            expr_text = QgsExpression.quotedColumnRef(expr_text)
        expression = QgsExpression(expr_text)
        if expression.hasParserError():
            raise QgsProcessingException(f"Invalid address expression {expr_text!r}: {expression.parserErrorString()}")
        expr_context = self.createExpressionContext(parameters, context, source)
        expression.prepare(expr_context)
        return expression, expr_context


def address_text(value: Any) -> str:
    """Return stripped address text, or ``""`` for ``None`` / QGIS ``NULL``."""
    if value is None:
        return ""
    is_null = getattr(value, "isNull", None)
    if callable(is_null) and is_null():
        return ""
    return str(value).strip()

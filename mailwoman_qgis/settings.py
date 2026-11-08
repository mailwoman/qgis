# SPDX-License-Identifier: GPL-2.0-or-later
"""Plugin settings, stored in the QGIS user profile."""

from __future__ import annotations

from qgis.core import QgsSettings

from .client import DEFAULT_BATCH_SIZE, DEFAULT_ENDPOINT, DEFAULT_TIMEOUT_S, MailwomanClient

_PREFIX = "mailwoman/"


def endpoint() -> str:
    return str(QgsSettings().value(_PREFIX + "endpoint", DEFAULT_ENDPOINT))


def set_endpoint(value: str) -> None:
    QgsSettings().setValue(_PREFIX + "endpoint", value.strip().rstrip("/"))


def timeout_s() -> float:
    try:
        return float(QgsSettings().value(_PREFIX + "timeout_s", DEFAULT_TIMEOUT_S))
    except (TypeError, ValueError):
        return DEFAULT_TIMEOUT_S


def batch_size() -> int:
    try:
        return max(1, int(QgsSettings().value(_PREFIX + "batch_size", DEFAULT_BATCH_SIZE)))
    except (TypeError, ValueError):
        return DEFAULT_BATCH_SIZE


def client(endpoint_override: str | None = None) -> MailwomanClient:
    """A client for the configured server, or for ``endpoint_override`` when given."""
    return MailwomanClient(endpoint_override or endpoint(), timeout=timeout_s())

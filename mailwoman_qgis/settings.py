# SPDX-License-Identifier: GPL-2.0-or-later
"""Plugin settings stored in ``QgsSettings``, with ``QgsAuthManager`` credential resolution."""

from __future__ import annotations

import logging
from typing import Any

from qgis.core import QgsApplication, QgsAuthMethodConfig, QgsSettings

from .client import (
    DEFAULT_BATCH_SIZE,
    DEFAULT_CONCURRENCY,
    DEFAULT_ENDPOINT,
    DEFAULT_TIMEOUT_S,
    MAX_BATCH_SIZE,
    MailwomanClient,
)

_LOG = logging.getLogger(__name__)
_PREFIX = "mailwoman/"
MAX_CONCURRENCY = 8


def endpoint() -> str:
    value = QgsSettings().value(_PREFIX + "endpoint", DEFAULT_ENDPOINT)
    text = str(value).strip().rstrip("/") if value is not None else ""
    return text or DEFAULT_ENDPOINT


def set_endpoint(value: str) -> None:
    QgsSettings().setValue(_PREFIX + "endpoint", value.strip().rstrip("/"))


def auth_config_id() -> str:
    value = QgsSettings().value(_PREFIX + "auth_cfg", "")
    return str(value).strip() if value is not None else ""


def set_auth_config_id(value: str) -> None:
    QgsSettings().setValue(_PREFIX + "auth_cfg", value.strip())


def bearer_token() -> str:
    value = QgsSettings().value(_PREFIX + "bearer_token", "")
    return str(value).strip() if value is not None else ""


def set_bearer_token(value: str) -> None:
    QgsSettings().setValue(_PREFIX + "bearer_token", value.strip())


def batch_size() -> int:
    try:
        raw = int(QgsSettings().value(_PREFIX + "batch_size", DEFAULT_BATCH_SIZE))
    except (TypeError, ValueError):
        raw = DEFAULT_BATCH_SIZE
    return max(1, min(MAX_BATCH_SIZE, raw))


def set_batch_size(value: int) -> None:
    QgsSettings().setValue(_PREFIX + "batch_size", max(1, min(MAX_BATCH_SIZE, int(value))))


def concurrency() -> int:
    try:
        raw = int(QgsSettings().value(_PREFIX + "concurrency", DEFAULT_CONCURRENCY))
    except (TypeError, ValueError):
        raw = DEFAULT_CONCURRENCY
    return max(1, min(MAX_CONCURRENCY, raw))


def set_concurrency(value: int) -> None:
    QgsSettings().setValue(_PREFIX + "concurrency", max(1, min(MAX_CONCURRENCY, int(value))))


def timeout_s() -> float:
    try:
        raw = float(QgsSettings().value(_PREFIX + "timeout_s", DEFAULT_TIMEOUT_S))
    except (TypeError, ValueError):
        raw = DEFAULT_TIMEOUT_S
    return max(1.0, min(600.0, raw))


def set_timeout_s(value: float) -> None:
    QgsSettings().setValue(_PREFIX + "timeout_s", max(1.0, min(600.0, float(value))))


def resolve_auth_credentials(
    auth_cfg: str | None = None,
    fallback_token: str | None = None,
) -> tuple[str | None, dict[str, str]]:
    """Resolve ``(bearer_token, extra_headers)`` from ``QgsAuthManager`` or fallback token.

    Supports QGIS authentication configs of type ``APIHeader``, ``OAuth2``,
    ``Basic`` (password used as token if no username), or custom ``token``/``apikey``
    config map fields, falling back gracefully to ``fallback_token``.
    """
    cfg_id = (auth_cfg if auth_cfg is not None else auth_config_id()).strip()
    token_override = (fallback_token if fallback_token is not None else bearer_token()).strip()
    extra_headers: dict[str, str] = {}

    if cfg_id:
        try:
            auth_manager = QgsApplication.authManager()
            if auth_manager is not None:
                cfg = QgsAuthMethodConfig()
                loaded = auth_manager.loadAuthenticationConfig(cfg_id, cfg, True)
                if loaded and cfg.isValid():
                    cmap: dict[str, Any] = dict(cfg.configMap() or {})
                    # Check common QGIS auth plugin fields.
                    for key in ("token", "access_token", "bearer_token", "apikey", "api_key"):
                        val = cmap.get(key)
                        if isinstance(val, str) and val.strip():
                            return val.strip(), extra_headers
                    # APIHeader stores arbitrary header_name -> header_value pairs in configMap.
                    if cfg.method() == "APIHeader":
                        for header_name, header_val in cmap.items():
                            if isinstance(header_name, str) and isinstance(header_val, str) and header_val.strip():
                                extra_headers[header_name] = header_val.strip()
                        if extra_headers:
                            return None, extra_headers
                    # Basic auth with empty username and non-empty password acts as a token.
                    password = cmap.get("password")
                    username = cmap.get("username")
                    if (
                        isinstance(password, str)
                        and password.strip()
                        and not (isinstance(username, str) and username.strip())
                    ):
                        return password.strip(), extra_headers
        except Exception as exc:
            # Never crash when QgsAuthManager is uninitialized (e.g. headless mode).
            _LOG.debug("Skipping QgsAuthManager lookup for %s: %s", cfg_id, exc)

    return (token_override or None), extra_headers


def client(
    endpoint_override: str | None = None,
    *,
    auth_cfg_override: str | None = None,
    token_override: str | None = None,
    timeout_override: float | None = None,
) -> MailwomanClient:
    """Create a configured ``MailwomanClient`` using plugin settings and optional overrides."""
    resolved_token, extra_headers = resolve_auth_credentials(auth_cfg_override, token_override)
    return MailwomanClient(
        endpoint_override or endpoint(),
        token=resolved_token,
        headers=extra_headers or None,
        timeout=timeout_override if timeout_override is not None else timeout_s(),
    )

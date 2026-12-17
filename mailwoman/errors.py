# SPDX-License-Identifier: GPL-2.0-or-later
"""Actionable error formatting and server-health summaries for Mailwoman QGIS UI.

This module does not import QGIS or PyQt so it can be unit-tested in plain Python.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .client import DEFAULT_ENDPOINT, MailwomanError

DOCS_QGIS_URL = "https://mailwoman.post/guides/use-qgis-plugin"
DOCS_DATA_URL = "https://mailwoman.post/reference/data-and-locales"
DOCS_START_URL = "https://mailwoman.post/start"


def format_user_error(error: Exception | str, endpoint: str | None = None) -> str:
    """Turn a raw ``MailwomanError`` or exception into concise, actionable user guidance."""
    status: int | None = None
    detail = ""
    if isinstance(error, MailwomanError):
        status = error.status
        detail = (error.detail or "").strip()
        raw_message = str(error)
    else:
        raw_message = str(error).strip()

    lower = f"{raw_message} {detail}".lower()
    target = endpoint or DEFAULT_ENDPOINT

    if status == 403 and "origin not allowed" in lower:
        return (
            f"The server at {target} rejected this desktop client (HTTP 403: origin not allowed). "
            "api.mailwoman.post is restricted to the browser demo. Start a local server with "
            "`npx mailwoman serve` and set the URL to http://127.0.0.1:3000 in Settings -> Options -> Mailwoman, "
            "or point to your team's Mailwoman server."
        )

    if status in (401, 403):
        return (
            f"Authentication failed against {target} (HTTP {status}). "
            "Configure a QGIS Authentication profile or Bearer token in Settings -> Options -> Mailwoman."
        )

    if status == 429:
        if "daily quota" in lower:
            return (
                "The server's daily OpenStreetMap quota has been reached (HTTP 429). "
                "Use a local Mailwoman server or install official address-register data packs (`mailwoman data pull`)."
            )
        return (
            "The server rate-limited this request (HTTP 429). "
            "Wait a moment or lower Concurrent workers in Settings -> Options -> Mailwoman."
        )

    if status == 503:
        if "reverse" in lower or "admin" in lower or "wof" in lower or "geocoder" in lower:
            return (
                f"The server at {target} has no geocoding or admin data loaded (HTTP 503). "
                "Run `mailwoman data pull` on the server to install data packs; "
                "Parse and Format work without data packs."
            )
        return (
            f"The Mailwoman server at {target} is temporarily unavailable (HTTP 503). "
            "Check server logs or try again shortly."
        )

    if status is None and (
        "could not reach" in lower
        or "connection refused" in lower
        or "did not answer" in lower
        or "closed unexpectedly" in lower
        or "timed out" in lower
    ):
        return (
            f"Could not connect to {target}. "
            "Start a local server with `npx mailwoman serve` (default port 3000) "
            "or update the URL in Settings -> Options -> Mailwoman."
        )

    if "openstreetmap" in lower and "batch" in lower:
        return (
            "This server excludes OpenStreetMap-sourced rows from /v1/batch. "
            "Inspect single addresses in the Mailwoman panel, or install official address-register data packs."
        )

    return raw_message or "Unknown Mailwoman server error"


def format_health_summary(endpoint: str, health: Mapping[str, Any] | None) -> str:
    """Format a concise human-readable connection status message from ``GET /health``."""
    data = health or {}
    parts = [f"Connected to {endpoint}"]

    model_raw = data.get("model")
    model: Mapping[str, Any] = model_raw if isinstance(model_raw, Mapping) else {}
    if model.get("name") or model.get("version"):
        parts.append(f"model: {model.get('name', '')} {model.get('version', '')}".strip())
    elif data.get("modelVersion"):
        parts.append(f"model: {data['modelVersion']}")
    elif data.get("status"):
        parts.append(f"status: {data['status']}")
    elif data.get("backend"):
        parts.append(f"backend: {data['backend']}")

    data_block = data.get("data")
    if isinstance(data_block, Mapping):
        data_bits: list[str] = []
        wof_dbs = data_block.get("wof_dbs")
        if isinstance(wof_dbs, list):
            data_bits.append(f"{len(wof_dbs)} WOF DBs" if len(wof_dbs) != 1 else "1 WOF DB")
        elif isinstance(wof_dbs, int):
            data_bits.append(f"{wof_dbs} WOF DBs" if wof_dbs != 1 else "1 WOF DB")

        situs = data_block.get("situs_states")
        if isinstance(situs, list) and situs:
            data_bits.append(f"{len(situs)} situs")
        elif isinstance(situs, int) and situs > 0:
            data_bits.append(f"{situs} situs")

        interp = data_block.get("interpolation_states")
        if isinstance(interp, list) and interp:
            data_bits.append(f"{len(interp)} interpolation")
        elif isinstance(interp, int) and interp > 0:
            data_bits.append(f"{interp} interpolation")

        if data_bits:
            parts.append("data: " + ", ".join(data_bits))

    data_versions = data.get("dataVersions")
    if isinstance(data_versions, Mapping) and data_versions:
        parts.append(f"packs: {len(data_versions)}")

    return " — ".join(parts)

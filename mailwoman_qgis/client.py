# SPDX-License-Identifier: GPL-2.0-or-later
"""HTTP client for a Mailwoman API server.

This module does not import QGIS, so it can be tested and reused on its own.
It talks to the native ``/v1`` API that ``mailwoman serve`` exposes.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable, Iterable, Iterator, Sequence

#: The server's default per-request row cap for ``POST /v1/batch``.
DEFAULT_BATCH_SIZE = 500

DEFAULT_ENDPOINT = "http://127.0.0.1:7788"
DEFAULT_TIMEOUT_S = 60.0


class MailwomanError(Exception):
    """A request to the Mailwoman server failed."""

    def __init__(self, message: str, status: int | None = None, detail: str | None = None) -> None:
        super().__init__(message)
        self.status = status
        self.detail = detail

    def __str__(self) -> str:
        parts = [super().__str__()]
        if self.status is not None:
            parts.append(f"(HTTP {self.status})")
        if self.detail:
            parts.append(f"- {self.detail}")
        return " ".join(parts)


@dataclass(frozen=True)
class BatchRow:
    """One row of a batch answer: a geocode result, or the error for that row."""

    input: str
    result: dict[str, Any] | None
    error: str | None


#: Signature of the function that performs one HTTP request.
#: Arguments are (method, url, body or None, timeout). It returns (status, body bytes).
Transport = Callable[[str, str, bytes | None, float], tuple[int, bytes]]


def urllib_transport(method: str, url: str, body: bytes | None, timeout: float) -> tuple[int, bytes]:
    """Send one request with the standard library."""
    headers = {"Accept": "application/json", "User-Agent": "qgis-mailwoman"}
    if body is not None:
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=body, method=method, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as error:
        return error.code, error.read()
    except urllib.error.URLError as error:
        raise MailwomanError(f"Could not reach the Mailwoman server at {url}: {error.reason}") from error
    except TimeoutError as error:
        raise MailwomanError(f"The Mailwoman server at {url} did not answer within {timeout:g} s") from error


def chunked(items: Sequence[str], size: int) -> Iterator[Sequence[str]]:
    """Split ``items`` into consecutive slices of at most ``size``."""
    if size < 1:
        raise ValueError("size must be at least 1")
    for start in range(0, len(items), size):
        yield items[start : start + size]


class MailwomanClient:
    """Client for the native Mailwoman HTTP API."""

    def __init__(
        self,
        endpoint: str = DEFAULT_ENDPOINT,
        timeout: float = DEFAULT_TIMEOUT_S,
        transport: Transport = urllib_transport,
    ) -> None:
        endpoint = endpoint.strip().rstrip("/")
        if not endpoint.startswith(("http://", "https://")):
            raise ValueError(f"The endpoint must start with http:// or https://, got {endpoint!r}")
        self.endpoint = endpoint
        self.timeout = timeout
        self._transport = transport

    # Requests

    def _request(self, method: str, path: str, payload: Any = None) -> Any:
        url = self.endpoint + path
        body = None if payload is None else json.dumps(payload).encode("utf-8")
        status, raw = self._transport(method, url, body, self.timeout)
        try:
            data = json.loads(raw.decode("utf-8")) if raw else None
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise MailwomanError(f"{method} {path} returned a response that is not JSON", status) from error
        if status >= 400:
            message = data.get("error") if isinstance(data, dict) else None
            detail = data.get("detail") if isinstance(data, dict) else None
            raise MailwomanError(message or f"{method} {path} failed", status, detail)
        return data

    def health(self) -> dict[str, Any]:
        """``GET /health``: server status, model and data counts."""
        return self._request("GET", "/health")

    def parse(self, address: str) -> dict[str, Any]:
        """``GET /v1/parse``: split one address into labelled components."""
        query = urllib.parse.urlencode({"address": address})
        return self._request("GET", f"/v1/parse?{query}")

    def geocode(self, address: str) -> dict[str, Any]:
        """``POST /v1/geocode``: geocode one address."""
        return self._request("POST", "/v1/geocode", {"address": address})

    def batch(self, addresses: Sequence[str], input_mode: str | None = None) -> list[BatchRow]:
        """``POST /v1/batch``: geocode up to the server's row cap in one request.

        A row that fails does not fail the others: its ``error`` is set instead of ``result``.
        """
        payload: dict[str, Any] = {"addresses": list(addresses)}
        if input_mode:
            payload["input_mode"] = input_mode
        data = self._request("POST", "/v1/batch", payload)
        results = data.get("results") if isinstance(data, dict) else None
        if not isinstance(results, list) or len(results) != len(addresses):
            raise MailwomanError("POST /v1/batch returned a different number of rows than it was sent")
        rows = []
        for address, item in zip(addresses, results):
            if isinstance(item, dict) and "error" in item and "lat" not in item:
                rows.append(BatchRow(input=address, result=None, error=str(item.get("error"))))
            else:
                rows.append(BatchRow(input=address, result=item, error=None))
        return rows

    def batch_all(
        self,
        addresses: Sequence[str],
        batch_size: int = DEFAULT_BATCH_SIZE,
        input_mode: str | None = None,
        is_canceled: Callable[[], bool] = lambda: False,
    ) -> Iterable[BatchRow]:
        """Geocode any number of addresses, ``batch_size`` per request, in input order."""
        for chunk in chunked(addresses, batch_size):
            if is_canceled():
                return
            yield from self.batch(chunk, input_mode=input_mode)

# SPDX-License-Identifier: GPL-2.0-or-later
"""Persistent keep-alive, thread-safe HTTP client for a Mailwoman API server.

This module does not import QGIS or PyQt so it can be unit-tested and reused
in any Python 3.10+ environment without external pip dependencies.
"""

from __future__ import annotations

import http.client
import json
import logging
import pathlib
import ssl
import threading
import time
import urllib.parse
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

try:
    import urllib3
except ImportError:  # pragma: no cover - stdlib fallback handles environments without urllib3
    urllib3 = None

_LOG = logging.getLogger(__name__)


def _read_plugin_version() -> str:
    meta = pathlib.Path(__file__).resolve().parent / "metadata.txt"
    try:
        for line in meta.read_text(encoding="utf-8").splitlines():
            if line.startswith("version="):
                version = line.split("=", 1)[1].strip()
                if version:
                    return version
    except OSError as exc:
        _LOG.debug("Could not read version from metadata.txt: %s", exc)
    return "2.0.0"


#: Default port for local ``mailwoman serve`` instances.
DEFAULT_PORT = 9895

#: Default server endpoint for local ``mailwoman serve`` instances.
DEFAULT_ENDPOINT = f"http://127.0.0.1:{DEFAULT_PORT}"

#: Server default per-request row cap for ``POST /batch``.
MAX_BATCH_SIZE = 500
DEFAULT_BATCH_SIZE = 100
DEFAULT_CONCURRENCY = 4
DEFAULT_TIMEOUT_S = 30.0
DEFAULT_MAX_RETRIES = 3
DEFAULT_RETRY_BACKOFF_S = 0.25

#: Transient HTTP statuses retried automatically with exponential backoff.
RETRYABLE_STATUSES: frozenset[int] = frozenset({502, 503, 504})

#: Maximum Retry-After delay (seconds) honoured automatically on HTTP 429 rate limits.
MAX_429_RETRY_AFTER_S = 10.0

#: Valid values for the ``input_mode`` wire field.
INPUT_MODES: tuple[str, ...] = ("auto", "formatted", "typed")

#: Valid values for ``POST /geocode`` ``profile``.
GEOCODE_PROFILES: tuple[str, ...] = ("functional", "legal")

#: Valid values for ``POST /geocode`` ``position_preference``.
POSITION_PREFERENCES: tuple[str, ...] = ("auto", "rooftop", "entrance", "parcel", "access")

#: Plugin version read from ``metadata.txt``.
PLUGIN_VERSION = _read_plugin_version()

#: Default User-Agent sent on all requests.
USER_AGENT = f"mailwoman-qgis/{PLUGIN_VERSION}"

# Process-wide capability cache keyed by normalized endpoint URL so short-lived
# clients (such as QGIS Locator keystrokes) do not repeat 404 probes.
# ``_API_PREFIX_CAP`` stores ``""`` for Mailwoman v13+ (unprefixed routes) or
# ``"/v1"`` for older Mailwoman v12.x servers.
_CAP_LOCK = threading.Lock()
_API_PREFIX_CAP: dict[str, str] = {}
_PARSE_BATCH_CAP: dict[str, bool] = {}
_AUTOCOMPLETE_CAP: dict[str, bool] = {}


def clear_capability_cache(endpoint: str | None = None) -> None:
    """Clear cached endpoint capability probes (all endpoints, or one normalized URL)."""
    with _CAP_LOCK:
        if endpoint is None:
            _API_PREFIX_CAP.clear()
            _PARSE_BATCH_CAP.clear()
            _AUTOCOMPLETE_CAP.clear()
        else:
            key = endpoint.strip().rstrip("/")
            _API_PREFIX_CAP.pop(key, None)
            _PARSE_BATCH_CAP.pop(key, None)
            _AUTOCOMPLETE_CAP.pop(key, None)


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
    """One row of a batch answer: a parsed/geocoded dict, or the error for that row."""

    input: str
    result: dict[str, Any] | None
    error: str | None


#: Callable transport interface:
#: (method, url, body_or_none, headers, timeout) -> (status_code, response_body_bytes, response_headers)
Transport = Callable[
    [str, str, bytes | None, Mapping[str, str], float],
    tuple[int, bytes, Mapping[str, str]],
]


class StdlibKeepAliveTransport:
    """Thread-safe HTTP/1.1 keep-alive connection pool using only the Python stdlib.

    Each worker thread maintains persistent ``http.client.HTTPConnection`` /
    ``HTTPSConnection`` instances keyed by ``(scheme, host, port)``. Stale
    keep-alive sockets closed by the peer are transparently re-opened once.
    """

    def __init__(self, ssl_context: ssl.SSLContext | None = None) -> None:
        self._ssl_context = ssl_context or ssl.create_default_context()
        self._local = threading.local()
        self._lock = threading.Lock()
        self._all_connections: list[http.client.HTTPConnection] = []

    def _pool(self) -> dict[tuple[str, str, int], http.client.HTTPConnection]:
        pool = getattr(self._local, "pool", None)
        if pool is None:
            pool = {}
            self._local.pool = pool
        return pool

    def _open(self, scheme: str, host: str, port: int, timeout: float) -> http.client.HTTPConnection:
        if scheme == "https":
            conn: http.client.HTTPConnection = http.client.HTTPSConnection(
                host, port, timeout=timeout, context=self._ssl_context
            )
        else:
            conn = http.client.HTTPConnection(host, port, timeout=timeout)
        with self._lock:
            self._all_connections.append(conn)
        return conn

    def _drop(self, key: tuple[str, str, int]) -> None:
        pool = self._pool()
        conn = pool.pop(key, None)
        if conn is not None:
            try:
                conn.close()
            except OSError as exc:
                _LOG.debug("Ignoring connection close error: %s", exc)
            with self._lock:
                try:
                    self._all_connections.remove(conn)
                except ValueError as exc:
                    _LOG.debug("Connection already removed from pool: %s", exc)

    def _get(self, scheme: str, host: str, port: int, timeout: float) -> http.client.HTTPConnection:
        key = (scheme, host, port)
        pool = self._pool()
        conn = pool.get(key)
        if conn is None:
            conn = self._open(scheme, host, port, timeout)
            pool[key] = conn
        else:
            conn.timeout = timeout
            if conn.sock is not None:
                try:
                    conn.sock.settimeout(timeout)
                except OSError:
                    self._drop(key)
                    conn = self._open(scheme, host, port, timeout)
                    pool[key] = conn
        return conn

    def __call__(
        self,
        method: str,
        url: str,
        body: bytes | None,
        headers: Mapping[str, str],
        timeout: float,
    ) -> tuple[int, bytes, Mapping[str, str]]:
        parsed = urllib.parse.urlsplit(url)
        scheme = parsed.scheme.lower()
        host = parsed.hostname
        if not host:
            raise MailwomanError(f"Invalid URL without hostname: {url!r}")
        port = parsed.port or (443 if scheme == "https" else 80)
        target = parsed.path or "/"
        if parsed.query:
            target = f"{target}?{parsed.query}"
        key = (scheme, host, port)

        req_headers = dict(headers)
        req_headers.setdefault("Connection", "keep-alive")
        if body is not None:
            req_headers.setdefault("Content-Length", str(len(body)))

        # Try once on any existing pooled socket, then reconnect once if the peer closed an idle socket.
        last_error: Exception | None = None
        for attempt in range(2):
            reused = key in self._pool()
            conn = self._get(scheme, host, port, timeout)
            try:
                conn.request(method, target, body=body, headers=req_headers)
                response = conn.getresponse()
                data = response.read()
                resp_headers = {k.lower(): v for k, v in response.getheaders()}
                if response.will_close or resp_headers.get("connection", "").lower() == "close":
                    self._drop(key)
                return response.status, data, resp_headers
            except (
                http.client.RemoteDisconnected,
                http.client.BadStatusLine,
                http.client.CannotSendRequest,
                http.client.ResponseNotReady,
                BrokenPipeError,
                ConnectionResetError,
            ) as error:
                self._drop(key)
                last_error = error
                if reused and attempt == 0:
                    continue
                raise MailwomanError(f"Connection to {url} was closed unexpectedly: {error}") from error
            except TimeoutError as error:
                self._drop(key)
                raise MailwomanError(f"The Mailwoman server at {url} did not answer within {timeout:g} s") from error
            except OSError as error:
                self._drop(key)
                raise MailwomanError(f"Could not reach the Mailwoman server at {url}: {error}") from error
        raise MailwomanError(f"Could not reach the Mailwoman server at {url}: {last_error}")

    def close(self) -> None:
        """Close all pooled connections opened by this transport."""
        with self._lock:
            conns = list(self._all_connections)
            self._all_connections.clear()
        for conn in conns:
            try:
                conn.close()
            except OSError as exc:
                _LOG.debug("Ignoring connection close error during transport teardown: %s", exc)
        pool = getattr(self._local, "pool", None)
        if pool is not None:
            pool.clear()


class Urllib3KeepAliveTransport:
    """Thread-safe keep-alive transport backed by ``urllib3.PoolManager``."""

    def __init__(self, maxsize: int = 16, num_pools: int = 8) -> None:
        if urllib3 is None:  # pragma: no cover
            raise RuntimeError("urllib3 is not available")
        self._pool = urllib3.PoolManager(num_pools=num_pools, maxsize=maxsize, block=False)

    def __call__(
        self,
        method: str,
        url: str,
        body: bytes | None,
        headers: Mapping[str, str],
        timeout: float,
    ) -> tuple[int, bytes, Mapping[str, str]]:
        try:
            response = self._pool.request(
                method,
                url,
                body=body,
                headers=dict(headers),
                timeout=timeout,
                retries=False,
            )
        except urllib3.exceptions.TimeoutError as error:
            raise MailwomanError(f"The Mailwoman server at {url} did not answer within {timeout:g} s") from error
        except urllib3.exceptions.HTTPError as error:
            raise MailwomanError(f"Could not reach the Mailwoman server at {url}: {error}") from error
        resp_headers = {k.lower(): v for k, v in response.headers.items()}
        return int(response.status), bytes(response.data), resp_headers

    def close(self) -> None:
        self._pool.clear()


def create_default_transport(maxsize: int = 16) -> Transport:
    """Create the default thread-safe keep-alive transport.

    Prefers ``urllib3.PoolManager`` when bundled (as in QGIS), with a seamless
    fallback to ``StdlibKeepAliveTransport`` when running in minimal Python environments.
    """
    if urllib3 is not None:
        return Urllib3KeepAliveTransport(maxsize=maxsize)
    return StdlibKeepAliveTransport()


def chunked(items: Sequence[str], size: int) -> Iterator[Sequence[str]]:
    """Split ``items`` into consecutive slices of at most ``size``."""
    if size < 1:
        raise ValueError("size must be at least 1")
    for start in range(0, len(items), size):
        yield items[start : start + size]


def _parse_retry_after(value: str | None) -> float | None:
    if not value:
        return None
    try:
        seconds = float(value.strip())
    except ValueError:
        return None
    return max(0.0, min(seconds, 30.0))


def _is_retryable_429(raw: bytes, retry_after: float | None) -> bool:
    if retry_after is not None and retry_after > MAX_429_RETRY_AFTER_S:
        return False
    if raw:
        try:
            parsed = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            parsed = None
        if isinstance(parsed, dict):
            err_code = str(parsed.get("error") or "").lower()
            if "daily quota" in err_code:
                return False
    return True


class MailwomanClient:
    """Thread-safe persistent keep-alive client for the Mailwoman HTTP API."""

    def __init__(
        self,
        endpoint: str = DEFAULT_ENDPOINT,
        *,
        token: str | None = None,
        headers: Mapping[str, str] | None = None,
        timeout: float = DEFAULT_TIMEOUT_S,
        max_retries: int = DEFAULT_MAX_RETRIES,
        retry_backoff_s: float = DEFAULT_RETRY_BACKOFF_S,
        retry_statuses: frozenset[int] = RETRYABLE_STATUSES,
        transport: Transport | None = None,
        pool_maxsize: int = 16,
    ) -> None:
        endpoint = endpoint.strip().rstrip("/")
        if not endpoint.startswith(("http://", "https://")):
            raise ValueError(f"The endpoint must start with http:// or https://, got {endpoint!r}")
        if timeout <= 0:
            raise ValueError("timeout must be positive")
        if max_retries < 0:
            raise ValueError("max_retries must be non-negative")

        self.endpoint = endpoint
        self.token = token.strip() if token else None
        self.extra_headers = dict(headers) if headers else {}
        self.timeout = float(timeout)
        self.max_retries = int(max_retries)
        self.retry_backoff_s = float(retry_backoff_s)
        self.retry_statuses = frozenset(retry_statuses)
        self._owns_transport = transport is None
        self._transport: Transport = transport if transport is not None else create_default_transport(pool_maxsize)

    def __enter__(self) -> MailwomanClient:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def close(self) -> None:
        """Close pooled connections owned by this client."""
        if self._owns_transport:
            closer = getattr(self._transport, "close", None)
            if callable(closer):
                closer()

    def _build_headers(self, has_body: bool) -> dict[str, str]:
        headers: dict[str, str] = {
            "Accept": "application/json",
            "User-Agent": USER_AGENT,
            "Connection": "keep-alive",
        }
        if has_body:
            headers["Content-Type"] = "application/json"
        if self.extra_headers:
            headers.update(self.extra_headers)
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        return headers

    def _request(self, method: str, path: str, payload: Any = None) -> Any:
        url = self.endpoint + path
        body = None if payload is None else json.dumps(payload, separators=(",", ":")).encode("utf-8")
        headers = self._build_headers(has_body=body is not None)

        attempt = 0
        while True:
            status, raw, resp_headers = self._transport(method, url, body, headers, self.timeout)
            retry_after = _parse_retry_after(resp_headers.get("retry-after"))
            should_retry = attempt < self.max_retries and (
                status in self.retry_statuses or (status == 429 and _is_retryable_429(raw, retry_after))
            )
            if should_retry:
                delay = retry_after if retry_after is not None else self.retry_backoff_s * (2**attempt)
                attempt += 1
                if delay > 0:
                    time.sleep(delay)
                continue
            break

        try:
            data = json.loads(raw.decode("utf-8")) if raw else None
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise MailwomanError(f"{method} {path} returned a response that is not JSON", status) from error

        if status >= 400:
            message = data.get("error") if isinstance(data, dict) else None
            detail = data.get("detail") if isinstance(data, dict) else None
            raise MailwomanError(message or f"{method} {path} failed", status, detail)
        return data

    def _request_api(self, method: str, path: str, payload: Any = None) -> Any:
        """Call a native Mailwoman API route (unprefixed by default, with automatic ``/v1`` fallback for v12.x)."""
        with _CAP_LOCK:
            prefix = _API_PREFIX_CAP.get(self.endpoint)

        if prefix is not None:
            return self._request(method, f"{prefix}{path}", payload)

        try:
            data = self._request(method, path, payload)
            with _CAP_LOCK:
                _API_PREFIX_CAP[self.endpoint] = ""
            return data
        except MailwomanError as error:
            if error.status != 404:
                raise
            # Older Mailwoman v12.x servers mount native routes under /v1.
            data = self._request(method, f"/v1{path}", payload)
            with _CAP_LOCK:
                _API_PREFIX_CAP[self.endpoint] = "/v1"
            return data

    # --- Health ---

    def health(self) -> dict[str, Any]:
        """``GET /health``: server status, model, and runtime metadata."""
        data = self._request("GET", "/health")
        return data if isinstance(data, dict) else {}

    # --- Parsing ---

    def parse(
        self,
        q: str,
        *,
        input_mode: str | None = None,
        debug: bool = False,
    ) -> dict[str, Any]:
        """``POST /parse``: split one address into labelled components."""
        payload: dict[str, Any] = {"address": q}
        if input_mode and input_mode != "auto":
            payload["input_mode"] = input_mode
        if debug:
            payload["debug"] = True
        data = self._request_api("POST", "/parse", payload)
        if not isinstance(data, dict):
            raise MailwomanError("POST /parse returned a non-object JSON payload")
        return data

    def parse_batch(
        self,
        queries: Sequence[str],
        *,
        input_mode: str | None = None,
        is_canceled: Callable[[], bool] | None = None,
    ) -> list[BatchRow]:
        """``POST /parse/batch`` with automatic fallback to ``POST /parse``.

        If the server does not implement ``/parse/batch`` (HTTP 404, 405, or 501),
        the client caches that capability per endpoint and falls back to sequential
        ``POST /parse`` calls over the same keep-alive socket.
        """
        if not queries:
            return []

        with _CAP_LOCK:
            use_batch = _PARSE_BATCH_CAP.get(self.endpoint) is not False

        if use_batch:
            payload: dict[str, Any] = {"addresses": list(queries)}
            if input_mode and input_mode != "auto":
                payload["input_mode"] = input_mode
            try:
                data = self._request_api("POST", "/parse/batch", payload)
                with _CAP_LOCK:
                    _PARSE_BATCH_CAP[self.endpoint] = True
                return self._unpack_batch_rows(queries, data, endpoint="/parse/batch")
            except MailwomanError as error:
                if error.status not in (404, 405, 501):
                    raise
                with _CAP_LOCK:
                    _PARSE_BATCH_CAP[self.endpoint] = False

        rows: list[BatchRow] = []
        for query in queries:
            if is_canceled is not None and is_canceled():
                break
            try:
                parsed = self.parse(query, input_mode=input_mode)
                rows.append(BatchRow(input=query, result=parsed, error=None))
            except MailwomanError as error:
                if error.status is None or error.status in (401, 403):
                    raise
                rows.append(BatchRow(input=query, result=None, error=str(error)))
        return rows

    # --- Forward geocoding ---

    def geocode(
        self,
        q: str,
        *,
        input_mode: str | None = None,
        bias: Sequence[Mapping[str, Any]] | None = None,
        parent: Mapping[str, Any] | None = None,
        include_tree: bool = False,
        outcome_hint: str | None = None,
        outcome_filter: Sequence[str] | None = None,
        include_positions: bool = False,
        position_preference: str | None = None,
        profile: str | None = None,
    ) -> dict[str, Any]:
        """``POST /geocode``: geocode one address to coordinates and components."""
        payload: dict[str, Any] = {"address": q}
        if input_mode and input_mode != "auto":
            payload["input_mode"] = input_mode
        if bias:
            payload["bias"] = [dict(point) for point in bias]
        if parent is not None:
            payload["parent"] = dict(parent)
        if include_tree:
            payload["include_tree"] = True
        if outcome_hint:
            payload["outcome_hint"] = outcome_hint
        if outcome_filter:
            payload["outcome_filter"] = list(outcome_filter)
        if include_positions:
            payload["include_positions"] = True
        if position_preference and position_preference != "auto":
            payload["position_preference"] = position_preference
        if profile and profile != "functional":
            payload["profile"] = profile
        data = self._request_api("POST", "/geocode", payload)
        if not isinstance(data, dict):
            raise MailwomanError("POST /geocode returned a non-object JSON payload")
        return data

    def geocode_batch(
        self,
        queries: Sequence[str],
        *,
        input_mode: str | None = None,
    ) -> list[BatchRow]:
        """``POST /batch``: geocode up to the server's row cap in one request.

        Row-level errors are returned in ``BatchRow.error`` without failing neighbors.
        """
        if not queries:
            return []
        payload: dict[str, Any] = {"addresses": list(queries)}
        if input_mode and input_mode != "auto":
            payload["input_mode"] = input_mode
        data = self._request_api("POST", "/batch", payload)
        return self._unpack_batch_rows(queries, data, endpoint="/batch")

    def batch_all(
        self,
        queries: Sequence[str],
        batch_size: int = DEFAULT_BATCH_SIZE,
        input_mode: str | None = None,
        is_canceled: Callable[[], bool] = lambda: False,
    ) -> Iterable[BatchRow]:
        """Geocode a sequence of queries in ``batch_size`` chunks, yielding in input order."""
        for chunk in chunked(queries, batch_size):
            if is_canceled():
                return
            yield from self.geocode_batch(chunk, input_mode=input_mode)

    # --- Formatting & canonicalization ---

    def format_address(
        self,
        components: Mapping[str, str | Sequence[str]],
        country: str,
        *,
        options: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        """``POST /format``: render parsed components into a postal address and canonical key."""
        clean: dict[str, str | list[str]] = {}
        for key, value in components.items():
            if isinstance(value, str):
                text = value.strip()
                if text:
                    clean[key] = text
            elif isinstance(value, Sequence):
                items = [str(v).strip() for v in value if str(v).strip()]
                if items:
                    clean[key] = items
        payload: dict[str, Any] = {
            "components": clean,
            "country": country.strip().upper(),
        }
        if options:
            payload["options"] = dict(options)
        data = self._request_api("POST", "/format", payload)
        if not isinstance(data, dict):
            raise MailwomanError("POST /format returned a non-object JSON payload")
        return data

    # --- Reverse geocoding ---

    def reverse(
        self,
        lat: float,
        lon: float,
        *,
        layers: Sequence[str] | None = None,
        limit: int | None = None,
    ) -> dict[str, Any]:
        """``GET /reverse``: resolve a WGS 84 ``(lat, lon)`` coordinate to place hierarchy."""
        params: dict[str, str] = {"lat": f"{float(lat):.7f}", "lon": f"{float(lon):.7f}"}
        if layers:
            clean_layers = [layer.strip() for layer in layers if layer.strip()]
            if clean_layers:
                params["layers"] = ",".join(clean_layers)
        if limit is not None and int(limit) > 0:
            params["limit"] = str(int(limit))
        query = urllib.parse.urlencode(params)
        data = self._request_api("GET", f"/reverse?{query}")
        if not isinstance(data, dict):
            raise MailwomanError("GET /reverse returned a non-object JSON payload")
        return data

    # --- Autocomplete (for QGIS Locator bar) ---

    def autocomplete(
        self,
        q: str,
        *,
        limit: int = 8,
        near: tuple[float, float] | None = None,
        zoom: int | None = None,
        country: str | None = None,
    ) -> list[dict[str, Any]]:
        """``GET /v1/autocomplete``: prefix place/address suggestions."""
        trimmed = q.strip()
        if not trimmed:
            return []
        with _CAP_LOCK:
            if _AUTOCOMPLETE_CAP.get(self.endpoint) is False:
                return []

        params: dict[str, str] = {"q": trimmed, "limit": str(max(1, min(10, int(limit))))}
        if near is not None:
            params["near"] = f"{near[0]:.4f},{near[1]:.4f}"
        if zoom is not None:
            params["zoom"] = str(int(round(zoom)))
        if country:
            params["country"] = country.strip().upper()

        query = urllib.parse.urlencode(params)
        try:
            data = self._request("GET", f"/v1/autocomplete?{query}")
        except MailwomanError as error:
            if error.status in (404, 405, 501):
                with _CAP_LOCK:
                    _AUTOCOMPLETE_CAP[self.endpoint] = False
                return []
            raise

        with _CAP_LOCK:
            _AUTOCOMPLETE_CAP[self.endpoint] = True
        suggestions = data.get("suggestions") if isinstance(data, dict) else None
        return [item for item in suggestions if isinstance(item, dict)] if isinstance(suggestions, list) else []

    @staticmethod
    def _unpack_batch_rows(queries: Sequence[str], data: Any, *, endpoint: str) -> list[BatchRow]:
        results = data.get("results") if isinstance(data, dict) else None
        if not isinstance(results, list) or len(results) != len(queries):
            raise MailwomanError(f"POST {endpoint} returned a different number of rows than it was sent")
        rows: list[BatchRow] = []
        for query, item in zip(queries, results, strict=True):
            if (
                isinstance(item, dict)
                and "error" in item
                and item.get("error") is not None
                and "lat" not in item
                and "components" not in item
            ):
                rows.append(BatchRow(input=query, result=None, error=str(item.get("error"))))
            elif isinstance(item, dict):
                rows.append(BatchRow(input=query, result=item, error=None))
            else:
                rows.append(BatchRow(input=query, result=None, error="Invalid row payload"))
        return rows

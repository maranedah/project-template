"""Shared HTTP client for every connector to an external service.

Three cross-cutting concerns, in one place:
- retries with exponential backoff and jitter on 5xx and timeouts;
- an optional token-bucket rate limiter per client;
- translation of httpx errors into ConnectorError, so no httpx exception leaves an adapter.

Synchronous on purpose: the core is sync; async lives only at the FastAPI edge.
Ported from TrazaCard (gestion-tarjetas-gift-card, adapters/connectors/_http.py).
"""

from __future__ import annotations

import threading
import time
from collections.abc import Mapping
from typing import Any, Self

import httpx
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential_jitter

from app.domain.errors import ConnectorError

_RETRYABLE_STATUS = frozenset(range(500, 600))


class _RetryableHttpError(Exception):
    """Internal marker: a transient error that tenacity may retry."""


class TokenBucketRateLimiter:
    """Thread-safe blocking token bucket: `rate` tokens per second, burst `capacity`."""

    __slots__ = ("_capacity", "_lock", "_rate", "_tokens", "_updated")

    def __init__(self, rate: float, capacity: float | None = None) -> None:
        if rate <= 0:
            raise ValueError("rate must be > 0")
        self._rate = rate
        self._capacity = capacity if capacity is not None else rate
        self._tokens = self._capacity
        self._updated = time.monotonic()
        self._lock = threading.Lock()

    def acquire(self) -> None:
        with self._lock:
            while True:
                now = time.monotonic()
                self._tokens = min(self._capacity, self._tokens + (now - self._updated) * self._rate)
                self._updated = now
                if self._tokens >= 1.0:
                    self._tokens -= 1.0
                    return
                time.sleep((1.0 - self._tokens) / self._rate)


class HttpClient:
    """Thin wrapper over httpx.Client: rate limit, retries, error translation.

    `connector_name` names the service in every ConnectorError message.
    """

    def __init__(
        self,
        *,
        connector_name: str,
        base_url: str = "",
        headers: Mapping[str, str] | None = None,
        timeout: float = 10.0,
        max_attempts: int = 3,
        rate_limiter: TokenBucketRateLimiter | None = None,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._name = connector_name
        self._max_attempts = max_attempts
        self._rate_limiter = rate_limiter
        self._client = httpx.Client(
            base_url=base_url, headers=dict(headers or {}), timeout=timeout, transport=transport
        )

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def request(
        self,
        method: str,
        url: str,
        *,
        json: Any | None = None,
        data: Mapping[str, Any] | None = None,
        params: Mapping[str, Any] | None = None,
        headers: Mapping[str, str] | None = None,
        content: bytes | None = None,
        return_4xx: bool = False,
    ) -> httpx.Response:
        """Send one request with rate limit, retries and error translation.

        `return_4xx`: hand a 4xx back to the caller (which maps it to its own domain
        error, e.g. a wrong OTP) instead of raising a generic ConnectorError.
        """

        def _do() -> httpx.Response:
            if self._rate_limiter is not None:
                self._rate_limiter.acquire()
            try:
                resp = self._client.request(
                    method, url, json=json, data=data, content=content, params=params,
                    headers=dict(headers) if headers else None,
                )  # fmt: skip
            except httpx.TimeoutException as exc:
                raise _RetryableHttpError(str(exc)) from exc
            except httpx.HTTPError as exc:
                raise ConnectorError(f"{self._name}: network error on {method} {url}: {exc}") from exc
            if resp.status_code in _RETRYABLE_STATUS:
                raise _RetryableHttpError(f"{self._name}: status {resp.status_code} on {method} {url}")
            return resp

        runner = retry(
            reraise=True,
            stop=stop_after_attempt(self._max_attempts),
            wait=wait_exponential_jitter(initial=0.1, max=2.0),
            retry=retry_if_exception_type(_RetryableHttpError),
        )(_do)
        try:
            resp = runner()
        except _RetryableHttpError as exc:
            raise ConnectorError(f"{self._name}: {self._max_attempts} attempts failed: {exc}") from exc
        if resp.status_code >= 400 and not (return_4xx and resp.status_code < 500):
            raise ConnectorError(
                f"{self._name}: status {resp.status_code} on {method} {url}: {resp.text[:500]}"
            )
        return resp

    def get(self, url: str, **kwargs: Any) -> httpx.Response:
        return self.request("GET", url, **kwargs)

    def post(self, url: str, **kwargs: Any) -> httpx.Response:
        return self.request("POST", url, **kwargs)

    def parse_json(self, resp: httpx.Response) -> dict[str, Any]:
        """Decode a JSON object body, translating failures into ConnectorError."""
        try:
            data = resp.json()
        except ValueError as exc:
            raise ConnectorError(f"{self._name}: response is not valid JSON: {exc}") from exc
        if not isinstance(data, dict):
            raise ConnectorError(f"{self._name}: expected a JSON object, got {type(data).__name__}")
        return data

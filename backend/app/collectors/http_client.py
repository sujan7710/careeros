"""Respectful, rate-limited async HTTP client with robots.txt and bounded retries."""

import asyncio
import ipaddress
import logging
import socket
import time
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

import httpx

from app.collectors.base import (
    AccessRestrictedError,
    CollectorError,
    RateLimitExceededError,
    RobotsDisallowedError,
)

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class RobotsCheckResult:
    allowed: bool
    status: str  # "ALLOWED" | "DISALLOWED" | "UNAVAILABLE" | "BYPASSED_DISABLED"
    robots_url: str
    detail: str | None = None


@dataclass(slots=True)
class SafeFetchResponse:
    url: str
    status_code: int
    content: bytes
    text: str
    content_type: str
    headers: dict[str, str]
    etag: str | None = None
    last_modified: str | None = None
    robots_status: str | None = None
    retries_used: int = 0
    warnings: list[str] = field(default_factory=list)


def validate_public_url(url: str) -> None:
    """Block SSRF against non-HTTP(S) schemes, localhost, private, loopback, or metadata IPs."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https"):
        raise CollectorError(f"Blocked unsupported URL scheme: {parts.scheme!r}")
    host = (parts.hostname or "").strip().lower()
    if not host or host in ("localhost", "127.0.0.1", "0.0.0.0", "::1") or host.endswith((".local", ".internal")):
        raise CollectorError(f"Blocked internal/local URL host: {host!r}")
    try:
        ip = ipaddress.ip_address(host)
        if not ip.is_global:
            raise CollectorError(f"Blocked non-public IP address: {host}")
    except ValueError:
        # Hostname: resolve only if DNS succeeds and verify none resolve to private/loopback/link-local
        try:
            infos = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
            for info in infos:
                resolved = ipaddress.ip_address(info[4][0])
                if not resolved.is_global:
                    raise CollectorError(f"Blocked hostname resolving to non-public IP: {host}")
        except socket.gaierror:
            pass


def _parse_retry_after(header_value: str | None, fallback_seconds: float) -> float:
    if not header_value:
        return fallback_seconds
    try:
        seconds = float(header_value.strip())
        return max(0.0, min(seconds, 120.0))
    except ValueError:
        return fallback_seconds


class SafeHttpClient:
    """HTTPX wrapper enforcing User-Agent, robots.txt, rate delay, and safe retries.

    Never attempts to bypass HTTP 403, authentication, CAPTCHA, or anti-bot gates.
    """

    def __init__(
        self,
        *,
        user_agent: str,
        timeout_seconds: int = 20,
        max_retries: int = 2,
        backoff_base_seconds: float = 1.0,
        request_delay_seconds: float = 1.0,
        respect_robots_txt: bool = True,
        max_bytes: int = 20 * 1024 * 1024,
        transport: httpx.AsyncBaseTransport | None = None,
        sleep_fn: Any = asyncio.sleep,
    ) -> None:
        self.user_agent = user_agent
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries
        self.backoff_base_seconds = backoff_base_seconds
        self.request_delay_seconds = request_delay_seconds
        self.respect_robots_txt = respect_robots_txt
        self.max_bytes = max_bytes
        self.transport = transport
        self._sleep = sleep_fn
        self._robots_cache: dict[str, RobotsCheckResult | tuple[RobotFileParser, str]] = {}
        self._last_request_by_host: dict[str, float] = {}

    def _build_client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            timeout=httpx.Timeout(self.timeout_seconds),
            headers={"User-Agent": self.user_agent},
            follow_redirects=True,
            transport=self.transport,
        )

    async def _apply_rate_delay(self, url: str, delay_override: float | None = None) -> None:
        delay = self.request_delay_seconds if delay_override is None else max(0.0, delay_override)
        if delay <= 0:
            return
        host = urlsplit(url).netloc.lower()
        now = time.monotonic()
        last = self._last_request_by_host.get(host)
        if last is not None:
            remaining = delay - (now - last)
            if remaining > 0:
                await self._sleep(remaining)
        self._last_request_by_host[host] = time.monotonic()

    async def check_robots(
        self, url: str, *, robots_policy_url: str | None = None
    ) -> RobotsCheckResult:
        """Fetch and evaluate robots.txt for the target URL conservatively."""
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        robots_url = robots_policy_url or urljoin(origin + "/", "robots.txt")

        if not self.respect_robots_txt:
            return RobotsCheckResult(
                allowed=True,
                status="BYPASSED_DISABLED",
                robots_url=robots_url,
                detail="robots.txt checking disabled by configuration",
            )

        cached = self._robots_cache.get(robots_url)
        if cached is not None:
            if isinstance(cached, RobotsCheckResult):
                return cached
            parser, cached_url = cached
            allowed = parser.can_fetch(self.user_agent, url)
            return RobotsCheckResult(
                allowed=allowed,
                status="ALLOWED" if allowed else "DISALLOWED",
                robots_url=cached_url,
                detail=None if allowed else "Disallowed by robots.txt rule",
            )

        try:
            async with self._build_client() as client:
                resp = await client.get(robots_url, headers={"Accept": "text/plain,*/*"})
        except httpx.HTTPError as exc:
            # Conservative uncertainty policy: record unavailability and do NOT assume permission.
            result = RobotsCheckResult(
                allowed=False,
                status="UNAVAILABLE",
                robots_url=robots_url,
                detail=f"robots.txt could not be retrieved ({exc.__class__.__name__}); skipping conservatively",
            )
            self._robots_cache[robots_url] = result
            return result

        if resp.status_code == 404:
            # Standard RFC 9309: 404 indicates no robots directives published.
            parser = RobotFileParser()
            parser.parse([])
            self._robots_cache[robots_url] = (parser, robots_url)
            return RobotsCheckResult(
                allowed=True,
                status="ALLOWED",
                robots_url=robots_url,
                detail="No robots.txt found (HTTP 404)",
            )

        if resp.status_code >= 400:
            result = RobotsCheckResult(
                allowed=False,
                status="UNAVAILABLE",
                robots_url=robots_url,
                detail=f"robots.txt returned HTTP {resp.status_code}; skipping conservatively",
            )
            self._robots_cache[robots_url] = result
            return result

        robots_ct = resp.headers.get("content-type", "").split(";", 1)[0].strip().lower()
        if "html" in robots_ct or resp.text.lstrip().lower().startswith(("<!doctype html", "<html")):
            result = RobotsCheckResult(
                allowed=False,
                status="UNAVAILABLE",
                robots_url=robots_url,
                detail="robots.txt returned HTML instead of plain-text directives; treating conservatively",
            )
            self._robots_cache[robots_url] = result
            return result

        parser = RobotFileParser()
        parser.parse(resp.text.splitlines())
        self._robots_cache[robots_url] = (parser, robots_url)
        allowed = parser.can_fetch(self.user_agent, url)
        return RobotsCheckResult(
            allowed=allowed,
            status="ALLOWED" if allowed else "DISALLOWED",
            robots_url=robots_url,
            detail=None if allowed else "Disallowed by robots.txt rule",
        )

    async def get(
        self,
        url: str,
        *,
        accept: str = "*/*",
        check_robots_txt: bool = True,
        robots_policy_url: str | None = None,
        delay_seconds: float | None = None,
        extra_headers: dict[str, str] | None = None,
    ) -> SafeFetchResponse:
        """Perform a safe GET request with SSRF guard, robots check, rate limiting, and bounded retries."""
        if self.transport is None:
            validate_public_url(url)
        warnings: list[str] = []
        robots_status: str | None = None

        if check_robots_txt and self.respect_robots_txt:
            robots_res = await self.check_robots(url, robots_policy_url=robots_policy_url)
            robots_status = robots_res.status
            if not robots_res.allowed:
                raise RobotsDisallowedError(
                    robots_res.detail or f"Blocked by robots.txt: {url}",
                    http_status=None,
                )

        headers = {"Accept": accept}
        if extra_headers:
            headers.update(extra_headers)

        attempt = 0
        while True:
            await self._apply_rate_delay(url, delay_override=delay_seconds)
            try:
                async with self._build_client() as client:
                    response = await client.get(url, headers=headers)
            except httpx.TimeoutException as exc:
                if attempt < self.max_retries:
                    backoff = self.backoff_base_seconds * (2**attempt)
                    warnings.append(f"Timeout on attempt {attempt + 1}; retrying in {backoff:.1f}s")
                    attempt += 1
                    await self._sleep(backoff)
                    continue
                raise CollectorError(f"Request timed out after {attempt + 1} attempts: {exc}") from exc
            except httpx.RequestError as exc:
                if attempt < self.max_retries:
                    backoff = self.backoff_base_seconds * (2**attempt)
                    warnings.append(
                        f"Network error ({exc.__class__.__name__}) on attempt {attempt + 1}; retrying in {backoff:.1f}s"
                    )
                    attempt += 1
                    await self._sleep(backoff)
                    continue
                raise CollectorError(f"Network request failed: {exc}") from exc

            status = response.status_code

            if status in (401, 403):
                raise AccessRestrictedError(
                    f"Access restricted (HTTP {status}) at {url}. Not bypassing restrictions.",
                    http_status=status,
                )

            if status == 429:
                retry_after = _parse_retry_after(
                    response.headers.get("retry-after"),
                    self.backoff_base_seconds * (2**attempt),
                )
                if attempt < self.max_retries:
                    warnings.append(f"HTTP 429 rate limited; honoring retry wait of {retry_after:.1f}s")
                    attempt += 1
                    await self._sleep(retry_after)
                    continue
                raise RateLimitExceededError(
                    f"HTTP 429 rate limit exceeded after {attempt + 1} attempts at {url}",
                    http_status=429,
                )

            if 500 <= status < 600:
                if attempt < self.max_retries:
                    backoff = self.backoff_base_seconds * (2**attempt)
                    warnings.append(f"Server error HTTP {status}; retrying in {backoff:.1f}s")
                    attempt += 1
                    await self._sleep(backoff)
                    continue
                raise CollectorError(
                    f"Server returned HTTP {status} after {attempt + 1} attempts at {url}",
                    http_status=status,
                )

            if status >= 400:
                raise CollectorError(
                    f"HTTP {status} returned from {url}",
                    http_status=status,
                )

            # Defense-in-depth: validate final URL after redirects against SSRF rules
            if self.transport is None:
                validate_public_url(str(response.url))

            content = response.content
            if len(content) > self.max_bytes:
                raise CollectorError(
                    f"Response size ({len(content)} bytes) exceeded configured limit ({self.max_bytes} bytes).",
                    http_status=status,
                )

            return SafeFetchResponse(
                url=str(response.url),
                status_code=status,
                content=content,
                text=response.text,
                content_type=response.headers.get("content-type", "application/octet-stream"),
                headers={k.lower(): v for k, v in response.headers.items()},
                etag=response.headers.get("etag"),
                last_modified=response.headers.get("last-modified"),
                robots_status=robots_status,
                retries_used=attempt,
                warnings=warnings,
            )


"""Tests for SafeHttpClient: robots.txt, timeout, HTTP 429, 403, and retry behavior."""

import httpx
import pytest

from app.collectors.base import (
    AccessRestrictedError,
    CollectorError,
    RateLimitExceededError,
    RobotsDisallowedError,
)
from app.collectors.http_client import SafeHttpClient


async def _noop_sleep(_seconds: float) -> None:
    return None


@pytest.mark.asyncio
async def test_robots_txt_allowed_path() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nAllow: /public/\nDisallow: /private/\n")
        return httpx.Response(200, text="<html>ok</html>", headers={"content-type": "text/html"})

    client = SafeHttpClient(
        user_agent="CAREEROS-Test/1.0",
        transport=httpx.MockTransport(handler),
        request_delay_seconds=0,
        sleep_fn=_noop_sleep,
    )
    resp = await client.get("https://example.gov.in/public/notices")
    assert resp.status_code == 200
    assert resp.robots_status == "ALLOWED"


@pytest.mark.asyncio
async def test_robots_txt_disallowed_path() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /restricted/\n")
        return httpx.Response(200, text="should never reach")

    client = SafeHttpClient(
        user_agent="CAREEROS-Test/1.0",
        transport=httpx.MockTransport(handler),
        request_delay_seconds=0,
        sleep_fn=_noop_sleep,
    )
    with pytest.raises(RobotsDisallowedError):
        await client.get("https://example.gov.in/restricted/page")


@pytest.mark.asyncio
async def test_http_timeout_retries_then_raises() -> None:
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        raise httpx.ReadTimeout("simulated timeout", request=request)

    client = SafeHttpClient(
        user_agent="CAREEROS-Test/1.0",
        max_retries=2,
        backoff_base_seconds=0.1,
        request_delay_seconds=0,
        respect_robots_txt=False,
        transport=httpx.MockTransport(handler),
        sleep_fn=_noop_sleep,
    )
    with pytest.raises(CollectorError, match="timed out"):
        await client.get("https://example.com/slow", check_robots_txt=False)
    assert attempts == 3


@pytest.mark.asyncio
async def test_http_429_honors_retry_after_and_succeeds() -> None:
    calls = 0
    waits: list[float] = []

    async def record_sleep(seconds: float) -> None:
        waits.append(seconds)

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls == 1:
            return httpx.Response(429, headers={"Retry-After": "3"})
        return httpx.Response(200, text='{"jobs": []}', headers={"content-type": "application/json"})

    client = SafeHttpClient(
        user_agent="CAREEROS-Test/1.0",
        max_retries=2,
        request_delay_seconds=0,
        respect_robots_txt=False,
        transport=httpx.MockTransport(handler),
        sleep_fn=record_sleep,
    )
    resp = await client.get("https://example.com/jobs", check_robots_txt=False)
    assert resp.status_code == 200
    assert calls == 2
    assert waits == [3.0]
    assert any("429" in w for w in resp.warnings)


@pytest.mark.asyncio
async def test_http_429_exhausted_raises_rate_limit_error() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, headers={"Retry-After": "1"})

    client = SafeHttpClient(
        user_agent="CAREEROS-Test/1.0",
        max_retries=1,
        request_delay_seconds=0,
        respect_robots_txt=False,
        transport=httpx.MockTransport(handler),
        sleep_fn=_noop_sleep,
    )
    with pytest.raises(RateLimitExceededError) as exc:
        await client.get("https://example.com/jobs", check_robots_txt=False)
    assert exc.value.http_status == 429


@pytest.mark.asyncio
async def test_http_403_not_retried_or_bypassed() -> None:
    calls = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(403, text="Forbidden")

    client = SafeHttpClient(
        user_agent="CAREEROS-Test/1.0",
        max_retries=3,
        request_delay_seconds=0,
        respect_robots_txt=False,
        transport=httpx.MockTransport(handler),
        sleep_fn=_noop_sleep,
    )
    with pytest.raises(AccessRestrictedError) as exc:
        await client.get("https://example.com/protected", check_robots_txt=False)
    assert exc.value.http_status == 403
    assert calls == 1


@pytest.mark.asyncio
async def test_5xx_retries_with_exponential_backoff_and_recovers() -> None:
    calls = 0
    waits: list[float] = []

    async def record_sleep(seconds: float) -> None:
        waits.append(seconds)

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if calls <= 2:
            return httpx.Response(503, text="Unavailable")
        return httpx.Response(200, text="recovered")

    client = SafeHttpClient(
        user_agent="CAREEROS-Test/1.0",
        max_retries=2,
        backoff_base_seconds=1.0,
        request_delay_seconds=0,
        respect_robots_txt=False,
        transport=httpx.MockTransport(handler),
        sleep_fn=record_sleep,
    )
    resp = await client.get("https://example.com/flaky", check_robots_txt=False)
    assert resp.status_code == 200
    assert resp.retries_used == 2
    assert waits == [1.0, 2.0]


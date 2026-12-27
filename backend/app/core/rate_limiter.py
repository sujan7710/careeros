"""Atomic Redis-backed sliding-window login rate limiter using Lua scripts.

Failure policy:
- In production/staging (`fail_closed=True`), if Redis is unreachable, raises
  `RateLimiterUnavailableError` so the login endpoint returns HTTP 503 rather
  than silently disabling brute-force protection.
- In development/test (`fail_closed=False`), falls back to a thread-safe
  in-memory limiter so unit tests can run without a Redis dependency.
"""

import logging
import time
import uuid
from typing import Any

import redis
from redis.exceptions import RedisError

from app.core.security import LoginRateLimiter, login_rate_limiter as _shared_fallback_limiter

logger = logging.getLogger(__name__)

# Atomically prune expired entries and check current window count + retry-after seconds.
_CHECK_LUA = """
local key = KEYS[1]
local now = tonumber(ARGV[1])
local window = tonumber(ARGV[2])
local max_attempts = tonumber(ARGV[3])
local cutoff = now - window

redis.call('ZREMRANGEBYSCORE', key, '-inf', cutoff)
local count = redis.call('ZCARD', key)
if count >= max_attempts then
    local oldest = redis.call('ZRANGE', key, 0, 0, 'WITHSCORES')
    local retry = math.max(1, math.ceil(window - (now - tonumber(oldest[2]))))
    return {0, retry}
end
return {1, 0}
"""

# Atomically prune expired entries, append failure event, and refresh TTL.
_RECORD_LUA = """
local key = KEYS[1]
local now = tonumber(ARGV[1])
local window = tonumber(ARGV[2])
local member = ARGV[3]
local cutoff = now - window

redis.call('ZREMRANGEBYSCORE', key, '-inf', cutoff)
redis.call('ZADD', key, now, member)
redis.call('EXPIRE', key, math.ceil(window) + 1)
return redis.call('ZCARD', key)
"""


class RateLimiterUnavailableError(RuntimeError):
    """Raised when Redis is unavailable under a fail-closed security policy."""


class RedisLoginRateLimiter:
    """Sliding-window brute-force limiter shared atomically across workers via Redis."""

    def __init__(
        self,
        *,
        redis_url: str,
        max_attempts: int = 5,
        window_seconds: int = 300,
        fail_closed: bool = False,
        key_prefix: str = "careeros:auth:rl:",
        redis_client: Any = None,
    ) -> None:
        self.redis_url = redis_url
        self.max_attempts = max_attempts
        self.window_seconds = window_seconds
        self.fail_closed = fail_closed
        self.key_prefix = key_prefix
        self._client = redis_client
        self._fallback: LoginRateLimiter = _shared_fallback_limiter

    def _get_client(self) -> Any:
        if self._client is None:
            self._client = redis.from_url(
                self.redis_url,
                socket_connect_timeout=1.5,
                socket_timeout=1.5,
                decode_responses=True,
            )
        return self._client

    def _namespaced(self, key: str) -> str:
        return f"{self.key_prefix}{key}"

    def _sync_fallback_config(self) -> None:
        self._fallback.max_attempts = self.max_attempts
        self._fallback.window_seconds = self.window_seconds

    def check_allowed(self, key: str) -> tuple[bool, int]:
        now = time.time()
        try:
            client = self._get_client()
            res = client.eval(
                _CHECK_LUA,
                1,
                self._namespaced(key),
                now,
                self.window_seconds,
                self.max_attempts,
            )
            return bool(int(res[0])), int(res[1])
        except RedisError as exc:
            if self.fail_closed:
                logger.error("Redis rate limiter unavailable (fail-closed): %s", exc.__class__.__name__)
                raise RateLimiterUnavailableError(
                    "Authentication rate limiter is temporarily unavailable."
                ) from exc
            logger.warning("Redis unavailable; using dev/test in-memory limiter fallback.")
            self._sync_fallback_config()
            return self._fallback.check_allowed(key)

    def record_failure(self, key: str) -> None:
        now = time.time()
        member = f"{now}:{uuid.uuid4().hex}"
        try:
            client = self._get_client()
            client.eval(_RECORD_LUA, 1, self._namespaced(key), now, self.window_seconds, member)
        except RedisError as exc:
            if self.fail_closed:
                raise RateLimiterUnavailableError(
                    "Authentication rate limiter is temporarily unavailable."
                ) from exc
            self._sync_fallback_config()
            self._fallback.record_failure(key)

    def reset(self, key: str) -> None:
        try:
            client = self._get_client()
            client.delete(self._namespaced(key))
        except RedisError:
            if not self.fail_closed:
                self._fallback.reset(key)

"""A small, dependency-light rate limiter.

Fixed-window counter in Redis, keyed by client IP, shared across all worker
processes. It **fails open**: any Redis problem (unreachable, auth, timeout)
logs a warning and allows the request — a rate-limit store outage must never
take the API down. Disabled entirely when ``RATE_LIMIT_PER_MINUTE`` is 0.
"""
import logging
import time

import redis.asyncio as aioredis
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

logger = logging.getLogger(__name__)

# Probes must never be rate limited (orchestrators poll them frequently).
_EXEMPT_PATHS = {"/health", "/readyz"}


class RateLimitMiddleware(BaseHTTPMiddleware):
    def __init__(self, app, redis_url: str, limit_per_minute: int):
        super().__init__(app)
        self.limit = limit_per_minute
        self.window = 60
        try:
            self._redis = aioredis.from_url(redis_url)
        except Exception as e:  # pragma: no cover - construction rarely fails
            logger.warning(f"Rate limiter disabled (Redis init failed): {e}")
            self._redis = None

    async def dispatch(self, request: Request, call_next):
        if self._redis is None or request.url.path in _EXEMPT_PATHS:
            return await call_next(request)

        try:
            ip = request.client.host if request.client else "unknown"
            bucket = int(time.time()) // self.window
            key = f"ratelimit:{ip}:{bucket}"
            count = await self._redis.incr(key)
            if count == 1:
                await self._redis.expire(key, self.window)
            if count > self.limit:
                return JSONResponse(
                    {"detail": "Rate limit exceeded. Try again shortly."},
                    status_code=429,
                )
        except Exception as e:
            # Fail open — never let a rate-limit store problem break the API.
            logger.warning(f"Rate limit check failed; allowing request: {e}")

        return await call_next(request)

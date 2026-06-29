"""Authentication helpers for the management API and internal webhooks.

The management endpoints (leads, calls, tracking, transition rules) are guarded
by a shared API key sent in the ``X-API-Key`` header. Webhooks keep their own
``X-Webhook-Secret`` (see ``app.routers.webhooks``). Both fail **closed**: if the
relevant secret is not configured, requests are rejected in production and
allowed only when ``DEBUG`` is true (local-dev convenience).
"""
import hmac
import logging

from fastapi import HTTPException, Security, status
from fastapi.security import APIKeyHeader

from app.config import settings

logger = logging.getLogger(__name__)

_api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def constant_time_eq(a: str | None, b: str | None) -> bool:
    """Constant-time string compare that is safe against timing oracles."""
    if not a or not b:
        return False
    return hmac.compare_digest(a, b)


async def require_api_key(api_key: str | None = Security(_api_key_header)) -> None:
    """Authenticate a management API request via the ``X-API-Key`` header."""
    if not settings.api_key:
        if settings.debug:
            return
        logger.error("API_KEY is not configured; rejecting request. Set API_KEY.")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Server authentication is not configured.",
        )
    if not constant_time_eq(api_key, settings.api_key):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing API key.",
        )

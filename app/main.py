import logging
import uuid
from contextlib import asynccontextmanager
from contextvars import ContextVar

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.config import settings
from app.database import engine
from app.routers import leads, calls, webhooks, tracking, transition_rules, dashboard
from app.security import require_api_key
from app.services.ami import connect_ami, disconnect_ami

# Correlates a single request across its log lines (request → worker handoff is
# logged with this id so a lead can be traced end-to-end). Defaults to "-" for
# logs emitted outside a request (startup, beat ticks).
request_id_var: ContextVar[str] = ContextVar("request_id", default="-")


class _RequestIdFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id_var.get()
        return True


logging.basicConfig(
    level=logging.DEBUG if settings.debug else logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s [%(request_id)s]: %(message)s",
)
for _handler in logging.getLogger().handlers:
    _handler.addFilter(_RequestIdFilter())
logger = logging.getLogger(__name__)

# Error tracking — no-op unless SENTRY_DSN is configured.
if settings.sentry_dsn:
    import sentry_sdk

    sentry_sdk.init(dsn=settings.sentry_dsn, traces_sample_rate=0.0)
    logger.info("Sentry error tracking enabled.")


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Connecting to Asterisk AMI...")
    try:
        await connect_ami()
        logger.info("AMI connected.")
    except Exception as e:
        # Don't make AMI a hard startup dependency — tasks reconnect lazily.
        logger.warning(f"AMI not reachable at startup ({e}); will reconnect on demand.")
    yield
    await disconnect_ami()
    logger.info("AMI disconnected.")


# Interactive docs are exposed only in DEBUG mode.
_docs = "/docs" if settings.debug else None
_redoc = "/redoc" if settings.debug else None
_openapi = "/openapi.json" if settings.debug else None

app = FastAPI(
    title="Telephony Platform API",
    description="Unified telephony platform — call and lead management",
    version="1.0.0",
    lifespan=lifespan,
    docs_url=_docs,
    redoc_url=_redoc,
    openapi_url=_openapi,
)

# Rate limiting (Redis-backed, shared across worker processes; fails open).
if settings.rate_limit_per_minute > 0:
    from app.ratelimit import RateLimitMiddleware

    app.add_middleware(
        RateLimitMiddleware,
        redis_url=settings.redis_url,
        limit_per_minute=settings.rate_limit_per_minute,
    )

# CORS — locked down by default; opt in via CORS_ORIGINS (comma-separated).
_origins = [o.strip() for o in settings.cors_origins.split(",") if o.strip()]
if _origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )


# Registered last so it is the OUTERMOST middleware — every request (including
# rate-limited / CORS-rejected ones) gets a request id in its logs and response.
@app.middleware("http")
async def request_id_middleware(request: Request, call_next):
    """Honor an inbound X-Request-ID (e.g. from nginx) or mint one, expose it to
    logs via request_id_var, and echo it back on the response."""
    rid = request.headers.get("X-Request-ID") or uuid.uuid4().hex
    token = request_id_var.set(rid)
    try:
        response = await call_next(request)
    finally:
        request_id_var.reset(token)
    response.headers["X-Request-ID"] = rid
    return response


# Management endpoints require the X-API-Key header. Webhooks authenticate
# separately via their own shared secret (see app.routers.webhooks).
_protected = [Depends(require_api_key)]
app.include_router(leads.router, dependencies=_protected)
app.include_router(calls.router, dependencies=_protected)
app.include_router(webhooks.router)
app.include_router(tracking.router, dependencies=_protected)
app.include_router(transition_rules.router, dependencies=_protected)
# Dashboard page is public HTML (carries no data); it fetches the protected
# JSON endpoints client-side with the operator's API key.
app.include_router(dashboard.router)


@app.get("/health")
async def health():
    """Liveness probe — process is up."""
    return {"status": "ok"}


@app.get("/readyz")
async def readyz():
    """Readiness probe — dependencies (DB, Redis) are reachable."""
    import redis.asyncio as aioredis
    from fastapi import status as http_status
    from fastapi.responses import JSONResponse

    checks = {"database": False, "redis": False}
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        checks["database"] = True
    except Exception as e:
        logger.warning(f"readiness: database check failed: {e}")
    try:
        client = aioredis.from_url(settings.redis_url)
        await client.ping()
        await client.aclose()
        checks["redis"] = True
    except Exception as e:
        logger.warning(f"readiness: redis check failed: {e}")

    ready = all(checks.values())
    return JSONResponse(
        content={"ready": ready, **checks},
        status_code=http_status.HTTP_200_OK if ready else http_status.HTTP_503_SERVICE_UNAVAILABLE,
    )

from functools import lru_cache

from pydantic_settings import BaseSettings
from pydantic import ConfigDict


class Settings(BaseSettings):
    model_config = ConfigDict(env_file=".env", extra="ignore")

    database_url: str
    # SQLAlchemy connection pool tuning. Sized to worker concurrency; a stale
    # connection (closed by Postgres after an idle window) is detected and
    # replaced by pool_pre_ping rather than surfacing as an InterfaceError.
    db_pool_size: int = 10
    db_max_overflow: int = 20
    db_pool_recycle: int = 1800  # seconds; recycle connections before Postgres drops them
    redis_url: str = "redis://redis:6379/0"
    ami_host: str = "asterisk"
    ami_port: int = 5038
    ami_username: str = "fastapi"
    ami_secret: str = ""  # REQUIRED: set via AMI_SECRET env var
    debug: bool = False

    # Bitrix24 integration
    # Format: https://your-domain.bitrix24.ru/rest/1/webhook_token/
    bitrix_webhook_url: str = ""
    bitrix_user_id: str = "1"

    # WhatsApp Business API (Meta Cloud API)
    whatsapp_token: str = ""
    whatsapp_phone_id: str = ""
    whatsapp_from_number: str = ""

    # Telegram Bot for supervisor alerts
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""

    # Webhook security: shared secret for internal webhook calls
    # Set this to a random string and configure the same in Asterisk AGI/ARI
    webhook_secret: str = ""

    # Management API auth: shared secret sent in the X-API-Key header.
    # Required in production (DEBUG=false); when empty in DEBUG mode auth is
    # skipped for local development.
    api_key: str = ""

    # Bitrix24 outgoing-webhook auth: the application_token Bitrix includes in
    # the event payload's `auth` block. Required in production.
    bitrix_application_token: str = ""

    # CORS: comma-separated list of allowed origins for browser clients.
    # Empty = no cross-origin access (default; safe for a backend service).
    cors_origins: str = ""

    # Rate limiting: max requests per client IP per minute (0 = disabled).
    # Fails open if Redis is unavailable.
    rate_limit_per_minute: int = 300

    # Sentry DSN for error tracking (optional; disabled when empty).
    sentry_dsn: str = ""


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()

from contextlib import asynccontextmanager
from fastapi import FastAPI
from app.routers import leads, calls, webhooks, tracking
from app.services.ami import connect_ami, disconnect_ami
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("Connecting to Asterisk AMI...")
    await connect_ami()
    logger.info("AMI connected.")
    yield
    await disconnect_ami()
    logger.info("AMI disconnected.")


app = FastAPI(
    title="Telephony Platform API",
    description="Unified telephony platform — call and lead management",
    version="1.0.0",
    lifespan=lifespan,
)

app.include_router(leads.router)
app.include_router(calls.router)
app.include_router(webhooks.router)
app.include_router(tracking.router)


@app.get("/health")
async def health():
    return {"status": "ok"}

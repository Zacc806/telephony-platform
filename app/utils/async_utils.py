import asyncio

from app.database import engine


def run_async(coro):
    """Run an async coroutine from a synchronous Celery task worker.

    Each call uses a fresh event loop. asyncpg connections are bound to the
    loop that created them, but the module-global engine pool outlives any
    single loop — so a connection pooled by one task would be handed to the
    next task's new loop and raise "another operation is in progress". Dispose
    the pool inside this loop (before closing it) so no connection survives it.
    """
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        try:
            loop.run_until_complete(engine.dispose())
        finally:
            loop.close()

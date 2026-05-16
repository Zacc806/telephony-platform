import asyncio


def run_async(coro):
    """Run an async coroutine from a synchronous Celery task worker."""
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()

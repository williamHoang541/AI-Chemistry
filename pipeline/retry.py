import asyncio, logging
from functools import wraps

logger = logging.getLogger(__name__)

def with_retry(max_attempts=3, base_delay=2.0):
    def decorator(func):
        @wraps(func)
        async def wrapper(*args, **kwargs):
            last_exc = None
            for attempt in range(1, max_attempts+1):
                try: return await func(*args, **kwargs)
                except Exception as e:
                    last_exc = e
                    if attempt == max_attempts: raise
                    delay = base_delay * (2**(attempt-1))
                    logger.warning(f"{func.__name__} attempt {attempt} failed: {e}. Retry in {delay:.1f}s")
                    await asyncio.sleep(delay)
            raise last_exc
        return wrapper
    return decorator
import asyncio
import time
import logging

logger = logging.getLogger(__name__)


class RateLimiter:
    """Google API呼び出しのレートリミッター"""

    _instance = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._last_call = 0
            cls._instance._lock = asyncio.Lock()
        return cls._instance

    async def wait(self, min_interval: float = 3.0):
        """最後のAPI呼び出しから指定秒数経過するまで待機"""
        async with self._lock:
            now = time.time()
            elapsed = now - self._last_call
            if elapsed < min_interval:
                wait_time = min_interval - elapsed
                logger.debug(f"Rate limiter: waiting {wait_time:.2f}s")
                await asyncio.sleep(wait_time)
            self._last_call = time.time()


rate_limiter = RateLimiter()

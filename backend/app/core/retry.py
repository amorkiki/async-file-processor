from __future__ import annotations

import asyncio
import random
from app.core.sqlstate import DISPOSITION, sqlstate_of
from app.core.config import (
    RETRY_BASE_SECONDS,
    RETRY_MAX_DELAY,
    RETRY_MAX_ATTEMPTS,
    JITTER,
)

# 没有 SQLSTATE 的错误（网络/超时类）靠这个兜底
RETRIABLE_EXCEPTIONS = (TimeoutError, ConnectionError, asyncio.TimeoutError)


class RetryPolicy:
    def __init__(self): ...

    @property
    def max_attempts(self) -> int:
        return RETRY_MAX_ATTEMPTS

    def is_retriable(self, exc: Exception) -> bool:
        code = sqlstate_of(exc)
        if code:
            return DISPOSITION.get(code[:2]) == "retry"
        return isinstance(exc, RETRIABLE_EXCEPTIONS)

    def backoff_delay(
        self,
        attempt: int,
    ) -> float:
        """第 attempt 次失败后，该等多少秒。"""
        raw = min(RETRY_BASE_SECONDS * 2 ** (attempt - 1), RETRY_MAX_DELAY)
        return raw * random.uniform(1 - JITTER, 1 + JITTER)

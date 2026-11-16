from __future__ import annotations

import asyncio
import random
from app.core.sqlstate import DISPOSITION, sqlstate_of
from app.core.config import RETRY_BASE_SECONDS, RETRY_MAX_DELAY

# 没有 SQLSTATE 的错误（网络/超时类）靠这个兜底
RETRIABLE_EXCEPTIONS = (TimeoutError, ConnectionError, asyncio.TimeoutError)


def is_retriable(exc: Exception) -> bool:
    code = sqlstate_of(exc)
    if code:
        return DISPOSITION.get(code[:2]) == "retry"
    return isinstance(exc, RETRIABLE_EXCEPTIONS)


def backoff_delay(
    attempt: int,
    base: int = RETRY_BASE_SECONDS,
    max_delay: int = RETRY_MAX_DELAY,
    jitter: float = 0.5,
) -> float:
    """第 attempt 次失败后，该等多少秒。"""
    raw = min(base * 2 ** (attempt - 1), max_delay)
    return raw * random.uniform(1 - jitter, 1 + jitter)

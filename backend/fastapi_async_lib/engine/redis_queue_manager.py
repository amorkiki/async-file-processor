import asyncio
import json
import logging
from redis.asyncio import Redis
from types import SimpleNamespace
from typing import TypeVar, Generic
from ..schemas.base_task import BaseTask

T = TypeVar("T", bound=BaseTask)

logger = logging.getLogger(__name__)


class RedisQueueManager(Generic[T]):
    """Redis 版队列：取走不删，进 processing；确认后才删。"""

    def __init__(self, url: str, block_seconds: int = 1) -> None:
        self._redis = Redis.from_url(url, decode_responses=True)
        self._block = block_seconds
        self._queue_key = "queue:tasks"
        self._processing_key = "queue:processing"

    def _payload(self, task) -> str:
        return json.dumps(
            {"id": str(task.id), "tenant_id": str(task.tenant_id)}, ensure_ascii=False
        )

    async def put(self, task: T) -> None:
        await self._redis.lpush(self._queue_key, self._payload(task))

    async def get(self) -> T:
        while True:
            raw = await self._redis.blmove(
                self._queue_key, self._processing_key, self._block, "RIGHT", "LEFT"
            )
            if raw is None:
                raise asyncio.TimeoutError
            try:
                data = json.loads(raw)
                task_id = data["id"]
                tenant_id = data["tenant_id"]
            except (json.JSONDecodeError, KeyError, TypeError) as e:
                # 毒消息：记日志 + 从在途删掉（丢弃），绝不交给 worker
                logger.error("丢弃无法解析的队列消息: %r (原因: %s)", raw, e)
                await self._redis.lrem(self._processing_key, 1, raw)  # ← 用原始串删
                continue
            return SimpleNamespace(id=task_id, tenant_id=tenant_id)

    async def task_done(self, task: T) -> None:
        await self._redis.lrem(self._processing_key, 1, self._payload(task))

    async def length(self) -> int:
        return int(await self._redis.llen(self._queue_key))

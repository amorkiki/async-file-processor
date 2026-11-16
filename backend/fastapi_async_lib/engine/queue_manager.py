import asyncio
from typing import TypeVar, Generic
from ..schemas.base_task import BaseTask

T = TypeVar("T", bound=BaseTask)


class QueueManager(Generic[T]):
    def __init__(self):
        self._queue: asyncio.Queue[T] = asyncio.Queue()  # ← 进程内的 asyncio.Queue

    async def put(self, task: T) -> None:
        await self._queue.put(task)

    async def get(self) -> T:
        return await self._queue.get()

    async def task_done(self, task: T | None = None) -> None:
        self._queue.task_done()

    async def length(self) -> int:
        return self._queue.qsize()

    def empty(self) -> bool:
        return self._queue.empty()

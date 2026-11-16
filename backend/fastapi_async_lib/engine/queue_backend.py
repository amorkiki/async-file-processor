from typing import Optional, Protocol, TypeVar
from ..schemas.base_task import BaseTask

T = TypeVar("T", bound=BaseTask)


class QueueBackend(Protocol[T]):
    """
    队列类型（协议）

    引擎层只依赖这个协议，不依赖具体的 Queue 类型。
    使用的队列需要实现这个协议。
    """

    async def put(self, task: BaseTask) -> None:
        """入队（引擎层调用）"""
        ...

    async def get(self, task: BaseTask, message: Optional[BaseTask] = None) -> T:
        """出队（引擎层调用）"""
        ...

    async def task_done(
        self, task: BaseTask, message: Optional[BaseTask] = None
    ) -> None:
        """结束任务（引擎层调用）"""
        ...

    async def length(self) -> int:
        """当前积压任务数（引擎/入口用于限流）"""
        ...

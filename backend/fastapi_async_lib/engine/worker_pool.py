import asyncio
import logging
from typing import List, Callable, Optional
from sqlalchemy.orm import Session
from .worker import Worker, TaskRunner
from .queue_backend import QueueBackend
from ..schemas.protocols import LeaseRegistryProtocol, RetryPolicyProtocol

logger = logging.getLogger(__name__)


class WorkerPool:

    def __init__(
        self,
        *,
        queue_manager: QueueBackend,
        session_factory: Callable[[], Session],
        admin_session_factory: Callable[[], Session],
        task_runner: TaskRunner,
        worker_count: int = 3,
        model_class: Optional[type] = None,
        adapter_factory: Optional[Callable] = None,
        lease_registry: LeaseRegistryProtocol,
        retry_policy: RetryPolicyProtocol,
        process_id: str,
        on_task_finished: Optional[Callable[[str], None]] = None,
    ):
        self.queue_manager = queue_manager
        self.session_factory = session_factory
        self.admin_session_factory = admin_session_factory
        self.task_runner = task_runner
        self.worker_count = worker_count
        self.model_class = model_class
        self.adapter_factory = adapter_factory
        self.lease_registry = lease_registry
        self.process_id = process_id
        self.retry_policy = retry_policy
        self._workers: List[asyncio.Task] = []
        self._worker_instances: List[Worker] = []
        self.on_task_finished = on_task_finished

    async def start(self) -> None:
        for i in range(self.worker_count):
            worker = Worker(
                queue_manager=self.queue_manager,
                session_factory=self.session_factory,
                admin_session_factory=self.admin_session_factory,
                task_runner=self.task_runner,
                worker_id=i,
                model_class=self.model_class,
                adapter_factory=self.adapter_factory,
                lease_registry=self.lease_registry,
                process_id=self.process_id,
                retry_policy=self.retry_policy,
                on_task_finished=self.on_task_finished,
            )
            self._worker_instances.append(worker)
            task = asyncio.create_task(worker.run())
            task.add_done_callback(self._on_worker_done)
            self._workers.append(task)
        print(f"✅ {self.worker_count} 个 Worker 已启动")

    async def stop(self) -> None:
        # 1. 发送停止信号
        for worker in self._worker_instances:
            worker.stop()

        if not self._workers:
            print("🛑 没有 Worker 在运行")
            return

        # 2. 等待所有 Worker 自然退出，最多等待 5 秒
        try:
            await asyncio.wait_for(
                asyncio.gather(*self._workers, return_exceptions=True), timeout=5.0
            )
            print("✅ 所有 Worker 已正常退出")
        except asyncio.TimeoutError:
            print("⚠️ Worker 停止超时，强制取消...")
            # 3. 强制取消所有 Worker 任务
            for task in self._workers:
                task.cancel()
            # 等待取消完成（忽略异常）
            await asyncio.gather(*self._workers, return_exceptions=True)
            print("✅ 所有 Worker 已强制取消")

        # 4. 清空列表
        self._workers.clear()
        self._worker_instances.clear()

    def _on_worker_done(self, task: asyncio.Task) -> None:
        if task.cancelled():
            logger.warning("Worker 被取消")
            return
        exc = task.exception()
        if exc is not None:
            logger.error("worker 异常退出", exc_info=exc)

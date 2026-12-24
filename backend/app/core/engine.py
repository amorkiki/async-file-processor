import asyncio
import os
import logging
from typing import Optional
from sqlalchemy.orm import Session
from app.core.db import SessionLocal, AdminSessionLocal
from app.core.config import QUEUE_BACKEND
from app.core.lease import get_lease_registry
from app.core.runtime import PROCESS_ID
from app.core.retry import RetryPolicy
from app.core.metrics import task_finished_total
from app.models import Task
from app.plugins.registry import get_runner
from app.adapters.task_adapter import TaskAdapter
from fastapi_async_lib.engine.queue_manager import QueueManager
from fastapi_async_lib.engine.redis_queue_manager import RedisQueueManager
from fastapi_async_lib.engine.queue_backend import QueueBackend
from fastapi_async_lib.engine.worker_pool import WorkerPool
from fastapi_async_lib.schemas.base_task import BaseTask

# ---------- 全局引擎实例 ----------
_queue_manager: Optional[QueueBackend] = None
_worker_pool: Optional[WorkerPool] = None
_worker_task: Optional[asyncio.Task] = None

logger = logging.getLogger(__name__)


def get_queue_manager() -> QueueBackend:
    global _queue_manager
    if _queue_manager is None:
        if QUEUE_BACKEND == "memory":
            _queue_manager = QueueManager[Task]()
        elif QUEUE_BACKEND == "redis":
            _queue_manager = RedisQueueManager[Task](os.environ["REDIS_URL"])
        else:
            raise RuntimeError("请设置QUEUE_BACKEND")
    return _queue_manager


def get_retry_policy() -> RetryPolicy:
    return RetryPolicy()


def _on_finished(status: str) -> None:
    task_finished_total.labels(status=status).inc()


def create_worker_pool(worker_count: int = 3) -> WorkerPool:
    queue_manager = get_queue_manager()
    retry_policy = get_retry_policy()
    lease_registry = get_lease_registry()

    # 数据库 Session 工厂
    def session_factory() -> Session:
        return SessionLocal()

    def admin_session_factory() -> Session:
        return AdminSessionLocal()

    # 业务执行器适配器（将引擎调用转换为业务调用）
    async def task_runner_adapter(task: BaseTask, db: Session) -> None:
        if hasattr(task, "_task"):
            raw_task = task._task
        else:
            raw_task = task

        db.info["tenant_id"] = raw_task.tenant_id

        runner = get_runner(raw_task.type)
        if not runner:
            raise ValueError(f"未注册的执行器: {raw_task.type}")
        await runner(raw_task, db)

    def adapter_factory(db_task, db):
        return TaskAdapter(db_task, db)

    return WorkerPool(
        queue_manager=queue_manager,
        session_factory=session_factory,
        admin_session_factory=admin_session_factory,
        task_runner=task_runner_adapter,
        worker_count=worker_count,
        model_class=Task,
        adapter_factory=adapter_factory,
        lease_registry=lease_registry,
        process_id=PROCESS_ID,
        retry_policy=retry_policy,
        on_task_finished=_on_finished,
    )


async def start_engine(worker_count: Optional[int] = None) -> None:
    global _worker_pool, _worker_task

    if worker_count is None:
        worker_count = int(os.getenv("WORKER_COUNT", "3"))
    print("🚀 正在启动引擎...")

    if _worker_pool is not None:
        print("⚠️ 引擎已在运行中")
        return

    _worker_pool = create_worker_pool(worker_count)
    _worker_task = asyncio.create_task(_worker_pool.start())
    await asyncio.sleep(0.1)
    print(f"✅ 引擎已启动（{worker_count} 个 Worker）")


async def stop_engine() -> None:
    global _worker_pool, _worker_task
    print("🛑 正在停止引擎...")
    if _worker_pool is not None:
        await _worker_pool.stop()
        _worker_pool = None
    if _worker_task is not None:
        _worker_task.cancel()
        try:
            await _worker_task
        except asyncio.CancelledError:
            pass
        _worker_task = None
    print("🛑 引擎已停止")


async def submit_task_to_queue(task: Task) -> bool:
    try:
        await get_queue_manager().put(task)
    except Exception:
        logger.exception("任务 %s 入队失败，待周期扫描重投", task.id)
        return False
    print(f"📥 任务 {task.id} 已入队")
    return True

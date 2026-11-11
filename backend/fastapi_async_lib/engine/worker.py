import asyncio
import logging
from uuid import uuid4
from typing import Callable, Awaitable, Generic, TypeVar, Optional
from app.core.db import AdminSessionLocal
from app.core.runtime import PROCESS_ID
from sqlalchemy.orm import Session
from ..schemas.base_task import BaseTask, BaseTaskStatus
from .state_machine import create_task_state_machine, TransitionError
from .queue_backend import QueueBackend
from app.core.lease import get_lease_registry

T = TypeVar("T", bound=BaseTask)

logger = logging.getLogger(__name__)

# ---------- 业务执行器类型 ----------
# 引擎层不关心具体业务，只接收一个异步函数
# 该函数接收任务对象和数据库 Session，执行业务逻辑并更新任务状态
TaskRunner = Callable[[T, Session], Awaitable[None]]


class Worker(Generic[T]):
    """Worker 主循环：取 → 抢 → 跑 → 收尾。

    每个任务的流水线：
        fetch   : queue.get()
        claim   : 状态机预检 → claim_running() → registry.hold()
        execute : task_runner()
        finalize: 写终态（含 lost 检查）→ registry.release() → task_done()
    """

    def __init__(
        self,
        queue_manager: QueueBackend,
        session_factory: Callable[[], Session],
        task_runner: TaskRunner[T],
        worker_id: int = 0,
        model_class: Optional[type] = None,
        adapter_factory: Optional[Callable[[T, Session], T]] = None,
    ):
        self.queue_manager = queue_manager
        self.session_factory = session_factory
        self.task_runner = task_runner
        self.worker_id = worker_id
        self.model_class = model_class
        self.adapter_factory = adapter_factory
        self._running = False

    async def run(self) -> None:
        """启动 Worker 循环"""
        self._running = True
        logger.info(f"🟢 Worker {self.worker_id} 已启动")
        registry = get_lease_registry()
        lease_token = f"{PROCESS_ID}:{self.worker_id}:{uuid4().hex[:8]}"

        while self._running:
            # ---------- 1. 从队列获取任务（带超时，每秒醒来一次） ----------
            try:
                memory_task = await asyncio.wait_for(
                    self.queue_manager.get(), timeout=1.0
                )
            except asyncio.TimeoutError:
                continue
            except asyncio.CancelledError:
                # Worker 任务被外部取消
                logger.info(f"⏹️ Worker {self.worker_id}: 任务被取消")
                break
            except Exception as e:
                logger.exception("Worker %s 取任务失败，继续循环", self.worker_id)
                await asyncio.sleep(0.5)
                continue

            # 成功取出任务，并确保无论任务处理成功与否，都调用 task_done()
            try:
                # ---------- 2. 创建独立的数据库会话 ----------
                db = self.session_factory()
                try:
                    # ---------- 3. 从数据库获取最新任务 ----------
                    db.info["tenant_id"] = memory_task.tenant_id
                    db_task = self._get_task_from_db(db, memory_task.id)
                    if db_task is None:
                        admin_db = AdminSessionLocal()
                        try:
                            exists = (
                                admin_db.get(self.model_class, memory_task.id)
                                is not None
                            )
                        finally:
                            admin_db.close()
                        if exists:
                            return RuntimeError(
                                f"任务存在但当前租户上下文看不到: {memory_task.id} / {memory_task.tenant_id}"
                            )
                        logger.error(
                            f"❌ Worker {self.worker_id}: 队列有消息但库里确实没有 {memory_task.id}"
                        )
                        continue

                    # ---------- 4. 第一道：状态机预检（本地，防非法转移） ----------
                    sm = create_task_state_machine()
                    sm.reset(db_task.status.value)
                    try:
                        sm.transition_to(BaseTaskStatus.running.value)
                    except TransitionError as e:
                        current_status = db_task.status.value
                        logger.error(
                            f"⚠️ Worker {self.worker_id}: 任务 {memory_task.id} "
                            f"无法从 {current_status} 转为 running（原因: {e}），跳过执行"
                        )
                        if current_status == BaseTaskStatus.pending.value:
                            db_task.update_status(
                                BaseTaskStatus.failed, f"启动时状态异常: {e}"
                            )
                            db.commit()
                        else:
                            # 任务已处于终态，无需修改，直接跳过
                            pass
                        continue
                    # ---------- 5. 第二道：条件更新抢占（跨进程，唯一裁判） ----------
                    if not db_task.claim_running(lease_token):
                        current = db.get(self.model_class, memory_task.id)
                        if current is None:
                            logger.error(
                                "Worker %s: 队列有消息但库里没有 %s",
                                self.worker_id,
                                memory_task.id,
                            )
                        else:
                            logger.info(
                                f"⏭️ Worker {self.worker_id}: 任务 {memory_task.id} "
                                f"已被抢占或已是终态（{current.status}），跳过"
                            )
                        continue
                    registry.hold(memory_task.id, lease_token, memory_task.tenant_id)
                    logger.info(
                        f"▶️ Worker {self.worker_id}: 任务 {memory_task.id} 已锁定为 running"
                    )

                    # ---------- 5. 执行业务逻辑 ----------
                    lost = False
                    try:
                        await self.task_runner(db_task, db)
                    except asyncio.CancelledError:
                        # 可能在执行过程中被取消
                        logger.info(f"⏹️ Worker {self.worker_id}: 执行中被取消")
                        sm.reset(db_task.status.value)
                        try:
                            sm.transition_to(BaseTaskStatus.cancelled.value)
                            db_task.update_status(
                                BaseTaskStatus.cancelled, "Worker 被取消"
                            )
                            db.commit()
                        except TransitionError:
                            # 如果任务已经处于终态，则无需处理
                            pass
                        raise  # 重新抛出，让外层捕获并退出循环
                    except Exception as e:
                        # 业务异常 → failed
                        lost = registry.is_lost(memory_task.id)
                        if lost:
                            logger.warning(
                                "任务 %s 执行异常且已失去租约，跳过写 failed",
                                memory_task.id,
                            )
                        else:
                            db.rollback()
                            sm.reset(db_task.status.value)
                            try:
                                sm.transition_to(BaseTaskStatus.failed.value)
                                db_task.update_status(
                                    BaseTaskStatus.failed, f"执行失败: {e}"
                                )
                                db.commit()
                            except TransitionError:
                                pass
                    else:
                        # ---------- 6. 业务执行成功，尝试转为 done ----------
                        lost = registry.is_lost(memory_task.id)
                        if lost:
                            logger.warning(
                                "任务 %s 执行期间失去租约，跳过写 done", memory_task.id
                            )
                        else:
                            sm.reset(db_task.status.value)
                            try:
                                sm.transition_to(BaseTaskStatus.done.value)
                                db_task.update_status(BaseTaskStatus.done, "任务完成")
                                db.commit()
                                logger.info(
                                    f"✅ Worker {self.worker_id}: 任务 {memory_task.id} 已完成"
                                )
                            except TransitionError:
                                pass
                    finally:
                        registry.release(memory_task.id)
                finally:
                    db.close()
            finally:
                await self.queue_manager.task_done(memory_task)

        logger.info(f"🟥 Worker {self.worker_id} 已退出")

    def _get_task_from_db(self, db: Session, task_id: str) -> Optional[T]:
        if self.model_class is None:
            raise RuntimeError("Worker 未注入 model_class")
        db_task = db.get(self.model_class, task_id)
        if db_task is None:
            return None
        if self.adapter_factory:
            return self.adapter_factory(db_task, db)
        return db_task

    def stop(self) -> None:
        self._running = False

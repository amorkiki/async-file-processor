import asyncio
import logging
from uuid import uuid4
from typing import Callable, Awaitable, Generic, TypeVar, Optional
from sqlalchemy.orm import Session
from ..schemas.base_task import BaseTask, BaseTaskStatus
from ..schemas.protocols import LeaseRegistryProtocol, RetryPolicyProtocol
from .state_machine import create_task_state_machine, TransitionError
from .queue_backend import QueueBackend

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
        *,
        queue_manager: QueueBackend,
        session_factory: Callable[[], Session],
        admin_session_factory: Callable[[], Session],
        task_runner: TaskRunner[T],
        worker_id: int = 0,
        model_class: Optional[type] = None,
        adapter_factory: Optional[Callable[[T, Session], T]] = None,
        lease_registry: LeaseRegistryProtocol,
        process_id: str,
        retry_policy: RetryPolicyProtocol,
        on_task_finished: Optional[Callable[[str], None]] = None,
    ):
        self.queue_manager = queue_manager
        self.session_factory = session_factory
        self.admin_session_factory = admin_session_factory
        self.task_runner = task_runner
        self.worker_id = worker_id
        self.model_class = model_class
        self.adapter_factory = adapter_factory
        self.lease_registry = lease_registry
        self.process_id = process_id
        self.retry_policy = retry_policy
        self._running = False
        self.on_task_finished = on_task_finished

    async def run(self) -> None:
        """启动 Worker 循环"""
        self._running = True
        logger.info(f"🟢 Worker {self.worker_id} 已启动")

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
            except Exception:
                logger.exception("Worker %s 取任务失败，继续循环", self.worker_id)
                await asyncio.sleep(0.5)
                continue

            # 成功取出任务，并确保无论任务处理成功与否，finally都调用 task_done()
            try:
                # ---------- 2. 创建独立的数据库会话 ----------
                db = self.session_factory()
                try:
                    # ---------- 3. 从数据库获取最新任务 ----------
                    db.info["tenant_id"] = memory_task.tenant_id
                    db_task = self._claim(db, memory_task)
                    if db_task is None:
                        continue

                    # ---------- 4. 执行业务逻辑 ----------
                    try:
                        await self._execute(db, db_task, memory_task)
                    finally:
                        self.lease_registry.release(memory_task.id)
                finally:
                    db.close()
            finally:
                await self.queue_manager.task_done(memory_task)

        logger.info(f"🟥 Worker {self.worker_id} 已退出")

    def stop(self) -> None:
        self._running = False

    def _get_task_from_db(self, db: Session, task_id: str) -> Optional[T]:
        if self.model_class is None:
            raise RuntimeError("Worker 未注入 model_class")
        db_task = db.get(self.model_class, task_id)
        if db_task is None:
            return None
        if self.adapter_factory:
            return self.adapter_factory(db_task, db)
        return db_task

    def _claim(self, db, memory_task) -> Optional[T]:
        lease_token = f"{self.process_id}:{self.worker_id}:{uuid4().hex[:8]}"
        # ---------- 1. 从数据库获取最新任务 ----------
        db_task = self._get_task_from_db(db, memory_task.id)
        if db_task is None:
            admin_db = self.admin_session_factory()
            try:
                exists = admin_db.get(self.model_class, memory_task.id) is not None
            finally:
                admin_db.close()
            if exists:
                raise RuntimeError(
                    f"任务存在但当前租户上下文看不到: {memory_task.id} / {memory_task.tenant_id}"
                )
            logger.error(
                f"❌ Worker {self.worker_id}: 队列有消息但库里确实没有 {memory_task.id}"
            )
            return None

        # ---------- 2. 第一道：状态机预检（本地，防非法转移） ----------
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
            # 只有当前状态是 pending 才应该记为 failed（防御性兜底）; 若当前状态是 cancelled/done/failed，保留原状态
            if current_status == BaseTaskStatus.pending.value:
                db_task.update_status(BaseTaskStatus.failed, f"启动时状态异常: {e}")
                db.commit()
            return None

        # ---------- 3. 第二道：条件更新抢占（跨进程，唯一裁判） ----------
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
            return None

        self.lease_registry.hold(memory_task.id, lease_token, memory_task.tenant_id)
        logger.info(
            f"▶️ Worker {self.worker_id}: 任务 {memory_task.id} 已锁定为 running"
        )
        return db_task

    async def _execute(self, db, db_task, memory_task):
        sm = create_task_state_machine()
        try:
            await self.task_runner(db_task, db)
        except asyncio.CancelledError:  # 可能在执行过程中被取消
            logger.info(f"⏹️ Worker {self.worker_id}: 执行中被取消")
            sm.reset(db_task.status.value)
            try:
                sm.transition_to(BaseTaskStatus.cancelled.value)
                db_task.update_status(BaseTaskStatus.cancelled, "Worker 被取消")
                db.commit()
            except TransitionError:  # 如果任务已经处于终态，则无需处理
                pass
            raise  # 重新抛出，让外层捕获并退出循环
        except Exception as e:  # 业务异常 → failed
            lost = self.lease_registry.is_lost(memory_task.id)
            if lost:
                logger.warning(
                    "任务 %s 执行异常且已失去租约，跳过写 failed",
                    memory_task.id,
                )
            else:
                db.rollback()
                sm.reset(db_task.status.value)
                attempt = db_task.attempt
                try:
                    if self.retry_policy.is_retriable(e) and (
                        attempt < self.retry_policy.max_attempts
                    ):
                        sm.transition_to(BaseTaskStatus.pending.value)
                        # 重试会再次执行 runner：业务副作用必须幂等（见 process 插件的覆盖写）。
                        db_task.schedule_retry(
                            f"第 {attempt} 次失败，待重试: {type(e).__name__}: {e}",
                            self.retry_policy.backoff_delay(attempt),
                        )
                    else:
                        sm.transition_to(BaseTaskStatus.failed.value)
                        db_task.update_status(
                            BaseTaskStatus.failed,
                            f"不可重试或已达上限（第 {attempt} 次）: {type(e).__name__}: {e}",
                        )
                        db.commit()
                        if self.on_task_finished:
                            self.on_task_finished("failed")
                except TransitionError as exc:
                    logger.warning("状态转移被拒: %s", exc)
                    pass
        else:
            # ---------- 业务执行成功，尝试转为 done ----------
            lost = self.lease_registry.is_lost(memory_task.id)
            if lost:
                logger.warning("任务 %s 执行期间失去租约，跳过写 done", memory_task.id)
            else:
                sm.reset(db_task.status.value)
                try:
                    sm.transition_to(BaseTaskStatus.done.value)
                    db_task.update_status(BaseTaskStatus.done, "任务完成")
                    db.commit()
                    if self.on_task_finished:
                        self.on_task_finished("done")
                    logger.info(
                        f"✅ Worker {self.worker_id}: 任务 {memory_task.id} 已完成"
                    )
                except TransitionError:
                    pass

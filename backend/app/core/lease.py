import asyncio
import logging
from typing import Callable, Optional
from types import SimpleNamespace
from sqlalchemy.orm import Session
from sqlalchemy import update, func, text, select
from app.core.config import HEARTBEAT_SECONDS, LEASE_SECONDS, RETRY_MAX_ATTEMPTS
from app.models import Task, TaskStatus
from fastapi_async_lib.engine.queue_manager import QueueManager

logger = logging.getLogger(__name__)


class LeaseRegistry:
    def __init__(self):
        self._holds: dict[str, tuple[str, str]] = {}  # task_id -> (token, tenant_id)
        self._lost: set[str] = set()

    def hold(self, task_id: str, token: str, tenant_id: str) -> None:
        self._holds[task_id] = (token, tenant_id)

    def snapshot(self) -> list[tuple[str, str, str]]:
        return [(tid, tok, ten) for tid, (tok, ten) in self._holds.items()]

    def mark_lost(self, task_id: str) -> None:
        self._lost.add(task_id)

    def is_lost(self, task_id: str) -> bool:
        return task_id in self._lost

    def release(self, task_id: str) -> None:
        self._holds.pop(task_id, None)
        self._lost.discard(task_id)

    def drop(self, task_id: str) -> None:
        """停止续租，但保留 lost 标记——worker 还要据此决定是否写终态。"""
        self._holds.pop(task_id, None)


_lease_registry: Optional[LeaseRegistry] = None


async def lease_heartbeat_loop(
    registry: LeaseRegistry,
    session_factory: Callable[[], Session],
    h: int = HEARTBEAT_SECONDS,
    lease_seconds: int = LEASE_SECONDS,
) -> None:
    while True:
        try:
            await asyncio.sleep(h)
            for task_id, token, tenant_id in registry.snapshot():
                db = None
                try:
                    db = session_factory()
                    db.info["tenant_id"] = tenant_id
                    res = db.execute(
                        update(Task)
                        .where(
                            Task.id == task_id,
                            Task.status == TaskStatus.running,
                            Task.lease_owner == token,
                        )
                        .values(
                            expire_at=func.now()
                            + text(f"interval '{lease_seconds} seconds'")
                        )
                    )
                    n = res.rowcount
                    if n == 0:
                        db.rollback()
                        registry.mark_lost(task_id)
                        registry.drop(task_id)  # ← 不再续租，也不再刷日志
                        logger.error("租约丢失: %s (心跳续期 0 行)", task_id)
                    else:
                        db.commit()
                except Exception:
                    logger.exception("任务 %s 心跳失败，跳过本轮", task_id)
                finally:
                    if db is not None:
                        db.close()
        except Exception:
            logger.exception("心跳循环本轮异常，继续下一轮")


def get_lease_registry() -> LeaseRegistry:
    global _lease_registry
    if _lease_registry is None:
        _lease_registry = LeaseRegistry()
    return _lease_registry


# 单一写者提醒：本模块的所有扫描器只做「投递消息 + 清字段」，
# 绝不把 status 改成 running——那会造出一条没有租约的 running，
# 清扫器永远扫不到它。状态转移只由 claim_running() 负责。


async def reclaim_expired(
    admin_session_factory: Callable[[], Session], queue_manager: QueueManager
) -> int:
    """扫出过期租约的任务，改回 pending 并重新入队。返回回收条数。"""
    db = admin_session_factory()
    try:
        rows = db.execute(
            select(Task.id, Task.tenant_id)
            .where(Task.status == TaskStatus.running, Task.expire_at < func.now())
            .order_by(Task.expire_at)
            .limit(100)
            .with_for_update(skip_locked=True)  # ← 关键：锁住选中的行
        ).all()
        for task_id, tenant_id in rows:
            db.execute(
                update(Task)
                .where(
                    Task.id == task_id,
                    Task.status == TaskStatus.running,  # ← 再确认
                    Task.expire_at < func.now(),
                )
                .values(status=TaskStatus.pending, expire_at=None, lease_owner=None)
            )
            db.commit()
            try:
                await queue_manager.put(
                    SimpleNamespace(id=task_id, tenant_id=tenant_id)
                )
            except Exception:
                logger.exception("回收后重新入队失败: %s（待启动扫描兜底）", task_id)

    finally:
        db.close()

    return len(rows)


async def reclaim_loop(
    admin_session_factory, queue_manager, interval: float = 2.0
) -> None:
    while True:
        await asyncio.sleep(interval)
        try:
            n = await reclaim_expired(admin_session_factory, queue_manager)
            if n:
                logger.info("清扫器：回收 %d 条过期任务并重新入队", n)
        except Exception:
            logger.exception("清扫器本轮失败，下一轮继续")


async def rescan_pending(
    admin_session_factory, queue_manager, older_than: int = 30
) -> int:
    """启动扫描：把『库里 pending 但可能没消息』的旧任务重新投递。"""
    db = admin_session_factory()
    try:
        rows = db.execute(
            select(Task.id, Task.tenant_id)
            .where(
                Task.status == TaskStatus.pending,
                Task.created_at < func.now() - text(f"interval '{older_than} seconds'"),
            )
            .order_by(Task.created_at)
            .limit(200)
        ).all()
    finally:
        db.close()

    for task_id, tenant_id in rows:
        await queue_manager.put(SimpleNamespace(id=task_id, tenant_id=tenant_id))
        logger.info("启动扫描：重投 pending 任务 %s", task_id)

    return len(rows)


async def rescan_unenqueued(
    admin_session_factory, queue_manager, limit: int = 100
) -> int:
    """扫出 pending 且 enqueued_at IS NULL 的任务 → 重投 → 置 enqueued_at。"""
    db = admin_session_factory()
    n = 0
    try:
        rows = db.execute(
            select(Task.id, Task.tenant_id)
            .where(
                Task.status == TaskStatus.pending,
                Task.enqueued_at.is_(None),
            )
            .order_by(Task.created_at)
            .limit(limit)
        ).all()

        for task_id, tenant_id in rows:
            try:
                await queue_manager.put(
                    SimpleNamespace(id=task_id, tenant_id=tenant_id)
                )
            except Exception:
                logger.exception("重投失败，下轮再试: %s", task_id)
                continue  # 不置 enqueued_at → 下轮还会扫到

            db.execute(
                update(Task)
                .where(Task.id == task_id, Task.enqueued_at.is_(None))
                .values(enqueued_at=func.now()),
            )
            db.commit()
            n += 1
    finally:
        db.close()
    return n


async def unenqueued_loop(
    admin_session_factory, queue_manager, interval: float = 5.0
) -> None:
    while True:
        await asyncio.sleep(interval)
        try:
            n = await rescan_unenqueued(admin_session_factory, queue_manager)
            if n:
                logger.info("未入队扫描：重投 %d 条", n)
        except Exception:
            logger.exception("未入队扫描本轮失败，下一轮继续")


async def reclaim_retry(
    admin_session_factory: Callable[[], Session], queue_manager
) -> int:
    db = admin_session_factory()
    try:
        # 先判死再投递
        _mark_poisoned_failed(db)
        rows = db.execute(
            select(Task.id, Task.tenant_id)
            .where(
                Task.status == TaskStatus.pending,
                Task.next_retry_at.isnot(None),
                Task.next_retry_at <= func.now(),
            )
            .order_by(Task.next_retry_at)
            .limit(100)
            .with_for_update(skip_locked=True)
        ).all()
        for task_id, tenant_id in rows:
            db.execute(
                update(Task)
                .where(
                    Task.id == task_id,
                    Task.status == TaskStatus.pending,
                    Task.next_retry_at.isnot(None),
                    Task.next_retry_at <= func.now(),
                )
                .values(next_retry_at=None)
            )
            db.commit()
            try:
                await queue_manager.put(
                    SimpleNamespace(id=task_id, tenant_id=tenant_id)
                )
            except Exception:
                logger.exception("重试重新入队失败: %s（待启动扫描兜底）", task_id)
    finally:
        db.close()
    return len(rows)


async def retry_loop(
    admin_session_factory, queue_manager, interval: float = 3.0
) -> None:
    while True:
        await asyncio.sleep(interval)
        try:
            n = await reclaim_retry(admin_session_factory, queue_manager)
            if n:
                logger.info("重试扫描器：扫描到 %d 条待重试任务并重新入队", n)
        except Exception:
            logger.exception("重试扫描器本轮失败，下一轮继续")


def _mark_poisoned_failed(db) -> int:
    poisoned = db.execute(
        update(Task)
        .where(Task.status == TaskStatus.pending, Task.attempt >= RETRY_MAX_ATTEMPTS)
        .values(
            status=TaskStatus.failed,
            message=f"超过最大尝试次数（{RETRY_MAX_ATTEMPTS}），判定为毒丸任务",
            next_retry_at=None,
            expire_at=None,
            lease_owner=None,
        )
        .returning(Task.id)
    ).all()
    db.commit()
    for (task_id,) in poisoned:
        logger.error("毒丸任务判死: %s", task_id)
    return len(poisoned)

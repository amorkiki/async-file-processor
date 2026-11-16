from sqlalchemy import update, func, text, or_
from typing import Optional
from datetime import datetime
from app.models import Task, TaskStatus
from app.core.config import LEASE_SECONDS, RETRY_MAX_ATTEMPTS
from fastapi_async_lib.schemas.base_task import BaseTask, BaseTaskStatus


class TaskAdapter(BaseTask):
    TERMINAL = {BaseTaskStatus.done, BaseTaskStatus.failed, BaseTaskStatus.cancelled}

    def __init__(self, task: Task, db_session):
        self._task = task
        self._db = db_session

    # ---------- 属性映射 ----------
    @property
    def id(self) -> str:
        return self._task.id

    @property
    def params(self) -> dict:
        return self._task.params

    @property
    def status(self) -> BaseTaskStatus:
        return BaseTaskStatus(self._task.status.value)

    @property
    def progress(self) -> int:
        return self._task.progress

    @property
    def message(self) -> Optional[str]:
        return self._task.message

    @property
    def source_name(self) -> Optional[str]:
        return self._task.source_name

    @property
    def created_at(self) -> datetime:
        return self._task.created_at

    @property
    def attempt(self) -> int:
        return self._task.attempt

    # ---------- 引擎层需要的方法 ----------
    def update_status(
        self, status: BaseTaskStatus, message: Optional[str] = None
    ) -> None:
        self._task.status = TaskStatus(status.value)
        if message:
            self._task.message = message
        if status in self.TERMINAL:
            self._task.expire_at = None
            self._task.lease_owner = None
        self._db.commit()

    def update_progress(self, progress: int, message: Optional[str] = None) -> None:
        self._task.progress = progress
        if message:
            self._task.message = message
        self._db.commit()

    def get_raw_task(self) -> Task:
        return self._task

    def claim_running(self, lease_owner: str) -> bool:
        """抢占任务：把 pending 改成 running。

        为什么必须带 status='pending'：
            这是本项目的【并发幂等】来源——检查与写入在同一条 UPDATE 里，
            第二个执行者会拿到 0 行并放弃。状态转移只允许从这里发生（单一写者）。
        注意：它只保证「同一时刻只有一个执行者」，不保证「先后多次的副作用不叠加」。
        """

        won = (
            self._db.execute(
                update(Task)
                .where(
                    Task.id == self._task.id,
                    Task.status == TaskStatus.pending,
                    or_(Task.next_retry_at.is_(None), Task.next_retry_at <= func.now()),
                    Task.attempt < RETRY_MAX_ATTEMPTS,
                )
                .values(
                    status=TaskStatus.running,
                    message="任务开始执行",
                    attempt=Task.attempt + 1,
                    next_retry_at=None,
                    lease_owner=lease_owner,
                    expire_at=func.now() + text(f"interval '{LEASE_SECONDS} seconds'"),
                )
                .returning(Task.id, Task.attempt)
            ).first()
            is not None
        )

        if won:
            self._db.commit()
            self._db.expire(self._task)
        else:
            self._db.rollback()

        return won

    def schedule_retry(self, message: str, delay_seconds: float) -> None:
        """失败但还该重试：回 pending、排好下次时间、释放租约（一次提交）。"""
        self._db.execute(
            update(Task)
            .where(Task.id == self._task.id)
            .values(
                status=TaskStatus.pending,
                message=message,
                next_retry_at=func.now() + text(f"interval '{delay_seconds} seconds'"),
                expire_at=None,
                lease_owner=None,
            )
        )
        self._db.commit()
        self._db.expire(self._task)  # 让对象重读，别拿着旧值

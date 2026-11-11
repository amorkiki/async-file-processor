from sqlalchemy import update, func, text
from typing import Optional
from datetime import datetime
from app.models import Task, TaskStatus
from app.core.config import LEASE_SECONDS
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

        ⚠️ 契约（重要）：
        1. 本方法会 commit 当前会话（Session.commit 是会话级的，不只提交这条 UPDATE）；
            因此调用前不要在该会话里留下"想延后提交"的改动。
        2. 返回 True = 我抢到了；False = 已被别人抢走 / 已是终态 / 行不存在。
            调用方必须根据返回值决定是否继续执行，**不能忽略**。
        """

        won = (
            self._db.execute(
                update(Task)
                .where(Task.id == self._task.id, Task.status == TaskStatus.pending)
                .values(
                    status=TaskStatus.running,
                    message="任务开始执行",
                    lease_owner=lease_owner,
                    expire_at=func.now() + text(f"interval '{LEASE_SECONDS} seconds'"),
                )
                .returning(Task.id)
            ).first()
            is not None
        )

        if won:
            self._db.commit()
            self._db.expire(self._task)
        else:
            self._db.rollback()

        return won

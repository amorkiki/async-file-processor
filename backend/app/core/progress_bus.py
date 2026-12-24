import asyncio
import logging
from datetime import datetime, timezone
from collections import defaultdict
from sqlalchemy import select, func
from app.core.db import AdminSessionLocal
from app.models import Task, TaskStatus
from app.core.metrics import tasks_pending

logger = logging.getLogger(__name__)

# 订阅表
_subs: dict[str, set[asyncio.Queue]] = defaultdict(set)
_last: dict[str, dict] = (
    {}
)  # 上一轮活跃集快照：id -> {tenant_id,status,progress,message}
_last_ts: datetime | None = None


def register(tenant_id: str) -> asyncio.Queue:
    """建一个 maxsize=100 的队列并入表"""
    q = asyncio.Queue(maxsize=100)
    _subs[tenant_id].add(q)
    return q


def unregister(tenant_id: str, q: asyncio.Queue) -> None:
    _subs[tenant_id].discard(q)
    if not _subs[tenant_id]:
        _subs.pop(tenant_id, None)


def _fanout(tenant_id: str, payload: dict) -> None:
    """把一条变化放进该租户的所有队列"""
    for q in list(_subs.get(tenant_id, ())):
        if q.full():
            try:
                q.get_nowait()
            except asyncio.QueueEmpty:
                pass
        q.put_nowait(payload)


def _payload(task_id: str, snap: dict) -> dict:
    return {
        "task_id": task_id,
        "tenant_id": snap["tenant_id"],
        "status": snap["status"],
        "progress": snap["progress"],
        "message": snap["message"],
    }


async def _query_changed(since: datetime) -> dict[str, dict]:
    with AdminSessionLocal() as db:
        rows = db.execute(
            select(
                Task.id,
                Task.tenant_id,
                Task.status,
                Task.progress,
                Task.message,
                Task.updated_at,
            ).where(Task.updated_at >= since)
        ).all()

    return {
        r.id: {
            "tenant_id": r.tenant_id,
            "status": r.status.value,
            "progress": r.progress,
            "message": r.message,
            "updated_at": r.updated_at,
        }
        for r in rows
    }


def _refresh_pending_gauge() -> int:
    with AdminSessionLocal() as db:
        cnt = (
            db.execute(
                select(func.count())
                .select_from(Task)
                .where(Task.status == TaskStatus.pending)
            ).scalar()
            or 0
        )
    tasks_pending.set(cnt)
    return cnt


# 轮询器
async def _one_round():
    global _last_ts
    _refresh_pending_gauge()
    if _last_ts is None:
        _last_ts = datetime.now(timezone.utc)
        return

    cur = await _query_changed(_last_ts)
    for tid, snap in cur.items():
        if _last.get(tid) != snap:  # 与上一轮快照去重（>= 会重复看到边界行）
            _fanout(snap["tenant_id"], _payload(tid, snap))
        if snap["updated_at"] > _last_ts:
            _last_ts = snap["updated_at"]
    _last.clear()
    _last.update(cur)


async def poll_loop(interval: float = 1.0):
    while True:
        try:
            await _one_round()
        except Exception:
            logger.exception("progress poller 本轮失败")
        await asyncio.sleep(interval)

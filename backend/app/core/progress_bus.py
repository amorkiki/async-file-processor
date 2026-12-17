import asyncio, logging
from collections import defaultdict
from sqlalchemy import select
from app.core.db import AdminSessionLocal
from app.models import Task, TaskStatus

logger = logging.getLogger(__name__)

# 订阅表
_subs: dict[str, set[asyncio.Queue]] = defaultdict(set)
_last: dict[str, dict] = (
    {}
)  # 上一轮活跃集快照：id -> {tenant_id,status,progress,message}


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
    return {"task_id": task_id, **snap}


async def _query_active() -> dict[str, dict]:
    with AdminSessionLocal() as db:
        rows = db.execute(
            select(
                Task.id, Task.tenant_id, Task.status, Task.progress, Task.message
            ).where(Task.status.in_([TaskStatus.pending, TaskStatus.running]))
        ).all()

    return {
        r.id: {
            "tenant_id": r.tenant_id,
            "status": r.status.value,
            "progress": r.progress,
            "message": r.message,
        }
        for r in rows
    }


async def _query_ids(ids: list[str]) -> dict[str, dict]:
    with AdminSessionLocal() as db:
        rows = db.execute(
            select(
                Task.id, Task.tenant_id, Task.status, Task.progress, Task.message
            ).where(Task.id.in_(ids))
        )

    return {
        r.id: {
            "tenant_id": r.tenant_id,
            "status": r.status.value,
            "progress": r.progress,
            "message": r.message,
        }
        for r in rows
    }


# 轮询器
async def _one_round():
    cur = await _query_active()
    for (
        tid,
        snap,
    ) in cur.items():
        if _last.get(tid) != snap:
            _fanout(snap["tenant_id"], _payload(tid, snap))
    gone = [tid for tid in _last if tid not in cur]
    if gone:
        for tid, snap in (await _query_ids(gone)).items():
            _fanout(snap["tenant_id"], _payload(tid, snap))
    _last.clear()
    _last.update(cur)


async def poll_loop(interval: float = 1.0):
    while True:
        try:
            await _one_round()
        except Exception:
            logger.exception("progress poller 本轮失败")
        await asyncio.sleep(interval)

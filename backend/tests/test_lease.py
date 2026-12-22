import pytest
from datetime import datetime, timedelta, timezone
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker
from sqlmodel import Session
from app.models import Task, TaskStatus
from app.core.lease import reclaim_expired
from tests.conftest import _ADMIN_URL_RAW

ADMIN_TEST_URL = (
    make_url(_ADMIN_URL_RAW)
    .set(database="appdb_test")
    .render_as_string(hide_password=False)
)
AdminFactory = sessionmaker(bind=create_engine(ADMIN_TEST_URL))


class FakeQueue:
    def __init__(self):
        self.ids = []

    async def put(self, task):
        self.ids.append(task.id)


def _running_task(test_engine, expire_at):
    with Session(test_engine) as db:
        db.info["tenant_id"] = "t-test"
        t = Task(
            type="download",
            params={},
            tenant_id="t-test",
            status=TaskStatus.running,
            lease_owner="w1",
            expire_at=expire_at,
        )
        db.add(t)
        db.commit()
        db.refresh(t)
        return t.id


async def test_reclaim_expired_requeues(test_engine):
    tid = _running_task(test_engine, datetime.now(timezone.utc) - timedelta(seconds=5))
    q = FakeQueue()

    n = await reclaim_expired(AdminFactory, q)
    assert n == 1
    assert q.ids == [tid]
    with Session(test_engine) as db:
        db.info["tenant_id"] = "t-test"
        t = db.get(Task, tid)
        assert t.status == TaskStatus.pending
        assert t.lease_owner is None
        assert t.expire_at is None


async def test_reclaim_skips_unexpired(test_engine):
    _running_task(test_engine, datetime.now(timezone.utc) + timedelta(seconds=60))
    q = FakeQueue()
    assert await reclaim_expired(AdminFactory, q) == 0
    assert q.ids == []

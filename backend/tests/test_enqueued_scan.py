from datetime import datetime, timezone
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker
from sqlmodel import Session
from app.models import Task, TaskStatus
from app.core.lease import rescan_unenqueued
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


class BrokenQueue:
    async def put(self, task):
        raise ConnectionError("redis down")


def _task(test_engine, *, status=TaskStatus.pending, enqueued_at=None):
    with Session(test_engine) as db:
        db.info["tenant_id"] = "t-test"
        t = Task(
            type="download",
            params={},
            tenant_id="t-test",
            status=status,
            enqueued_at=enqueued_at,
        )
        db.add(t)
        db.commit()
        db.refresh(t)
        return t.id


async def test_rescan_unenqueued_requeues(test_engine):
    tid = _task(test_engine)  # pending + enqueued_at NULL
    q = FakeQueue()
    assert await rescan_unenqueued(AdminFactory, q) == 1
    assert q.ids == [tid]
    with Session(test_engine) as db:
        db.info["tenant_id"] = "t-test"
        assert db.get(Task, tid).enqueued_at is not None


async def test_rescan_skips_enqueued_and_running(test_engine):
    _task(test_engine, enqueued_at=datetime.now(timezone.utc))
    _task(test_engine, status=TaskStatus.running)
    q = FakeQueue()
    assert await rescan_unenqueued(AdminFactory, q) == 0
    assert q.ids == []


async def test_put_failure_leaves_enqueued_at_null(test_engine):
    tid = _task(test_engine)
    assert await rescan_unenqueued(AdminFactory, BrokenQueue()) == 0
    with Session(test_engine) as db:
        db.info["tenant_id"] = "t-test"
        assert db.get(Task, tid).enqueued_at is None

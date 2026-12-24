import pytest
from sqlmodel import Session
from app.models import Task, TaskStatus
from app.core.sqlstate import sqlstate_of


async def test_list_only_own_tenant(test_engine, client, auth_headers):
    mine = _make_task(test_engine, "t-test")
    other = _make_task(test_engine, "t-test2")
    r = await client.get("/tasks/", headers=auth_headers)
    assert r.status_code == 200
    ids = [x["id"] for x in r.json()["items"]]
    assert mine in ids
    assert other not in ids
    assert ids == [mine]


async def test_get_nothing_from_other_tenant(test_engine, client, auth_headers):
    other = _make_task(test_engine, "t-test2")
    r = await client.get(f"/tasks/{other}", headers=auth_headers)
    assert r.status_code == 404
    assert r.json()["code"] == "task_not_found"


async def test_insert_other_tenant_is_rejected(test_engine):
    from sqlalchemy.exc import ProgrammingError

    with Session(test_engine) as db:
        db.info["tenant_id"] = "t-test"
        db.add(
            Task(
                type="download",
                params={},
                tenant_id="t-test2",
                status=TaskStatus.pending,
            )
        )
        with pytest.raises(ProgrammingError) as ei:
            db.commit()
        assert sqlstate_of(ei.value) == "42501"


def test_select_without_tenant_context_is_empty(test_engine):
    from sqlmodel import select

    _make_task(test_engine, "t-test")
    with Session(test_engine) as db:
        rows = db.execute(select(Task)).scalars().all()
        assert rows == []


def _make_task(engine, tenant_id):
    with Session(engine) as db:
        db.info["tenant_id"] = tenant_id
        t = Task(
            type="download",
            params={},
            tenant_id=tenant_id,
            status=TaskStatus.pending,
        )
        db.add(t)
        db.commit()
        db.refresh(t)
        return t.id

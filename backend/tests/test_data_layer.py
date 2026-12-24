# test_data_layer.py
import pytest
from datetime import datetime
from fastapi.testclient import TestClient
from sqlmodel import create_engine, Session
from app.models import Task
from app.main import app
from app.core.db import get_session
from app.core.errors import AppError, ErrorCode
from app.plugins.discovery import discover_plugins
from app.routers.tasks import ensure_known_type


# 1. 覆盖 get_session 依赖（让测试用的路由指向测试库）
@pytest.fixture
def client(test_engine, monkeypatch):
    async def _noop(task):
        return True

    monkeypatch.setattr("app.routers.tasks.submit_task_to_queue", _noop)

    def override_get_session():
        with Session(test_engine) as session:
            yield session

    app.dependency_overrides[get_session] = override_get_session
    yield TestClient(app)
    app.dependency_overrides.clear()


# 2. 重启Engine
def restart_engine_and_get_client(old_engine):
    old_engine.dispose()
    new_engine = create_engine(old_engine.url)

    def override_get_session():
        with Session(new_engine) as session:
            yield session

    app.dependency_overrides[get_session] = override_get_session
    return TestClient(app)


# 提交一个任务 → 重启 Engine → 查回来，断言状态一致
def test_create_and_retrieve(client, test_engine, auth_headers):
    resp = client.post(
        "/tasks",
        json={"type": "download", "params": {"url": "http://test-commit.cn/file.zip"}},
        headers=auth_headers,
    )
    assert resp.status_code == 202
    task_id = resp.json()["task_id"]

    new_client = restart_engine_and_get_client(test_engine)

    try:
        get_resp = new_client.get(f"/tasks/{task_id}", headers=auth_headers)
        assert get_resp.status_code == 200
        assert get_resp.json()["id"] == task_id
        assert get_resp.json()["type"] == "download"
    finally:
        app.dependency_overrides.clear()


# 未提交的写入，别的会话看不见
def test_uncommitted_is_invisible_to_other_session(test_engine):
    with Session(test_engine) as db:
        db.info["tenant_id"] = "t-test"
        task = Task(type="download", params={}, tenant_id="t-test")
        db.add(task)
        db.flush()
        task_id = task.id

        with Session(test_engine) as other:
            assert other.get(Task, task_id) is None

        db.rollback()


def test_unknown_type_rejected_at_entry():
    """DB 不再拦类型 → 入口必须拦。"""
    discover_plugins()
    with pytest.raises(AppError) as ei:
        ensure_known_type("bad_type")
    assert ei.value.status_code == 422
    assert ei.value.code == ErrorCode.UNKNOWN_TASK_TYPE


def test_type_column_is_varchar(test_engine):
    """DB 不再拦类型：列已从 PG 枚举改成 varchar。"""
    from sqlalchemy import text

    with test_engine.connect() as c:
        got = c.execute(
            text(
                "select data_type from information_schema.columns "
                "where table_name='task' and column_name='type'"
            )
        ).scalar()
    assert got == "character varying"


# 插入 20 条数据（10 done / 10 pending）→
#  查 `status=done&page=1&size=5` →
#  断言返回 5 条、`total=10`、`pages=2`
def test_list_with_pagination(client, test_engine, auth_headers):
    with Session(test_engine) as db:
        db.info["tenant_id"] = "t-test"
        for i in range(10):
            task = Task(
                id=f"6{i}ff1d29-d313-48e1-a046-d5be126d841a",
                type="process",
                status="done",
                progress=100,
                message="处理完成",
                created_at=(
                    datetime(2026, 8, 20, 16, i, 0)
                    if i % 2 == 0
                    else datetime(2026, 8, 21, 18, i, 0)
                ),
                tenant_id="t-test",
            )
            db.add(task)
        for i in range(10):
            task = Task(
                id=f"p{i}ff1d29-d313-48e1-a046-d5be126d841a",
                type="download",
                status="pending",
                progress=0,
                created_at=(
                    datetime(2026, 8, 20, 17, i, 0)
                    if i % 2 == 0
                    else datetime(2026, 8, 21, 15, i, 0)
                ),
                tenant_id="t-test",
            )
            db.add(task)
        db.commit()

        resp_done = client.get(
            "/tasks/?status=done&page=1&size=5", headers=auth_headers
        )
        assert resp_done.status_code == 200
        data_done = resp_done.json()
        assert len(data_done["items"]) == 5
        assert data_done["pages"] == 2
        assert data_done["total"] == 10
        assert (
            data_done["items"][0]["created_at"] > data_done["items"][-1]["created_at"]
        )

        resp_pending = client.get(
            "/tasks/?status=pending&page=2&size=3", headers=auth_headers
        )
        assert resp_pending.status_code == 200
        data_pending = resp_pending.json()
        assert len(data_pending["items"]) == 3
        assert data_pending["pages"] == 4
        assert data_pending["total"] == 10
        assert (
            data_pending["items"][0]["created_at"]
            > data_pending["items"][-1]["created_at"]
        )

        resp_default = client.get("/tasks/?page=1&size=10", headers=auth_headers)
        assert resp_default.status_code == 200
        data_default = resp_default.json()
        assert len(data_default["items"]) == 10
        assert data_default["pages"] == 2
        assert data_default["total"] == 20
        assert (
            data_default["items"][0]["created_at"]
            > data_default["items"][-1]["created_at"]
        )

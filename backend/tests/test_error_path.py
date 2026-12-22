# tests/test_error_path.py
import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DataError
from sqlmodel import Session

from app.core.db import engine
from app.core.sqlstate import sqlstate_of
from app.core.errors import AppError, ErrorCode
from app.models import Task


def _bad_task() -> Task:
    return Task(
        id=str(uuid.uuid4()),
        type="download",
        params={},
        status="invalid_status_value",  # 不在 taskstatus 枚举里 -> PG 报 22P02
        progress=0,
    )


# ---------------------------------------------------------------- 测试 1
def test_1_rollback_restores_session():
    """问题：显式 rollback 之后，同一个 Session 还能用吗？

    预期：通过。这是「rollback 这个动作有效」的最小证明。
    """
    session = Session(engine)
    try:
        session.add(_bad_task())
        with pytest.raises(DataError):
            session.commit()

        session.rollback()  # ← 被测行为
        assert session.execute(text("SELECT 1")).scalar() == 1  # ← 哨兵
    finally:
        session.close()


# ---------------------------------------------------------------- 测试 2
def test_2_without_rollback_session_is_locked():
    """问题：不写 rollback，到底是谁在拦？

    上一个版本把这当成「PG 事务中毒(25P02)」的证据 —— 其实不是。
    这个测试就是把「到底哪一层拦的」钉下来当文档。
    """
    session = Session(engine)
    try:
        session.add(_bad_task())
        with pytest.raises(DataError):
            session.commit()

        with pytest.raises(Exception) as ei:
            session.execute(text("SELECT 1"))

        exc = ei.value
        print(
            f"\n>>> 不 rollback 直接复用 -> {type(exc).__name__}"
            f" | orig={type(getattr(exc, 'orig', None)).__name__}"
            f" | sqlstate={sqlstate_of(exc)}"
        )

        assert type(exc).__name__ == "PendingRollbackError", (
            f"预期 SQLAlchemy 在客户端上锁，实际是 {type(exc).__name__}"
            f"（sqlstate={sqlstate_of(exc)}）。若这里变了，是值得记录的观察，"
            "不一定是测试写错。"
        )
    finally:
        session.close()


# ---------------------------------------------------------------- 测试 3
def test_3_aborted_transaction_on_execute_path():
    """问题：错误发生在 execute（不是 flush）路径时，谁在拦？

    这是唯一有机会看到 PG 原生 SQLSTATE 25P02 的路径 ——
    因为 flush 出错会被 SQLAlchemy 抢先接管。
    """
    session = Session(engine)
    try:
        session.execute(text("SELECT 1"))  # 开事务
        with pytest.raises(DataError):
            session.execute(text("SELECT 'not_a_status'::taskstatus"))  # 22P02

        with pytest.raises(Exception) as ei:
            session.execute(text("SELECT 1"))

        exc = ei.value
        print(
            f"\n>>> execute 路径出错后不 rollback -> {type(exc).__name__}"
            f" | orig={type(getattr(exc, 'orig', None)).__name__}"
            f" | sqlstate={sqlstate_of(exc)}"
        )

        session.rollback()
        assert session.execute(text("SELECT 1")).scalar() == 1
    finally:
        session.close()


# ---------------------------------------------------------------- 测试 4
def test_4_enum_is_guarded_before_the_database(auth_headers):
    """记录一个事实：接口层到不了 DataError。

    请求体/查询参数里的枚举由 Pydantic 先校验，非法值返回 422，
    SQL 根本没发出去 —— 所以 main.py 里的 DataError 处理器目前是
    「防御性」的，没有一个从外部可达的触发路径。
    """
    from fastapi.testclient import TestClient
    from app.main import app

    with TestClient(app) as client:
        r1 = client.post(
            "/tasks/", json={"type": "bogus", "params": {}}, headers=auth_headers
        )
        assert r1.status_code == 422, r1.text

        r2 = client.get("/tasks/", params={"status": "bogus"}, headers=auth_headers)
        assert r2.status_code == 422, r2.text


# ---------------------------------------------------------------- 测试 5
def test_only_one_db_exception_handler_is_registered():
    """防回归：任何 SQLAlchemyError 的子类处理器都会遮蔽按 SQLSTATE 分派的那一个。

    Starlette 按 type(exc).__mro__ 查处理器，先匹配到的赢，与注册顺序无关。
    IntegrityError / DataError 都排在 SQLAlchemyError 前面 ——
    它们只要还在 app.exception_handlers 里，23502 / 23505 / 23514 / 22P02
    就会全部走回文本匹配（而在 PG 上那些字符串一条都对不上）。

    这条断言不是在验证「正确行为」，是在钉住「这个坑不要再踩回去」。
    """
    from sqlalchemy.exc import DataError, IntegrityError, SQLAlchemyError

    from app.main import app

    handlers = app.exception_handlers
    assert SQLAlchemyError in handlers, "缺少按 SQLSTATE 分派的兜底处理器"
    assert IntegrityError not in handlers, "IntegrityError 处理器会遮蔽 SQLSTATE 分派"
    assert DataError not in handlers, "DataError 处理器会遮蔽 SQLSTATE 分派"

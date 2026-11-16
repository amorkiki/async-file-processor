# app/core/sqlstate.py
from __future__ import annotations

# SQLSTATE 前两位是「类」，类决定处置方式 —— 这比背 5 位数字有用
DISPOSITION: dict[str, str] = {
    "22": "bad_value",  # data_exception：值转不成目标类型 —— 改数据，重试没用
    "23": "bad_value",  # integrity_constraint_violation —— 改数据，重试没用
    "25": "must_rollback",  # invalid_transaction_state —— 必须先 rollback
    "40": "retry",  # transaction_rollback：序列化失败 / 死锁 —— 可以重试
    "08": "retry",  # connection_exception：连接失败/中断 —— 等一等再连
}

MESSAGE: dict[str, str] = {
    "23502": "缺少必填字段",
    "23503": "引用了不存在的记录",
    "23505": "主键或唯一键冲突",
    "23514": "字段值不合法",
    "22P02": "字段值不合法（枚举范围外）",  # ← PG 迁移带来的新分支
    "25P02": "事务已中止，请先回滚",
    # ↓ 留位：M3 的 worker 重试只挂这两个
    "40001": "并发冲突，请重试",
    "40P01": "检测到死锁，请重试",
}


def sqlstate_of(exc: BaseException) -> str | None:
    """三个驱动三种属性名，一起兜住。取不到就返回 None（SQLite）。"""
    orig = getattr(exc, "orig", None)
    if orig is None:
        return None
    diag = getattr(orig, "diag", None)
    return (
        getattr(orig, "sqlstate", None)  # psycopg3 / asyncpg
        or getattr(diag, "sqlstate", None)  # psycopg 3.0：只有 diag 上有
        or getattr(orig, "pgcode", None)  # psycopg2
    )


def constraint_name_of(exc: BaseException) -> str | None:
    """替掉 "CHECK constraint" in error_msg 那套文本匹配。"""
    orig = getattr(exc, "orig", None)
    diag = getattr(orig, "diag", None)
    return getattr(diag, "constraint_name", None)


def disposition(sqlstate: str | None) -> str:
    if not sqlstate:
        return "unknown"
    return DISPOSITION.get(sqlstate[:2], "unknown")


def message_for(sqlstate: str | None, fallback: str) -> str:
    return MESSAGE.get(sqlstate or "", fallback)

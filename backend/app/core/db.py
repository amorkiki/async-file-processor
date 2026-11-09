# db.py
from sqlmodel import create_engine
from sqlalchemy import event, text
from sqlalchemy.orm import sessionmaker, Session
from app.core.config import (
    DATABASE_URL,
    ADMIN_DATABASE_URL,
    DB_POOL_SIZE,
    DB_MAX_OVERFLOW,
    DB_ADMIN_POOL_SIZE,
    DB_ADMIN_MAX_OVERFLOW,
)


@event.listens_for(Session, "after_begin")
def _apply_rls_tenant(session, transaction, connection):
    """每个事务开始时，把 session.info 里的租户写进连接。"""
    tenant_id = session.info.get("tenant_id")
    if tenant_id:
        connection.execute(
            text("SELECT set_config('app.tenant_id', :tid, true)"),
            {"tid": tenant_id},
        )


# =========================== 管理员数据库引擎 =======================
admin_engine = create_engine(
    ADMIN_DATABASE_URL,
    pool_pre_ping=True,
    pool_size=DB_ADMIN_POOL_SIZE,
    max_overflow=DB_ADMIN_MAX_OVERFLOW,
    pool_timeout=30,
)
AdminSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=admin_engine)


def get_admin_session():
    db = AdminSessionLocal()
    try:
        yield db
    finally:
        db.close()


# =========================== 数据库引擎 ===========================
engine = create_engine(
    DATABASE_URL,
    echo=False,
    pool_pre_ping=True,
    pool_size=DB_POOL_SIZE,
    max_overflow=DB_MAX_OVERFLOW,
    pool_timeout=30,
)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def get_session():
    """每个请求一个 Session；出错回滚并上抛，最后一定关闭。"""
    db = SessionLocal()
    try:
        yield db
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()

# db.py
import os
from sqlmodel import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.engine import make_url

# 1. 创建数据库引擎
DATABASE_URL = os.getenv("DATABASE_URL")
if not DATABASE_URL:
    raise RuntimeError(
        "DATABASE_URL 未设置。M1 起数据层只接受 PostgreSQL：\n"
        "  启动：docker compose up -d（compose 已注入）\n"
        "  测试：docker compose exec backend uv run pytest tests/ -v"
    )

url = make_url(DATABASE_URL)
connect_args = {}
if url.get_backend_name() == "sqlite":
    connect_args["check_same_thread"] = False

engine = create_engine(
    DATABASE_URL,
    echo=False,
    connect_args=connect_args,
    pool_pre_ping=True,
)


# 2. 创建会话工厂（SessionLocal）
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


# 3. 定义依赖注入函数（供 FastAPI 路由使用）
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

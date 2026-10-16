# db.py
import os
from sqlmodel import create_engine
from app.models import Task
from sqlalchemy.orm import sessionmaker
from sqlalchemy.engine import make_url

# 1. 创建数据库引擎
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///app.db")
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
# 每次调用 SessionLocal() 就会创建一个新的数据库会话
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


# 3. 定义依赖注入函数（供 FastAPI 路由使用）
def get_session():
    """
    FastAPI 依赖注入：每个请求进来时创建一个 Session，请求结束时自动关闭。
    """
    db = SessionLocal()
    try:
        yield db
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()

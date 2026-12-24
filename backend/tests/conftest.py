import pytest
import os
import jwt
from pathlib import Path
from datetime import datetime, timedelta, timezone
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from httpx2 import AsyncClient, ASGITransport

# ────────── 1. 必须在 import app.* 之前改环境变量 ──────────────────────────────────
_ADMIN_URL_RAW = os.environ["ADMIN_DATABASE_URL"]  # appuser @ appdb，保持不变
_APP_URL_RAW = os.environ["DATABASE_URL"]  # app_client @ appdb

TEST_DB = f"{make_url(_APP_URL_RAW).database}_test"  # appdb_test
_TEST_APP_URL = (
    make_url(_APP_URL_RAW).set(database=TEST_DB).render_as_string(hide_password=False)
)

if not make_url(_TEST_APP_URL).database.endswith("_test"):
    raise RuntimeError(f"测试库名必须以 _test 结尾，实际是 {TEST_DB!r}")

# 两个环境变量都指向测试库（app_client）：
os.environ["DATABASE_URL"] = _TEST_APP_URL  # 应用
os.environ["ADMIN_DATABASE_URL"] = _TEST_APP_URL  # alembic（env.py 读它）
os.environ["REDIS_URL"] = (
    os.environ["REDIS_URL"].rsplit("/", 1)[0] + "/1"
)  # 改环境变量那段把 REDIS_URL 指到另一个 DB

TEST_URL = _TEST_APP_URL

BACKEND_DIR = Path(__file__).resolve().parent.parent


import app.core.db  # noqa: E402, F401  # 副作用：注册 after_begin 监听器（必须在改 env 之后）


@pytest.fixture()
async def client():
    from app.main import app

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as c:
        yield c


# ── 2. 会话级：重建测试库 + 跑迁移 ────────────────────────────────────────
@pytest.fixture(scope="session", autouse=True)
def _test_database():
    admin = create_engine(_ADMIN_URL_RAW, isolation_level="AUTOCOMMIT")  # 连 appdb

    with admin.connect() as conn:
        conn.execute(text(f'DROP DATABASE IF EXISTS "{TEST_DB}" WITH (FORCE)'))
        conn.execute(text(f'CREATE DATABASE "{TEST_DB}"'))
        conn.execute(text('ALTER DATABASE "appdb_test" OWNER TO app_client;'))
    admin.dispose()

    from alembic import command
    from alembic.config import Config

    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    command.upgrade(cfg, "head")  # 此时 DATABASE_URL 已是测试库，且 app_client 是 owner
    yield


@pytest.fixture(scope="session")
def test_engine(_test_database):
    eng = create_engine(TEST_URL, echo=False)
    yield eng
    eng.dispose()


@pytest.fixture(scope="session", autouse=True)
def _discover_plugins():
    from app.plugins.discovery import discover_plugins

    discover_plugins()


@pytest.fixture(scope="session", autouse=True)
def _seed_test_tenant(test_engine):
    from sqlmodel import Session
    from app.models import Tenant, User

    with Session(test_engine) as s:
        s.add(Tenant(id="t-test", name="测试租户"))
        s.add(Tenant(id="t-test2", name="测试租户2"))
        s.add(
            User(
                id="test-admin",
                email="test-admin@example.com",
                password_hash="x",
                tenant_id="t-test",
                role="admin",
                token_version=0,
            )
        )
        s.commit()
    yield


# ── 3. 每条测试前清场 ────────────────────────────────────────────────────
@pytest.fixture(autouse=True)
def clean_tables(test_engine):
    with test_engine.begin() as conn:
        conn.execute(text("SET LOCAL lock_timeout = '5s'"))
        conn.execute(text("TRUNCATE TABLE task CASCADE"))
    yield


# ── 4. 合法token ────────────────────────────────────────────────────
@pytest.fixture
def auth_headers():
    from app.core.config import JWT_SECRET, JWT_ALGORITHM

    token = jwt.encode(
        {
            "sub": "test-admin",
            "tenant_id": "t-test",
            "role": "admin",
            "exp": datetime.now(timezone.utc) + timedelta(minutes=5),
        },
        JWT_SECRET,
        algorithm=JWT_ALGORITHM,
    )

    return {"Authorization": f"Bearer {token}"}


# ── 5. 每条测试后：重置绑定到旧 event loop 的全局异步客户端 ──────────────
@pytest.fixture(autouse=True)
def _reset_async_clients():
    """pytest-asyncio 每个测试换一个新 loop；
    而 get_redis() 单例 / engine._queue_manager 的 Redis 客户端是进程级的 → 会绑在旧 loop 上。"""
    yield
    from app.core import redis_client
    from app.core import engine as engine_mod

    redis_client._redis = None
    engine_mod._queue_manager = None

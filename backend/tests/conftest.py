import os
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

# ── 1. 必须在 import app.* 之前改环境变量 ──────────────────────────────────
_dev_url_raw = os.environ.get("DATABASE_URL")
if not _dev_url_raw:
    raise RuntimeError(
        "DATABASE_URL 没设置。这些测试必须跑在 PostgreSQL 上：\n"
        "  docker compose exec backend uv run pytest tests/ -v"
    )

_dev_url = make_url(_dev_url_raw)
TEST_DB = f"{_dev_url.database}_test"
TEST_URL = _dev_url.set(database=TEST_DB).render_as_string(hide_password=False)

if not make_url(TEST_URL).database.endswith("_test"):
    raise RuntimeError(f"测试库名必须以 _test 结尾，实际是 {TEST_DB!r}")

os.environ["DATABASE_URL"] = TEST_URL

BACKEND_DIR = Path(__file__).resolve().parent.parent


# ── 2. 会话级：重建测试库 + 跑迁移 ────────────────────────────────────────
@pytest.fixture(scope="session", autouse=True)
def _test_database():
    admin = create_engine(_dev_url_raw, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f'DROP DATABASE IF EXISTS "{TEST_DB}" WITH (FORCE)'))
        conn.execute(text(f'CREATE DATABASE "{TEST_DB}"'))
    admin.dispose()

    from alembic import command
    from alembic.config import Config

    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    command.upgrade(cfg, "head")
    yield


@pytest.fixture(scope="session")
def test_engine(_test_database):
    eng = create_engine(TEST_URL, echo=False)
    yield eng
    eng.dispose()


# ── 3. 每条测试前清场 ────────────────────────────────────────────────────
@pytest.fixture(autouse=True)
def clean_tables(test_engine):
    with test_engine.begin() as conn:
        conn.execute(text("SET LOCAL lock_timeout = '5s'"))
        conn.execute(text("TRUNCATE TABLE task CASCADE"))
    yield

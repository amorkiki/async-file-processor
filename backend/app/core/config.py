import os
from pathlib import Path

# 项目根目录（backend/）
BASE_DIR = Path(os.getenv("DATA_DIR", "./data"))

# 上传文件存放目录
UPLOAD_DIR = BASE_DIR / "uploads"

# 输出文件存放目录（下载的文件、清洗后的 JSON）
OUTPUT_DIR = BASE_DIR / "output"

# 确保目录存在（可选，但最好在启动时创建）
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


def _read_int_env(
    name: str, default: int, min_value: int = 1, max_value: int = 32
) -> int:
    """从环境变量读取整数，带默认值和范围校验。"""
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default

    try:
        value = int(raw)
    except ValueError as exc:
        raise RuntimeError(f"环境变量 {name} 必须是整数，当前为 {raw!r}") from exc

    if not (min_value <= value <= max_value):
        raise RuntimeError(
            f"环境变量 {name} 必须在 [{min_value}, {max_value}] 范围内，当前为 {value}"
        )

    return value


# Worker 协程数量
WORKER_COUNT = _read_int_env("WORKER_COUNT", default=3)


# JWT SECRET
JWT_SECRET = os.getenv("JWT_SECRET")
if not JWT_SECRET:
    raise RuntimeError("JWT_SECRET 未设置：在 .env 里加一行，并确认 compose 已注入")
if len(JWT_SECRET) < 32:
    raise RuntimeError("JWT_SECRET 长度必须 ≥ 32（生产密钥不能太短）")

JWT_ALGORITHM = "HS256"
JWT_EXPIRE_MINUTES = _read_int_env(
    "JWT_EXPIRE_MINUTES", default=30, min_value=1, max_value=1440
)

DATABASE_URL = os.getenv("DATABASE_URL")
if not DATABASE_URL:
    raise RuntimeError("DATABASE_URL 未设置")

ADMIN_DATABASE_URL = os.getenv("ADMIN_DATABASE_URL")
if not ADMIN_DATABASE_URL:
    raise RuntimeError("ADMIN_DATABASE_URL 未设置")

_queue_backend = os.getenv("QUEUE_BACKEND", "memory")
if _queue_backend not in ("memory", "redis"):
    raise RuntimeError(
        f"QUEUE_BACKEND 只能是 memory 或 redis，当前为 {_queue_backend!r}"
    )
QUEUE_BACKEND = _queue_backend
if QUEUE_BACKEND == "redis" and not os.getenv("REDIS_URL"):
    raise RuntimeError("QUEUE_BACKEND=redis 时 REDIS_URL 必填")

DB_POOL_SIZE = _read_int_env("DB_POOL_SIZE", 5)
DB_MAX_OVERFLOW = _read_int_env("DB_MAX_OVERFLOW", 10)
DB_ADMIN_POOL_SIZE = _read_int_env("DB_ADMIN_POOL_SIZE", 1)
DB_ADMIN_MAX_OVERFLOW = _read_int_env("DB_ADMIN_MAX_OVERFLOW", 0, min_value=0)

HEARTBEAT_SECONDS = _read_int_env("HEARTBEAT_SECONDS", 3, min_value=1, max_value=60)
LEASE_SECONDS = _read_int_env("LEASE_SECONDS", 8, min_value=1, max_value=300)

RETRY_MAX_ATTEMPTS = _read_int_env("RETRY_MAX_ATTEMPTS", 3)
RETRY_BASE_SECONDS = _read_int_env("RETRY_BASE_SECONDS", 5)
RETRY_MAX_DELAY = _read_int_env("RETRY_MAX_DELAY", 60, min_value=1, max_value=600)
JITTER = 0.5

QUEUE_MAX_LENGTH = _read_int_env(
    "QUEUE_MAX_LENGTH", 1000, min_value=1, max_value=100000
)
RETRY_AFTER_SECONDS = _read_int_env(
    "RETRY_AFTER_SECONDS", 60, min_value=1, max_value=600
)

CACHE_TTL = int(1800)

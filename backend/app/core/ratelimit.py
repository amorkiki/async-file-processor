import os
import time
import logging
from pathlib import Path
from app.core.redis_client import get_redis
from app.core.cache_keys import ratelimit_key

_SRC = Path(__file__).with_name("ratelimit.lua").read_text("utf-8")
RATE = float(os.getenv("RATE_LIMIT_RATE", "1"))
BURST = int(os.getenv("RATE_LIMIT_BURST", "10"))

logger = logging.getLogger(__name__)


async def allow(tenant_id: str) -> bool:
    now = int(time.time())
    try:
        r = await get_redis().eval(_SRC, 1, ratelimit_key(tenant_id), now, RATE, BURST)
    except Exception as exc:
        logger.warning("限流降级放行：%s", exc)
        return True
    return int(r) == 1

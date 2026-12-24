import asyncio
import signal
import logging
from prometheus_client import start_http_server
from app.core.config import WORKER_COUNT
from app.core.engine import start_engine, stop_engine, get_queue_manager
from app.core.lease import (
    lease_heartbeat_loop,
    get_lease_registry,
    reclaim_loop,
    rescan_pending,
    retry_loop,
)
from app.core.db import SessionLocal, AdminSessionLocal
from app.plugins.discovery import discover_plugins
from app.core.logging_config import setup_logging

setup_logging()
start_http_server(9101)

logger = logging.getLogger(__name__)


async def main() -> None:
    # 0 注册业务执行器
    discover_plugins()

    # ① start_engine()        → 起 N 个 worker 协程，开始消费队列
    # ② create_task(心跳)     → 起一个后台协程，周期性续租
    # ③ await stop.wait()     → 挂在这里，直到收到 SIGTERM / SIGINT
    # ④ 进程收到终止信号 → 事件循环把 stop.set() 排进回调 → wait() 返回
    # ⑤ 收尾：cancel 心跳 → stop_engine()
    await start_engine(worker_count=WORKER_COUNT)
    await rescan_pending(AdminSessionLocal, get_queue_manager())

    hb_task = asyncio.create_task(
        lease_heartbeat_loop(get_lease_registry(), SessionLocal)
    )
    rp_task = asyncio.create_task(reclaim_loop(AdminSessionLocal, get_queue_manager()))
    ry_task = asyncio.create_task(retry_loop(AdminSessionLocal, get_queue_manager()))

    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, stop.set)

    await stop.wait()

    for t in (hb_task, rp_task, ry_task):
        t.cancel()

    await asyncio.gather(hb_task, rp_task, ry_task, return_exceptions=True)

    await stop_engine()


if __name__ == "__main__":
    asyncio.run(main())

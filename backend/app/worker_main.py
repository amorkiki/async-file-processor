import asyncio
import signal
import logging

from app.core.config import QUEUE_BACKEND, WORKER_COUNT
from app.core.engine import start_engine, stop_engine

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-5s %(name)s | %(message)s",
)


async def main() -> None:
    await start_engine(worker_count=WORKER_COUNT)

    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, stop.set)

    await stop.wait()
    await stop_engine()


if __name__ == "__main__":
    asyncio.run(main())

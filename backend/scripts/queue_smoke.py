import asyncio
from app.core.config import QUEUE_BACKEND
from fastapi_async_lib.engine.queue_manager import QueueManager
from fastapi_async_lib.engine.redis_queue_manager import RedisQueueManager
from app.models import Task
import os


async def main() -> None:
    if QUEUE_BACKEND == "memory":
        q = QueueManager[Task]()
    else:
        q = RedisQueueManager[Task](os.environ["REDIS_URL"])

    fake_task = Task(id="smoke-0001", type="download", params={}, tenant_id="t-alpha")
    await q.put(fake_task)
    if QUEUE_BACKEND == "redis":
        print("put 后 tasks     =", await q._redis.lrange("queue:tasks", 0, -1))
        print("put 后 processing=", await q._redis.lrange("queue:processing", 0, -1))

    got = await q.get()
    print("get 拿到 id      =", got.id)
    if QUEUE_BACKEND == "redis":
        print("get 后 tasks     =", await q._redis.lrange("queue:tasks", 0, -1))
        print("get 后 processing=", await q._redis.lrange("queue:processing", 0, -1))

    await q.task_done(got)
    if QUEUE_BACKEND == "redis":
        print("done 后 processing=", await q._redis.lrange("queue:processing", 0, -1))
    print("SMOKE OK")


asyncio.run(main())

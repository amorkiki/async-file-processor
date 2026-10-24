import logging
from sqlalchemy import select
from sqlalchemy.orm.attributes import flag_modified
from app.core.db import SessionLocal
from app.models import Task, TaskType

logging.basicConfig()
logging.getLogger("sqlalchemy.engine").setLevel(logging.INFO)

SEED_ID = "test-task-0001"

# 0. 种子：按固定 id 认领，幂等，可反复跑
with SessionLocal() as s:
    seed = s.get(Task, SEED_ID)
    if seed is None:
        seed = Task(
            id=SEED_ID,
            type=TaskType.download,  # 取值域只有 download / process
            source_name="probe.pdf",  # 「文件是什么」记在这
            params={"format": "docx"},
        )
        s.add(seed)
        s.commit()
        print("已创建种子:", SEED_ID)
    else:
        print("种子已存在:", SEED_ID)
    TASK_ID = seed.id  # 主键不过期，commit 后仍可读


def probe(label, mutate):
    db = SessionLocal()
    try:
        t = db.get(Task, TASK_ID)
        print(f"\n=== {label} ===")
        print("改前 params:", dict(t.params), "| 在 dirty 里:", t in db.dirty)
        mutate(t)
        print("改后 params:", dict(t.params), "| 在 dirty 里:", t in db.dirty)
        print("--- flush 开始 ---")
        db.flush()
        print("--- flush 结束 ---")
    finally:
        db.rollback()
        db.close()


probe("A 改内部键", lambda t: t.params.__setitem__("format", "pdf"))
probe("B 整体重绑", lambda t: setattr(t, "params", {**t.params, "format": "pdf"}))


def c(t):
    t.params["format"] = "pdf"
    flag_modified(t, "params")


probe("C 原地改 + flag_modified", c)


from app.core.sqlstate import sqlstate_of, disposition, message_for

try:
    bad = Task(id="probe-bad", type="pdf")  # 故意非法
    db2 = SessionLocal()
    db2.add(bad)
    db2.flush()
except Exception as e:
    st = sqlstate_of(e)
    print(
        "SQLSTATE =",
        st,
        "| 处置 =",
        disposition(st),
        "| 文案 =",
        message_for(st, str(e)),
    )
finally:
    db2.rollback()
    db2.close()

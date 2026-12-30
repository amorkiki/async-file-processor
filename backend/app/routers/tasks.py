# tasks.py
import shutil
import logging
import asyncio
import json
from pathlib import Path
from fastapi import APIRouter, Depends, File, UploadFile, Header
from fastapi.responses import StreamingResponse, FileResponse
from sqlmodel import Session, select, func
from sqlalchemy.exc import IntegrityError
from uuid import UUID, uuid4
from datetime import datetime, timezone
from app.models import (
    Task,
    TaskCreate,
    TaskListResponse,
    TaskOut,
    TaskStatus,
    ErrorOut,
    CurrentUser,
)
from app.core.db import get_session
from app.core.deps import get_current_user
from app.core.engine import submit_task_to_queue, get_queue_manager
from app.core.config import UPLOAD_DIR, QUEUE_MAX_LENGTH, RETRY_AFTER_SECONDS
from app.core.sqlstate import sqlstate_of
from app.core.ratelimit import allow
from app.core.progress_bus import register, unregister
from app.core.errors import AppError, ErrorCode
from app.plugins.discovery import get_registry
from fastapi_async_lib.engine.state_machine import (
    create_task_state_machine,
    TransitionError,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/tasks", tags=["tasks"])


@router.get("/events", summary="返回SSE长连接", responses={401: {"model": ErrorOut}})
async def task_events(
    user: CurrentUser = Depends(get_current_user),
) -> StreamingResponse:

    async def gen():
        q = register(user.tenant_id)

        try:
            while True:
                try:
                    payload = await asyncio.wait_for(q.get(), timeout=15)
                    yield f"event: progress\ndata: {json.dumps(payload)}\n\n"
                except asyncio.TimeoutError:
                    yield ": keep-alive\n\n"
        finally:
            unregister(user.tenant_id, q)

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post(
    "/",
    status_code=202,
    summary="提交任务",
    description="提交一个异步任务（download 或 process）。任务进入队列后由后台 worker 执行，立即返回 task_id（202），不等待执行完成。",
    responses={
        422: {"model": ErrorOut, "description": "参数校验失败（非法 type 等）"},
        409: {"model": ErrorOut, "description": "同一 Idempotency-Key 对应不同请求"},
        429: {"model": ErrorOut, "description": "请求限流"},
    },
)
async def submit_task(
    payload: TaskCreate,
    user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_session),
    idem_key: str | None = Header(default=None, alias="Idempotency-Key"),
):
    # 0.检查管线： 幂等快路径 → 白名单 → 限流 → 闸门
    early = await check_idem_key(db, user.tenant_id, payload, idem_key)
    if early:
        return early
    ensure_known_type(payload.type)
    await check_rate_limit(user)
    await task_backpressure()

    # 1. create Task
    source_name = payload.params.get("source_name")
    task = Task(
        type=payload.type,
        params=payload.params,
        source_name=source_name,
        tenant_id=user.tenant_id,
        idempotency_key=idem_key,
    )

    # 2. 持久化到数据库
    db.add(task)
    try:
        db.commit()
    except IntegrityError as exc:  # 兜底 0.：并发双投
        db.rollback()
        if sqlstate_of(exc) != "23505" or not idem_key:
            raise
        exist = db.execute(
            select(Task).where(
                Task.tenant_id == user.tenant_id, Task.idempotency_key == idem_key
            )
        ).scalar_one_or_none()
        if exist is None:
            raise
        return {"task_id": exist.id}

    db.refresh(task)

    # 3. 放入队列（put 成功 → enqueued_at=now + commit；失败 → 保持 NULL、记日志、照样 202）
    if await submit_task_to_queue(task):
        task.enqueued_at = datetime.now(timezone.utc)
        db.commit()

    # 4. return task_id
    return {"task_id": task.id}


@router.get(
    "/{task_id}",
    response_model=TaskOut,
    summary="查询任务状态",
    description="按 task_id 查询任务的状态、进度与消息。任务完成后可去 output/ 目录查看产出文件。",
    responses={404: {"model": ErrorOut, "description": "任务不存在"}},
)
async def get_task(
    task_id: UUID,
    user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_session),
) -> TaskOut:
    task = (
        db.execute(
            select(Task).where(
                Task.id == str(task_id), Task.tenant_id == user.tenant_id
            )
        )
        .scalars()
        .first()
    )
    if task is None:
        raise AppError(
            status_code=404, code=ErrorCode.TASK_NOT_FOUND, message="Task not found"
        )
    return task


@router.get(
    "/",
    response_model=TaskListResponse,
    summary="查询历史任务列表",
    description="支持按状态过滤、分页、按创建时间降序排列。",
    responses={400: {"model": ErrorOut, "description": "参数校验失败"}},
)
async def list_tasks(
    status: TaskStatus | None = None,
    page: int = 1,
    size: int = 20,
    user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_session),
) -> TaskListResponse:
    if page < 1 or size < 1:
        raise AppError(
            status_code=400,
            code=ErrorCode.VALIDATION_FAILED,
            message="page 和 size 必须 >= 1",
        )

    # 构建基础查询，默认降序
    stmt = (
        select(Task)
        .where(Task.tenant_id == user.tenant_id)
        .order_by(Task.created_at.desc())
    )
    # 构建count查询
    count_stmt = (
        select(func.count()).select_from(Task).where(Task.tenant_id == user.tenant_id)
    )

    # 根据status动态过滤
    if status is not None:
        stmt = stmt.where(Task.status == status, Task.tenant_id == user.tenant_id)
        count_stmt = count_stmt.where(
            Task.status == status, Task.tenant_id == user.tenant_id
        )

    # 分页
    stmt = stmt.offset((page - 1) * size).limit(size)

    # 执行两次查询（同一个session下）
    items = db.execute(stmt).scalars().all()  # 提取 ORM 对象列表 (list[Task])
    total = db.execute(count_stmt).scalar()  # 直接取标量数值 (int)

    # 显式转换每个 Task 为 TaskOut
    items_out = [TaskOut.model_validate(item, from_attributes=True) for item in items]

    return TaskListResponse(
        items=items_out,
        total=total,
        page=page,
        size=size,
        pages=(total + size - 1) // size,
    )


@router.delete(
    "/{task_id}",
    status_code=200,
    summary="取消任务",
    description="取消 pending/running 状态的任务（协作式取消：设置 cancelled 标记，worker 在检查点停止）。已完成/已失败/已取消的任务不可取消。",
    responses={
        404: {"model": ErrorOut, "description": "任务不存在"},
        409: {
            "model": ErrorOut,
            "description": "任务已终态（done/failed/cancelled），无法取消",
        },
    },
)
async def delete_task(
    task_id: UUID,
    user: CurrentUser = Depends(get_current_user),
    db: Session = Depends(get_session),
) -> dict:
    task = (
        db.execute(
            select(Task).where(
                Task.id == str(task_id),
                Task.tenant_id == user.tenant_id,
            )
        )
        .scalars()
        .first()
    )
    if task is None:
        raise AppError(
            status_code=404, code=ErrorCode.TASK_NOT_FOUND, message="Task not found"
        )

    sm = create_task_state_machine()
    sm.reset(task.status.value)

    try:
        sm.transition_to(TaskStatus.cancelled.value)
    except TransitionError:
        raise AppError(
            status_code=409,
            code=ErrorCode.TASK_NOT_CANCELLABLE,
            message=f"任务当前状态 {task.status.value}，无法取消",
        )

    task.status = TaskStatus.cancelled
    task.message = "任务已取消"
    db.commit()
    return {"task_id": task.id, "status": task.status.value}


@router.post(
    "/upload",
    status_code=200,
    summary="上传文件",
    description="上传一个文件到服务器，返回服务器上的绝对路径。前端拿到路径后，再提交任务时使用该路径。",
)
async def upload_file(
    file: UploadFile = File(...),
    user: CurrentUser = Depends(get_current_user),
):
    # 1. 生成唯一文件名，避免冲突
    ext = file.filename.split(".")[-1] if "." in file.filename else "file"
    unique_name = f"{uuid4()}.{ext}"
    save_path = UPLOAD_DIR / unique_name

    # 2. 保存文件
    try:
        with open(save_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)
    except Exception as e:
        raise AppError(
            status_code=500,
            code=ErrorCode.UPLOAD_FAILED,
            message=f"文件保存失败: {str(e)}",
        )
    finally:
        await file.close()  # 确保文件句柄释放

    # 3. 返回绝对路径（前端将用它作为 file_path）
    return {"file_path": str(save_path.absolute())}


def ensure_known_type(task_type: str) -> None:
    known = get_registry().list()
    if task_type not in known:
        raise AppError(
            status_code=422,
            code=ErrorCode.UNKNOWN_TASK_TYPE,
            message=f"未知任务类型: {task_type}，可用: {sorted(known)}",
        )


async def check_idem_key(
    db, tenant_id: str, payload: TaskCreate, idem_key: str | None = None
) -> dict | None:
    if idem_key:
        exist = db.execute(
            select(Task).where(
                Task.tenant_id == tenant_id, Task.idempotency_key == idem_key
            )
        ).scalar_one_or_none()
        if exist:
            if exist.type != payload.type or exist.params != payload.params:
                raise AppError(
                    status_code=409,
                    code=ErrorCode.IDEMPOTENCY_CONFLICT,
                    message="同一 Idempotency-Key 对应不同请求",
                )
            return {"task_id": exist.id}
    else:
        return None


@router.get("/{task_id}/result")
async def download_result(
    task_id: str, user=Depends(get_current_user), db: Session = Depends(get_session)
):
    task = db.get(Task, task_id)  # RLS + tenant → 别人的 task 查不到 → 404
    if task.status != TaskStatus.done or not task.result_path:
        raise AppError(404, code=ErrorCode.CONFLICT, message="结果文件不存在")
    result = Path(task.result_path)
    if not result.is_file():
        raise AppError(404, code=ErrorCode.CONFLICT, message="结果文件不存在")
    return FileResponse(result, filename=result.name, media_type="application/json")


async def check_rate_limit(
    user: CurrentUser = Depends(get_current_user),
):
    if not await allow(user.tenant_id):
        raise AppError(
            status_code=429,
            code=ErrorCode.RATE_LIMITED,
            message="请求过于频繁，请稍后再试",
            headers={"Retry-After": "1"},
        )


async def task_backpressure():
    queue_manager = get_queue_manager()
    try:
        backlog = await queue_manager.length()
    except Exception:
        logger.exception("读取队列长度失败，按 fail-closed 拒绝")
        raise AppError(
            status_code=503,
            code=ErrorCode.QUEUE_UNKNOWN,
            message="队列状态未知，请稍后重试",
        )
    if backlog >= QUEUE_MAX_LENGTH:
        raise AppError(
            status_code=429,
            code=ErrorCode.QUEUE_FULL,
            message=f"队列已满，请约 {RETRY_AFTER_SECONDS} 秒后重试",
            headers={"Retry-After": str(RETRY_AFTER_SECONDS)},
        )

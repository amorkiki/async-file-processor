from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session, select, func
from app.models import (
    Task,
    CurrentUser,
    AdminTaskListResponse,
    AdminTaskOut,
    TaskStatus,
    ErrorOut,
)
from app.core.db import get_admin_session
from app.core.deps import require_role

router = APIRouter(prefix="/admin", tags=["admin"])


@router.get(
    "/tasks",
    response_model=AdminTaskListResponse,
    summary="管理员查询所有租户历史任务列表",
    description="支持按状态过滤、分页、按创建时间降序排列。",
    responses={400: {"model": ErrorOut, "description": "参数校验失败"}},
)
def list_all_tasks(
    user: CurrentUser = Depends(require_role("admin")),
    status: TaskStatus | None = None,
    tenant_id: str | None = None,
    page: int = 1,
    size: int = 20,
    db: Session = Depends(get_admin_session),
) -> AdminTaskListResponse:
    if page < 1 or size < 1:
        raise HTTPException(status_code=400, detail="page 和 size 必须 >= 1")

    stmt = select(Task)
    count_stmt = select(func.count()).select_from(Task)

    conditions = []
    if status is not None:
        conditions.append(Task.status == status)
    if tenant_id is not None:
        conditions.append(Task.tenant_id == tenant_id)
    if conditions:
        stmt = stmt.where(*conditions)
        count_stmt = count_stmt.where(*conditions)

    # 分页
    stmt = stmt.offset((page - 1) * size).limit(size)

    # 执行两次查询（同一个session下）
    items = db.execute(stmt.order_by(Task.created_at.desc())).scalars().all()
    total = db.execute(count_stmt).scalar()

    items_out = [
        AdminTaskOut.model_validate(item, from_attributes=True) for item in items
    ]

    return AdminTaskListResponse(
        items=items_out,
        total=total,
        page=page,
        size=size,
        pages=(total + size - 1) // size,
    )

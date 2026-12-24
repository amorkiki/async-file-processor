# models.py
from typing import Optional, Literal
from pydantic import BaseModel, EmailStr
from sqlmodel import SQLModel, Field
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
from app.core.errors import ErrorCode


from uuid import uuid4
from enum import Enum
from datetime import datetime, timezone


class Tenant(SQLModel, table=True):
    id: str = Field(
        default_factory=lambda: str(uuid4()), primary_key=True, nullable=False
    )
    name: str = Field(max_length=100, nullable=False)
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        sa_type=sa.DateTime(timezone=True),
        nullable=False,
    )


class User(SQLModel, table=True):
    __tablename__ = "users"
    __table_args__ = (
        sa.CheckConstraint("role IN ('admin','member')", name="ck_user_role_valid"),
    )
    id: str = Field(
        default_factory=lambda: str(uuid4()), primary_key=True, nullable=False
    )
    email: str = Field(max_length=255, nullable=False, unique=True)
    password_hash: str = Field(max_length=255, nullable=False)
    tenant_id: str = Field(foreign_key="tenant.id", nullable=False, index=True)
    role: str = Field(default="member", max_length=20, nullable=False)
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        sa_type=sa.DateTime(timezone=True),
        nullable=False,
    )
    updated_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        sa_type=sa.DateTime(timezone=True),
        nullable=False,
    )
    token_version: int = Field(default=0, nullable=False)


class RegisterIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=72)
    tenant_id: str


class RegisterOut(BaseModel):
    id: str


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1)


class ChangePwd(BaseModel):
    old_password: str = Field(min_length=1)
    new_password: str = Field(min_length=8, max_length=72)


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"


class CurrentUser(BaseModel):
    sub: str
    tenant_id: str
    role: str


class RoleIn(BaseModel):
    role: Literal["admin", "member"]


class TaskStatus(str, Enum):
    pending = "pending"
    running = "running"
    done = "done"
    failed = "failed"
    cancelled = "cancelled"


status_values = [f"'{item.value}'" for item in TaskStatus]


class Task(SQLModel, table=True):
    __table_args__ = (
        sa.Index("ix_task_status_created", "status", sa.text("created_at DESC")),
        sa.Index(
            "ix_task_lease",
            "status",
            "expire_at",
            postgresql_where=sa.text("status = 'running'"),
        ),
        sa.Index(
            "ix_task_retry",
            "next_retry_at",
            postgresql_where=sa.text(
                "status = 'pending' AND next_retry_at IS NOT NULL"
            ),
        ),
        sa.Index(
            "ix_task_idem",
            "tenant_id",
            "idempotency_key",
            unique=True,
            postgresql_where=sa.text("idempotency_key IS NOT NULL"),
        ),
        sa.CheckConstraint(
            f"status IN ({','.join(status_values)})",
            name="ck_status_valid",
        ),
    )
    id: str = Field(
        default_factory=lambda: str(uuid4()), primary_key=True, nullable=False
    )
    type: str = Field(nullable=False)
    source_name: Optional[str] = Field(default=None, nullable=True)
    params: dict = Field(
        sa_type=postgresql.JSONB(), default_factory=dict, nullable=False
    )
    status: TaskStatus = Field(default=TaskStatus.pending, nullable=False)
    progress: int = Field(default=0, nullable=False)
    message: str | None = None
    result_path: str | None = None
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        sa_type=sa.DateTime(timezone=True),
        nullable=False,
    )
    updated_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        sa_type=sa.DateTime(timezone=True),
        nullable=False,
        sa_column_kwargs={"onupdate": sa.func.now()},
    )
    tenant_id: str = Field(foreign_key="tenant.id", nullable=False, index=True)
    expire_at: datetime | None = Field(
        default=None, sa_type=sa.DateTime(timezone=True), nullable=True
    )
    lease_owner: str | None = Field(default=None, nullable=True)
    attempt: int = Field(default=0, nullable=False)
    next_retry_at: datetime | None = Field(
        default=None, sa_type=sa.DateTime(timezone=True), nullable=True
    )
    enqueued_at: datetime | None = Field(
        default=None, sa_type=sa.DateTime(timezone=True), nullable=True
    )
    idempotency_key: str | None = Field(default=None, nullable=True)


class TaskCreate(BaseModel):
    type: str
    params: dict


class TaskOut(BaseModel):
    id: str  # ← 从 Task 传进来，不是自己生成
    source_name: str | None = None
    type: str
    status: TaskStatus = TaskStatus.pending
    progress: int
    message: str | None = None
    created_at: datetime


class AdminTaskOut(TaskOut):
    tenant_id: str


class TaskListResponse(BaseModel):
    items: list[TaskOut]
    total: int
    page: int
    size: int
    pages: int


class AdminTaskListResponse(BaseModel):
    items: list[AdminTaskOut]
    total: int
    page: int
    size: int
    pages: int


class ErrorOut(BaseModel):
    code: ErrorCode  # 用 错误码类型
    message: str

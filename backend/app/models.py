# models.py
from typing import Optional
from pydantic import BaseModel
from sqlmodel import SQLModel, Field, JSON
import sqlalchemy as sa
from sqlalchemy import Index, CheckConstraint, text
from uuid import uuid4
from enum import Enum
from datetime import datetime, timezone


class TaskType(str, Enum):
    download = "download"
    process = "process"


class TaskStatus(str, Enum):
    pending = "pending"
    running = "running"
    done = "done"
    failed = "failed"
    cancelled = "cancelled"


status_values = [f"'{item.value}'" for item in TaskStatus]
type_values = [f"'{item.value}'" for item in TaskType]


class Task(SQLModel, table=True):
    __table_args__ = (
        Index("ix_task_status_created", "status", text("created_at DESC")),
        CheckConstraint(
            f"status IN ({','.join(status_values)})",
            name="ck_status_valid",
        ),
        CheckConstraint(
            f"type IN ({','.join(type_values)})",
            name="ck_type_valid",
        ),
    )
    id: str = Field(
        default_factory=lambda: str(uuid4()), primary_key=True, nullable=False
    )
    type: TaskType = Field(default=TaskType.download, nullable=False)
    source_name: Optional[str] = Field(default=None, nullable=True)
    params: dict = Field(sa_type=JSON, default_factory=dict, nullable=False)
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
        sa_column_kwargs={"onupdate": lambda: datetime.now(timezone.utc)},
        nullable=False,
    )


class Tenant(SQLModel, table=True):
    __tablename__ = "tenant"

    id: str = Field(default_factory=lambda: str(uuid4()), primary_key=True, nullable=False)
    name: str = Field(max_length=100, nullable=False)
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        sa_type=sa.DateTime(timezone=True),
        nullable=False,
    )


class User(SQLModel, table=True):
    # 注意：表名必须是 users —— "user" 是 PostgreSQL 保留字
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("role IN ('admin','member')", name="ck_user_role_valid"),
        Index("ix_users_email", "email", unique=True),
        Index("ix_users_tenant_id", "tenant_id"),
    )

    id: str = Field(default_factory=lambda: str(uuid4()), primary_key=True, nullable=False)
    email: str = Field(max_length=255, nullable=False)
    password_hash: str = Field(max_length=255, nullable=False)
    # ondelete 必须写进模型，否则 alembic check 会报「删外键又加外键」的假漂移
    tenant_id: str = Field(
        sa_column=sa.Column(
            "tenant_id",
            sa.String(36),
            sa.ForeignKey("tenant.id", ondelete="CASCADE"),
            nullable=False,
        )
    )
    role: str = Field(default="member", max_length=20, nullable=False)
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        sa_type=sa.DateTime(timezone=True),
        nullable=False,
    )
    updated_at: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc),
        sa_type=sa.DateTime(timezone=True),
        sa_column_kwargs={"onupdate": lambda: datetime.now(timezone.utc)},
        nullable=False,
    )


class TaskCreate(BaseModel):
    type: TaskType
    params: dict


class TaskOut(BaseModel):
    id: str  # ← 从 Task 传进来，不是自己生成
    source_name: str | None = None
    type: TaskType = TaskType.download
    status: TaskStatus = TaskStatus.pending
    progress: int
    message: str | None = None
    created_at: datetime


class TaskListResponse(BaseModel):
    items: list[TaskOut]
    total: int
    page: int
    size: int
    pages: int


class ErrorOut(BaseModel):
    code: int  # 用 HTTP 状态码本身当业务码
    message: str

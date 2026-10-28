"""task.tenant_id backfill

Revision ID: b0fac7bfeb3e
Revises: 83d94a3f32fc
Create Date: 2026-10-28 04:47:35.451207

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "b0fac7bfeb3e"
down_revision: Union[str, Sequence[str], None] = "83d94a3f32fc"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("task", sa.Column("tenant_id", sa.String(36), nullable=True))
    # 历史数据统一归属 t-alpha（开发期假设：M1 的 task 都是本地测试数据）
    op.execute("UPDATE task SET tenant_id = 't-alpha' WHERE tenant_id is NULL")
    op.alter_column("task", "tenant_id", nullable=False)
    # 所有查询都按 tenant_id 过滤
    op.create_index("ix_task_tenant_id", "task", ["tenant_id"])


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_task_tenant_id", table_name="task")
    op.drop_column("task", "tenant_id")

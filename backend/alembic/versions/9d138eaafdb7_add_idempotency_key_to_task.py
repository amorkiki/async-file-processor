"""add idempotency_key to task

Revision ID: 9d138eaafdb7
Revises: 806f66c1f698
Create Date: 2026-12-06 06:04:43.008316

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "9d138eaafdb7"
down_revision: Union[str, Sequence[str], None] = "806f66c1f698"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "task", sa.Column("idempotency_key", sa.String(length=80), nullable=True)
    )
    op.create_index(
        "ix_task_idem",
        "task",
        ["tenant_id", "idempotency_key"],
        unique=True,
        postgresql_where=sa.text("idempotency_key IS NOT NULL"),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_task_idem", table_name="task")
    op.drop_column("task", "idempotency_key")

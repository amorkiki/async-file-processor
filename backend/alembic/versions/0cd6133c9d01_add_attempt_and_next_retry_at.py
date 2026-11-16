"""add attempt and next_retry_at

Revision ID: 0cd6133c9d01
Revises: db8ddcfb17c2
Create Date: 2026-11-13 06:19:17.403424

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "0cd6133c9d01"
down_revision: Union[str, Sequence[str], None] = "db8ddcfb17c2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "task",
        sa.Column(
            "attempt",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("0"),
        ),
    )
    op.add_column(
        "task", sa.Column("next_retry_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.create_index(
        "ix_task_retry",
        "task",
        ["next_retry_at"],
        unique=False,
        postgresql_where=sa.text("status = 'pending' AND next_retry_at IS NOT NULL"),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_task_retry", table_name="task")
    op.drop_column("task", "next_retry_at")
    op.drop_column("task", "attempt")

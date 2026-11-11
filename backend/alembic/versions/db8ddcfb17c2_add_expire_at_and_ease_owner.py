"""add expire_at and lease_owner

Revision ID: db8ddcfb17c2
Revises: bab3d493d742
Create Date: 2026-11-09 09:45:04.215417

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "db8ddcfb17c2"
down_revision: Union[str, Sequence[str], None] = "bab3d493d742"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("task", sa.Column("expire_at", sa.DateTime(timezone=True)))
    op.add_column("task", sa.Column("lease_owner", sa.String(64)))
    op.create_index(
        "ix_task_lease",
        "task",
        ["status", "expire_at"],
        unique=False,
        postgresql_where=sa.text("status = 'running'"),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index("ix_task_lease", table_name="task")
    op.drop_column("task", "expire_at")
    op.drop_column("task", "lease_owner")

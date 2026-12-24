"""add enqueued_at to task

Revision ID: c9ee57b5da80
Revises: 9d138eaafdb7
Create Date: 2026-12-23 12:45:18.380153

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "c9ee57b5da80"
down_revision: Union[str, Sequence[str], None] = "9d138eaafdb7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "task",
        sa.Column("enqueued_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("task", "enqueued_at")

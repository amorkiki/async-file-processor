"""update type and remove ck_type_valid


Revision ID: 806f66c1f698
Revises: 0cd6133c9d01
Create Date: 2026-11-18 11:32:39.737491

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "806f66c1f698"
down_revision: Union[str, Sequence[str], None] = "0cd6133c9d01"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.drop_constraint("ck_type_valid", "task", type_="check")
    op.alter_column(
        "task",
        "type",
        existing_type=sa.Enum("download", "process", name="tasktype"),
        type_=sa.String(),
        existing_nullable=False,
        postgresql_using="type::text",
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.alter_column(
        "task",
        "type",
        type_=sa.Enum("download", "process", name="tasktype"),
        existing_type=sa.String(),
        existing_nullable=False,
        postgresql_using="type::tasktype",
    )
    op.create_check_constraint(
        "ck_type_valid", "task", "type IN ('download','process')"
    )

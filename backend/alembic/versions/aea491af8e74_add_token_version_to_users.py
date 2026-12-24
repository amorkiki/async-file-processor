"""add token_version to users

Revision ID: aea491af8e74
Revises: c9ee57b5da80
Create Date: 2026-12-24 22:05:03.805186

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "aea491af8e74"
down_revision: Union[str, Sequence[str], None] = "c9ee57b5da80"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "users",
        sa.Column("token_version", sa.Integer(), nullable=False, server_default="0"),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("users", "token_version")

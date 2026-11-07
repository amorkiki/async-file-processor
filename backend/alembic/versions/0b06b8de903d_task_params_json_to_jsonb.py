"""task.params json to jsonb

Revision ID: 0b06b8de903d
Revises: 9824fef48754
Create Date: 2026-10-31 08:39:40.796169

"""

from typing import Sequence, Union

from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "0b06b8de903d"
down_revision: Union[str, Sequence[str], None] = "9824fef48754"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.alter_column("task", "params", type_=postgresql.JSONB(), existing_nullable=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.alter_column("task", "params", type_=postgresql.JSON(), existing_nullable=False)

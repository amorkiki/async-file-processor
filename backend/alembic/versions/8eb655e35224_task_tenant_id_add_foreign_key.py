"""task.tenant_id add foreign_key

Revision ID: 8eb655e35224
Revises: b0fac7bfeb3e
Create Date: 2026-10-28 05:05:50.397199

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "8eb655e35224"
down_revision: Union[str, Sequence[str], None] = "b0fac7bfeb3e"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_foreign_key("fk_task_tenant_id", "task", "tenant", ["tenant_id"], ["id"])


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint("fk_task_tenant_id", "task", type_="foreignkey")

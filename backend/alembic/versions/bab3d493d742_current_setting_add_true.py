"""current_setting add true

Revision ID: bab3d493d742
Revises: 0b06b8de903d
Create Date: 2026-11-04 12:07:31.317981

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "bab3d493d742"
down_revision: Union[str, Sequence[str], None] = "0b06b8de903d"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.execute("""
        ALTER POLICY task_tenant_isolation ON task
            USING       (tenant_id = nullif(current_setting('app.tenant_id', true), '')::text)
            WITH CHECK  (tenant_id = nullif(current_setting('app.tenant_id', true), '')::text)
        """)


def downgrade() -> None:
    """Downgrade schema."""
    op.execute("""
        ALTER POLICY task_tenant_isolation ON task
            USING       (tenant_id = current_setting('app.tenant_id')::text)
            WITH CHECK  (tenant_id = current_setting('app.tenant_id')::text)
        """)

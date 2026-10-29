"""task rls policy

Revision ID: 9824fef48754
Revises: 8eb655e35224
Create Date: 2026-10-29 06:07:44.923232

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "9824fef48754"
down_revision: Union[str, Sequence[str], None] = "8eb655e35224"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.execute("ALTER TABLE task ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE task FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY task_tenant_isolation ON task
            USING       (tenant_id = current_setting('app.tenant_id')::text)
            WITH CHECK  (tenant_id = current_setting('app.tenant_id')::text)
    """)


def downgrade() -> None:
    """Downgrade schema."""
    op.execute("DROP POLICY IF EXISTS task_tenant_isolation ON task")
    op.execute("ALTER TABLE task NO FORCE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE task DISABLE ROW LEVEL SECURITY")

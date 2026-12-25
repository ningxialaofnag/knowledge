"""Restore workflows.is_enabled for the personal 1.6.6 runtime.

The transferred preview route applied upstream migration 0074 which dropped
the column, while the personal 1.6.6 workflow ORM still reads it.  Re-add the
column only when it is missing; all existing rows default to enabled.  No other
workflow data is changed.
"""

import sqlalchemy as sa
from alembic import op

revision = '0081_restore_workflow_is_enabled'
down_revision = '0080_merge_product_branch'
branch_labels = None
depends_on = None


def _has_is_enabled() -> bool:
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    if not inspector.has_table('workflows'):
        return True
    return any(column['name'] == 'is_enabled' for column in inspector.get_columns('workflows'))


def upgrade() -> None:
    if _has_is_enabled():
        return
    op.add_column(
        'workflows',
        sa.Column('is_enabled', sa.Boolean(), nullable=False, server_default=sa.true()),
    )


def downgrade() -> None:
    # Deliberately a no-op: the column belongs to the personal 1.6.6 model.
    # Dropping it again would break the runtime being restored here.
    pass

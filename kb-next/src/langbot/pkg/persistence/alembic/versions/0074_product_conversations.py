"""Create product_conversations for the product Web/chat entry."""

import sqlalchemy as sa
from alembic import op

revision = '0074_product_conversations'
down_revision = '0073_message_conversion'
branch_labels = None
depends_on = None


def upgrade():
    conn = op.get_bind()
    if sa.inspect(conn).has_table('product_conversations'):
        return
    op.create_table(
        'product_conversations',
        sa.Column('uuid', sa.String(255), primary_key=True),
        sa.Column('workspace_uuid', sa.String(36), nullable=False),
        sa.Column('title', sa.String(255), nullable=False, server_default=''),
        sa.Column('kind', sa.String(32), nullable=False, server_default='chat'),
        sa.Column('source', sa.String(32), nullable=False, server_default='web'),
        sa.Column('agent_uuid', sa.String(255), nullable=True),
        sa.Column('model_uuid', sa.String(255), nullable=True),
        sa.Column('material_sid', sa.String(255), nullable=True),
        sa.Column('legacy', sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column('read_only', sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column('archived', sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column('created_at', sa.DateTime, nullable=False),
        sa.Column('updated_at', sa.DateTime, nullable=False),
        sa.Column('meta_json', sa.Text, nullable=True),
    )
    op.create_index(
        'ix_product_conversations_workspace_source',
        'product_conversations',
        ['workspace_uuid', 'source'],
    )
    op.create_index(
        'ix_product_conversations_workspace_updated',
        'product_conversations',
        ['workspace_uuid', 'updated_at'],
    )


def downgrade():
    conn = op.get_bind()
    if not sa.inspect(conn).has_table('product_conversations'):
        return
    op.drop_table('product_conversations')

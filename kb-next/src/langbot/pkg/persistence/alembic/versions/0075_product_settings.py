"""Create product_settings and product_schema_meta for field ownership."""

import sqlalchemy as sa
from alembic import op

revision = '0075_product_settings'
down_revision = '0074_product_conversations'
branch_labels = None
depends_on = None


def upgrade():
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    if not inspector.has_table('product_settings'):
        op.create_table(
            'product_settings',
            sa.Column('key', sa.String(128), primary_key=True),
            sa.Column('value_json', sa.Text, nullable=False),
            sa.Column('updated_at', sa.DateTime, nullable=False),
            sa.Column('updated_by', sa.String(128), nullable=False, server_default='local-service'),
            sa.Column('description', sa.Text, nullable=True),
        )
    if not inspector.has_table('product_schema_meta'):
        op.create_table(
            'product_schema_meta',
            sa.Column('key', sa.String(128), primary_key=True),
            sa.Column('value_json', sa.Text, nullable=False),
            sa.Column('updated_at', sa.DateTime, nullable=False),
        )


def downgrade():
    conn = op.get_bind()
    inspector = sa.inspect(conn)
    if inspector.has_table('product_schema_meta'):
        op.drop_table('product_schema_meta')
    if inspector.has_table('product_settings'):
        op.drop_table('product_settings')

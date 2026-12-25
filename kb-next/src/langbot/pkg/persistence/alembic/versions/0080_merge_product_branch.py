"""Compatibility bridge for the personal 1.6.6 branch on existing 0080 data.

The current personal data was advanced to revision 0080 by the transferred
preview route while this branch still ends at 0075.  The bridge is a no-op:
it only lets the personal 1.6.6 runtime recognise the existing revision and
start without touching its tables or data.  Fresh 1.6.6 data roots migrate
through this revision as well.
"""

revision = '0080_merge_product_branch'
down_revision = '0075_product_settings'
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass

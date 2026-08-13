"""drop unused my_sell_listings columns

Revision ID: 7a2b3c4d5e6f
Revises: 6f1a2c3d4e5f
Create Date: 2026-08-12 19:00:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = '7a2b3c4d5e6f'
down_revision: str | Sequence[str] | None = '6f1a2c3d4e5f'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Drop the sold/profit columns - the full sell record lives in deal_history."""
    with op.batch_alter_table('my_sell_listings') as batch_op:
        batch_op.drop_column('sold_at')
        batch_op.drop_column('sold_price_usd')
        batch_op.drop_column('profit_loss_usd')
        batch_op.drop_column('profit_loss_pct')
        batch_op.drop_column('sell_meta')


def downgrade() -> None:
    """Re-add the columns (nullable)."""
    with op.batch_alter_table('my_sell_listings') as batch_op:
        batch_op.add_column(sa.Column('sold_at', sa.DateTime(), nullable=True))
        batch_op.add_column(sa.Column('sold_price_usd', sa.Float(), nullable=True))
        batch_op.add_column(sa.Column('profit_loss_usd', sa.Float(), nullable=True))
        batch_op.add_column(sa.Column('profit_loss_pct', sa.Float(), nullable=True))
        batch_op.add_column(sa.Column('sell_meta', sa.JSON(), nullable=True))

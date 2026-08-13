"""add buy_order_log

Revision ID: 8b3c4d5e6f70
Revises: 7a2b3c4d5e6f
Create Date: 2026-08-13 21:50:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = '8b3c4d5e6f70'
down_revision: str | Sequence[str] | None = '7a2b3c4d5e6f'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Immutable log of buy-order placements (keeps the buy meta)."""
    op.create_table(
        'buy_order_log',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('game', sa.String(length=50), nullable=False),
        sa.Column('market_hash_name', sa.String(length=255), nullable=False),
        sa.Column('steam_buy_order_id', sa.String(length=50), nullable=True),
        sa.Column('bid_price_usd', sa.Float(), nullable=True),
        sa.Column('placed_at', sa.DateTime(), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.Column('buy_meta', sa.JSON(), nullable=True),
        sa.Column('filled_at', sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_buy_order_log_market_hash_name', 'buy_order_log', ['market_hash_name'])


def downgrade() -> None:
    op.drop_index('ix_buy_order_log_market_hash_name', table_name='buy_order_log')
    op.drop_table('buy_order_log')

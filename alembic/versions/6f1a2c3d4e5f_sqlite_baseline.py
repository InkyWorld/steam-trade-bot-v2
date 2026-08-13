"""sqlite baseline

Revision ID: 6f1a2c3d4e5f
Revises:
Create Date: 2026-08-12 10:40:00.000000

"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = '6f1a2c3d4e5f'
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'run_logs',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('stage', sa.String(length=50), nullable=False),
        sa.Column('game', sa.String(length=50), server_default='', nullable=False),
        sa.Column('status', sa.String(length=20), nullable=False),
        sa.Column('started_at', sa.DateTime(), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.Column('finished_at', sa.DateTime(), nullable=True),
        sa.Column('log_file_path', sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_table(
        'all_items_filtered',
        sa.Column('market_hash_name', sa.String(length=255), nullable=False),
        sa.Column('game', sa.String(length=50), nullable=False),
        sa.Column('run_log_id', sa.Integer(), nullable=False),
        sa.Column('sales', sa.Integer(), server_default='0', nullable=False),
        sa.Column('sales_720h', sa.Integer(), server_default='0', nullable=False),
        sa.Column('median_price', sa.Float(), nullable=False),
        sa.Column('last_price', sa.Float(), nullable=True),
        sa.Column('collected_at', sa.DateTime(), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.ForeignKeyConstraint(['run_log_id'], ['run_logs.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('market_hash_name', 'game', name='pk_items_marketdb_hash_game'),
    )
    op.create_table(
        'order_book_snapshots',
        sa.Column('market_hash_name', sa.String(length=255), nullable=False),
        sa.Column('game', sa.String(length=50), nullable=False),
        sa.Column('captured_at', sa.DateTime(), nullable=False),
        sa.Column('raw_data', sa.JSON(), nullable=False),
        sa.ForeignKeyConstraint(
            ['market_hash_name', 'game'],
            ['all_items_filtered.market_hash_name', 'all_items_filtered.game'],
            ondelete='CASCADE',
            name='fk_order_book_snapshots_item',
        ),
        sa.PrimaryKeyConstraint('market_hash_name', 'game', name='pk_order_book_snapshots'),
    )
    op.create_table(
        'price_history',
        sa.Column('market_hash_name', sa.String(length=255), nullable=False),
        sa.Column('game', sa.String(length=50), nullable=False),
        sa.Column('date', sa.Date(), nullable=False),
        sa.Column('median_price', sa.Float(), nullable=False),
        sa.Column('volume', sa.Integer(), server_default='0', nullable=False),
        sa.Column('captured_at', sa.DateTime(), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.ForeignKeyConstraint(
            ['market_hash_name', 'game'],
            ['all_items_filtered.market_hash_name', 'all_items_filtered.game'],
            ondelete='CASCADE',
            name='fk_price_history_item',
        ),
        sa.PrimaryKeyConstraint('market_hash_name', 'game', 'date', name='pk_price_history'),
    )
    op.create_table(
        'filtered_by_evaluation_criteria',
        sa.Column('market_hash_name', sa.String(length=255), nullable=False),
        sa.Column('game', sa.String(length=50), nullable=False),
        sa.Column('sales', sa.Integer(), nullable=False),
        sa.Column('monthly_sales', sa.Integer(), nullable=False),
        sa.Column('buy_price', sa.Float(), nullable=False),
        sa.Column('realistic_sell_price', sa.Float(), nullable=False),
        sa.Column('sell_order_price', sa.Float(), nullable=False),
        sa.Column('profit_pct', sa.Float(), nullable=False),
        sa.Column('filtered_at', sa.DateTime(), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.ForeignKeyConstraint(
            ['market_hash_name', 'game'],
            ['all_items_filtered.market_hash_name', 'all_items_filtered.game'],
            ondelete='CASCADE',
            name='fk_filtered_by_evaluation_criteria_item',
        ),
        sa.PrimaryKeyConstraint('market_hash_name', 'game', name='pk_filtered_by_evaluation_criteria'),
    )
    op.create_table(
        'my_buy_orders',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('game', sa.String(length=50), nullable=False),
        sa.Column('market_hash_name', sa.String(length=255), nullable=False),
        sa.Column('placed_at', sa.DateTime(), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
        sa.Column('quantity', sa.Integer(), server_default='1', nullable=False),
        sa.Column('bid_price_usd', sa.Float(), nullable=True),
        sa.Column('steam_buy_order_id', sa.String(length=50), nullable=True),
        sa.Column('buy_meta', sa.JSON(), nullable=True),
        sa.Column('error', sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_table(
        'my_sell_listings',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('game', sa.String(length=50), nullable=False),
        sa.Column('market_hash_name', sa.String(length=255), nullable=False),
        sa.Column('bought_at', sa.DateTime(), nullable=True),
        sa.Column('buy_price_usd', sa.Float(), nullable=True),
        sa.Column('banned_to', sa.DateTime(), nullable=True),
        sa.Column('asset_id', sa.String(length=40), nullable=True),
        sa.Column('context_id', sa.String(length=10), nullable=True),
        sa.Column('steam_listing_id', sa.String(length=40), nullable=True),
        sa.Column('status', sa.String(length=10), nullable=False),
        sa.Column('listed_at', sa.DateTime(), nullable=True),
        sa.Column('sell_price_usd', sa.Float(), nullable=True),
        sa.Column('estimated_profit_pct', sa.Float(), nullable=True),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_table(
        'deal_history',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('game', sa.String(length=50), nullable=False),
        sa.Column('market_hash_name', sa.String(length=255), nullable=False),
        sa.Column('asset_id', sa.String(length=40), nullable=True),
        sa.Column('bought_at', sa.DateTime(), nullable=True),
        sa.Column('buy_price_usd', sa.Float(), nullable=True),
        sa.Column('realistic_sell_price_usd_at_buy_moment', sa.Float(), nullable=True),
        sa.Column('estimated_profit_pct', sa.Float(), nullable=True),
        sa.Column('buy_meta', sa.JSON(), nullable=True),
        sa.Column('sold_at', sa.DateTime(), nullable=True),
        sa.Column('sell_price_usd', sa.Float(), nullable=True),
        sa.Column('sell_meta', sa.JSON(), nullable=True),
        sa.Column('real_profit_usd', sa.Float(), nullable=True),
        sa.Column('real_profit_pct', sa.Float(), nullable=True),
        sa.PrimaryKeyConstraint('id'),
    )
    # ### end Alembic commands ###


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table('deal_history')
    op.drop_table('my_sell_listings')
    op.drop_table('my_buy_orders')
    op.drop_table('filtered_by_evaluation_criteria')
    op.drop_table('price_history')
    op.drop_table('order_book_snapshots')
    op.drop_table('all_items_filtered')
    op.drop_table('run_logs')
    # ### end Alembic commands ###

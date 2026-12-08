"""ticks: last traded qty and total buy/sell qty (C20, for the buyer/seller candles)

Revision ID: 0010
Revises: 0009
"""

from alembic import op

revision = "0010"
down_revision = "0009"


def upgrade() -> None:
    # nullable, no default: allowed on a compressed hypertable; older rows stay NULL
    for col in ("last_qty", "total_buy_qty", "total_sell_qty"):
        op.execute(f"ALTER TABLE ticks ADD COLUMN {col} double precision")


def downgrade() -> None:
    for col in ("last_qty", "total_buy_qty", "total_sell_qty"):
        op.execute(f"ALTER TABLE ticks DROP COLUMN {col}")

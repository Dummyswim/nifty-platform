"""tick_depth: all 5 bid/ask levels of full-mode ticks (hypertable, compressed after 7 days)

Kite sends them in every full packet; until now only level 1 was kept (in `ticks`). Arrays are
best-first, length 5; an empty level is NULL in all three arrays.

Revision ID: 0011
Revises: 0010
"""

from alembic import op

revision = "0011"
down_revision = "0010"


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE tick_depth (
          instrument_id text NOT NULL,
          ts_exchange timestamptz NOT NULL,
          ts_received timestamptz NOT NULL,
          bid_px double precision[] NOT NULL,
          bid_qty double precision[] NOT NULL,
          bid_orders int[] NOT NULL,
          ask_px double precision[] NOT NULL,
          ask_qty double precision[] NOT NULL,
          ask_orders int[] NOT NULL
        )
        """
    )
    op.execute(
        "SELECT create_hypertable('tick_depth', 'ts_exchange', chunk_time_interval => INTERVAL '1 day')"
    )
    op.execute(
        "CREATE INDEX tick_depth_inst_ts_idx ON tick_depth (instrument_id, ts_exchange DESC)"
    )
    op.execute(
        "ALTER TABLE tick_depth SET (timescaledb.compress, timescaledb.compress_segmentby = "
        "'instrument_id', timescaledb.compress_orderby = 'ts_exchange DESC')"
    )
    op.execute("SELECT add_compression_policy('tick_depth', INTERVAL '7 days')")


def downgrade() -> None:
    op.execute("DROP TABLE tick_depth")

"""session_closes: the exchange's official close per instrument and session

Revision ID: 0009
Revises: 0008
"""

from alembic import op

revision = "0009"
down_revision = "0008"


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE session_closes (
          instrument_id text NOT NULL REFERENCES instruments (instrument_id),
          session_date date NOT NULL,
          close double precision NOT NULL,
          provider text NOT NULL,
          fetched_at timestamptz NOT NULL DEFAULT now(),
          PRIMARY KEY (instrument_id, session_date)
        )
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE session_closes")

"""Bound callback delivery retries and expose exhausted notifications."""

import os
from alembic import op

revision = "0002"
down_revision = "0001"


def upgrade():
    if os.environ["DB_OWNER"] == "payments":
        op.execute("ALTER TABLE callbacks ADD COLUMN failures integer NOT NULL DEFAULT 0")
        op.execute("CREATE INDEX callback_order ON callbacks(order_id)")


def downgrade():
    if os.environ["DB_OWNER"] == "payments":
        op.execute("DROP INDEX callback_order")
        op.execute("ALTER TABLE callbacks DROP COLUMN failures")

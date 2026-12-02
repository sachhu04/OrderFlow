"""Initial service-owned schemas, each applied to its own database."""

import os
from pathlib import Path
from alembic import op

revision = "0001"
down_revision = None


def upgrade():
    service = os.environ["DB_OWNER"]
    if service not in {"orders", "inventory", "payments"}:
        raise ValueError("Unknown database owner")
    sql = (Path(__file__).parent / f"{service}_0001.sql").read_text()
    for statement in sql.split(";"):
        if statement.strip():
            op.execute(statement)


def downgrade():
    raise RuntimeError("Initial database baseline. Restore a database backup to roll back.")

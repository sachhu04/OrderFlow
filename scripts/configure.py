"""Create local-only credentials once. Never overwrite an existing installation."""

import os
import secrets
from pathlib import Path

root = Path(__file__).resolve().parents[1]
path = root / ".env"
if not path.exists():
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_EXCL | os.O_CREAT, 0o600), "w") as f:
        f.write((root / ".env.example").read_text() + "\n")
        for key in (
            "POSTGRES_PASSWORD",
            "ORDERS_PASSWORD",
            "INVENTORY_PASSWORD",
            "PAYMENTS_PASSWORD",
            "JWT_SECRET",
            "INTERNAL_TOKEN",
            "ADMIN_PASSWORD",
            "GRAFANA_PASSWORD",
        ):
            f.write(f"{key}={secrets.token_hex(24)}\n")
print("Local configuration ready in .env")

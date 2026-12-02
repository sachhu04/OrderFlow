import os
import subprocess
import sys


def test_production_disables_faults_even_with_enable_flag():
    # Import in a fresh process so the test exercises startup-time configuration.
    env = {
        **os.environ,
        "APP_ENV": "production",
        "ENABLE_FAULTS": "1",
        "DATABASE_URL": "postgresql+psycopg://localhost/test",
        "REDIS_URL": "redis://localhost/0",
        "INTERNAL_TOKEN": "x" * 48,
    }
    subprocess.run(
        [
            sys.executable,
            "-c",
            """
from fastapi import HTTPException
from shared.http import check_scenario, create_app
app=create_app("test")
assert "/internal/v1/faults/hold" not in app.openapi()["paths"]
check_scenario("success")
try:
    check_scenario("timeout")
except HTTPException as exc:
    assert exc.status_code == 403
else:
    raise AssertionError("Production accepted a fault scenario")
""",
        ],
        env=env,
        check=True,
    )

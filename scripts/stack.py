"""Local Compose lifecycle. Secrets reach docker exec via environment names only."""

import argparse
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def settings():
    values = {}
    for line in (ROOT / ".env").read_text().splitlines():
        if line.strip() and not line.startswith("#"):
            key, value = line.split("=", 1)
            values[key] = value
    return {**values, **os.environ}


def compose(*args, env=None, **kwargs):
    return subprocess.run(
        ["docker", "compose", *args], cwd=ROOT, env=env or settings(), check=True, **kwargs
    )


def seed(env):
    compose("exec", "-T", "inventory", "python", "-m", "scripts.seed", env=env)
    compose(
        "exec",
        "-T",
        "-e",
        "ADMIN_EMAIL",
        "-e",
        "ADMIN_PASSWORD",
        "orders",
        "python",
        "-m",
        "scripts.seed",
        env=env,
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "command",
        choices=[
            "up",
            "observe",
            "seed",
            "migrate",
            "down",
            "logs",
            "lab",
            "reset-faults",
            "observe-lab",
        ],
    )
    args = parser.parse_args()
    subprocess.run([sys.executable, "scripts/configure.py"], cwd=ROOT, check=True)
    env = settings()
    if args.command in ("lab", "observe-lab", "reset-faults"):
        env.update(
            COMPOSE_PROJECT_NAME="orderflow-lab",
            GATEWAY_PORT="18080",
            ENABLE_FAULTS="1",
            PROMETHEUS_PORT="19090",
            LOKI_PORT="13100",
            JAEGER_PORT="26686",
            GRAFANA_PORT="13001",
        )
    files = ["-f", "docker-compose.yml", "-f", "compose.observability.yml"]
    if args.command in ("up", "lab", "observe", "observe-lab", "reset-faults"):
        if args.command in ("observe", "observe-lab"):
            env["OTEL_ENDPOINT"] = "http://collector:4318"
        if args.command == "reset-faults":
            env["ENABLE_FAULTS"] = "0"
        compose("build", "orders", "frontend", env=env)
        compose(
            *(files if args.command in ("observe", "observe-lab") else []),
            "up",
            "-d",
            "--wait",
            "--wait-timeout",
            "180",
            env=env,
        )
        seed(env)
    elif args.command == "seed":
        seed(env)
    elif args.command == "migrate":
        for service in ("orders", "inventory", "payments"):
            compose("exec", "-T", service, "alembic", "upgrade", "head", env=env)
    elif args.command == "down":
        compose(*files, "down", env=env)
    else:
        compose(*files, "logs", "--tail", "80", "-f", env=env)


if __name__ == "__main__":
    main()

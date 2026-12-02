"""Execute the browser matrix with its pinned Linux engines against the lab."""

import subprocess
from scripts.stack import ROOT, settings


def main():
    mounts = [
        argument
        for path in ("tests", "scripts", "pyproject.toml")
        for argument in ("--mount", f"type=bind,src={ROOT / path},dst=/repo/{path},readonly")
    ]
    subprocess.run(
        [
            "docker",
            "run",
            "--rm",
            "--network",
            "orderflow-lab_default",
            "--shm-size=1g",
            "--env",
            "ORDERFLOW_LIVE=1",
            "--env",
            "ORDERFLOW_BROWSER_BASE=http://gateway",
            "--env",
            "ADMIN_EMAIL",
            "--env",
            "ADMIN_PASSWORD",
            *mounts,
            "-w",
            "/repo",
            "mcr.microsoft.com/playwright/python:v1.56.0-noble",
            "sh",
            "-ec",
            "pip install -q playwright==1.56.0 pytest==8.4.2 httpx==0.28.1 && "
            "python -m pytest -p no:cacheprovider -q tests/e2e/test_browser.py",
        ],
        env=settings(),
        check=True,
    )


if __name__ == "__main__":
    main()

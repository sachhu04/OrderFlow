"""Run a closed-loop load sample and validate every accepted order afterward."""

import json
import os
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path
from scripts import lab
from scripts.stack import ROOT


def main():
    lab.require_lab()
    operator = lab.admin()
    regular, limited = lab.product(operator, 10000), lab.product(operator, 5)
    users = int(os.getenv("LOAD_USERS", "12"))
    seconds = int(os.getenv("LOAD_SECONDS", "20"))
    out = ROOT / ".local" / "load"
    out.mkdir(parents=True, exist_ok=True)
    prefix = out / "latest"
    with tempfile.TemporaryDirectory() as tmp:
        receipts = Path(tmp) / "receipts"
        receipts.touch()
        fixtures = Path(tmp) / "fixtures"
        fixtures.write_text(
            json.dumps(
                {
                    "tokens": lab.fixtures(users),
                    "regular": regular,
                    "limited": limited,
                    "receipts": str(receipts),
                    "final_stats": str(out / "final_stats.json"),
                }
            )
        )
        command = [
            str(Path(sys.executable).parent / "locust"),
            "-f",
            "tests/load/locustfile.py",
            "--headless",
            "-u",
            str(users),
            "-r",
            str(users),
            "-t",
            str(seconds) + "s",
            "--host",
            lab.BASE,
            "--csv",
            str(prefix),
            "--only-summary",
        ]
        result = subprocess.run(
            command, env={**os.environ, "ORDERFLOW_LOAD_FIXTURES": str(fixtures)}, cwd=ROOT
        )
        accepted = [json.loads(line) for line in receipts.read_text().splitlines()]
    counts = Counter()
    for order in accepted:
        detail = lab.wait(operator, order["id"], timeout=180)
        counts[("limited" if order["product"] == limited else "regular", detail["state"])] += 1
    received = sum(n for (k, _), n in counts.items() if k == "limited")
    assert counts["limited", "CONFIRMED"] == min(5, received)
    assert counts["regular", "CONFIRMED"] == sum(n for (k, _), n in counts.items() if k == "regular")
    assert lab.ok(lab.request("GET", "catalog/products/" + limited))["available"] == max(0, 5 - received)
    summary = json.loads((out / "final_stats.json").read_text())
    checkout_requests = sum(
        row["requests"] - row["failures"] for name, row in summary.items() if "checkout" in name
    )
    assert len(accepted) == checkout_requests, (len(accepted), checkout_requests)
    report = {
        "users": users,
        "duration_requested_seconds": seconds,
        "accepted": len(accepted),
        "terminal_orders": {"/".join(k): v for k, v in counts.items()},
        "http": summary,
    }
    (out / "verified.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))
    result.check_returncode()


if __name__ == "__main__":
    main()

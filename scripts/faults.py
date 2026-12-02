"""Reproduce bounded failures on orderflow-lab only."""

import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from scripts import lab


def timeout(token, pid):
    oid = lab.ok(lab.checkout(token, pid, "timeout"))["id"]
    order = lab.wait(token, oid)
    states = [h["state"] for h in order["history"]]
    assert "PAYMENT_UNCERTAIN" in states and order["state"] == "CONFIRMED", states
    return {"order_id": oid, "history": states}


def pool(token, pid):
    # Eight open transactions consume the finite pool. The extra hold requests
    # and customer read must finish within the local service deadlines.
    code = """from concurrent.futures import ThreadPoolExecutor
import httpx,os,json
with httpx.Client(timeout=10) as client:
    def hold(i):
        return client.post('http://localhost:8000/internal/v1/faults/hold?seconds=6',headers={'X-Internal-Token':os.environ['INTERNAL_TOKEN']}).status_code
    with ThreadPoolExecutor(12) as executor:
        print(json.dumps(list(executor.map(hold,range(12)))))
"""
    with ThreadPoolExecutor(1) as executor:
        future = executor.submit(lab.inside, "orders", code)
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            read = lab.request("GET", "orders", token)
            if read.status_code == 503:
                break
            time.sleep(0.15)
        outcomes = json.loads(future.result())
    assert 503 in outcomes and 200 in outcomes and read.status_code == 503, outcomes
    assert lab.request("GET", "orders", token).status_code == 200
    return {
        "holds": outcomes,
        "customer_during": 503,
        "customer_after": 200,
        "request_id": read.headers["x-request-id"],
    }


def worker(token, pid):
    operator = lab.admin()
    oid = lab.ok(lab.checkout(token, pid, "lost_response"))["id"]
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        data = lab.ok(lab.request("GET", "admin/payments", operator))
        if any(p["order_id"] == oid and p["status"] == "SUCCEEDED" for p in data):
            break
        time.sleep(0.05)
    else:
        raise AssertionError("Charge did not reach the ledger")
    before = lab.ok(lab.request("GET", "orders/" + oid, token))["state"]
    assert before == "PAYMENT_PENDING", before
    try:
        lab.docker("kill", "-s", "SIGKILL", "worker", capture_output=True)
    finally:
        lab.docker("start", "worker", capture_output=True)
    result = lab.wait(token, oid)
    assert result["state"] == "CONFIRMED"
    ledger = lab.ok(lab.request("GET", "admin/movements?limit=100", operator))
    effects = [m["kind"] for m in ledger if m["order_id"] == oid]
    assert sorted(effects) == ["HOLD", "SOLD"], effects
    attempts = lab.inside(
        "payments",
        """import sys
from shared import db
with db.engine.connect() as c:
    print(db.run(c,"SELECT count(*) FROM payment_attempts WHERE order_id=:oid AND outcome='SUCCEEDED'",oid=sys.argv[1]).scalar_one())
""",
        oid,
    )
    assert attempts == "1"
    return {
        "order_id": oid,
        "interrupted_state": before,
        "recovered_state": result["state"],
        "successful_charges": 1,
        "stock_movements": effects,
    }


def main():
    lab.require_lab()
    result = {"timeout": timeout, "pool": pool, "worker": worker}[sys.argv[1]](
        lab.customer(), lab.product(lab.admin())
    )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

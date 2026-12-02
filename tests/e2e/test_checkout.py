import time
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4
import pytest
from scripts import lab, faults

pytestmark = pytest.mark.live


@pytest.mark.parametrize(
    "scenario,terminal",
    [
        ("success", "CONFIRMED"),
        ("decline", "FAILED"),
        ("delayed", "CONFIRMED"),
        ("lost_response", "CONFIRMED"),
        ("duplicate_callback", "CONFIRMED"),
        ("refund_failure", "REFUNDED"),
    ],
)
def test_checkout_outcomes(buyer, stocked, scenario, terminal):
    order = lab.wait(buyer, lab.ok(lab.checkout(buyer, stocked, scenario))["id"])
    assert order["state"] == terminal
    assert order["total"] == 375
    assert len(order["items"]) == 1
    remaining = lab.ok(lab.request("GET", "catalog/products/" + stocked))["available"]
    assert remaining == (8 if terminal in ("FAILED", "REFUNDED") else 7)
    if scenario == "duplicate_callback":
        for _ in range(12):
            count = lab.inside(
                "orders",
                """import sys
from shared import db
with db.engine.connect() as c:
    print(db.run(c,"SELECT count(*) FROM processed_events WHERE order_id=:oid AND id LIKE 'callback:%'",oid=sys.argv[1]).scalar_one())
""",
                order["id"],
            )
            deliveries = lab.inside(
                "payments",
                """import sys
from shared import db
with db.engine.connect() as c:
    print(db.run(c,"SELECT deliveries FROM callbacks WHERE order_id=:oid",oid=sys.argv[1]).scalar_one())
""",
                order["id"],
            )
            if count == "1" and deliveries == "2":
                break
            time.sleep(0.5)
        assert (count, deliveries) == ("1", "2")


def test_duplicate_order_and_fingerprint(buyer, stocked):
    key = uuid4().hex
    with ThreadPoolExecutor(6) as pool:
        receipts = list(pool.map(lambda _: lab.ok(lab.checkout(buyer, stocked, key=key)), range(6)))
    assert len({r["id"] for r in receipts}) == 1
    assert lab.checkout(buyer, stocked, key=key, quantity=2).status_code == 409
    oid = receipts[0]["id"]
    original = lab.wait(buyer, oid)
    assert original["state"] == "CONFIRMED"
    # Redeliver an already consumed event through the real consumer entry point.
    lab.inside(
        "worker",
        """import sys
from shared import db
from services.orders.workflow import process
with db.engine.connect() as c:
    event = db.run(c,"SELECT id FROM outbox_events WHERE order_id=:oid AND done LIMIT 1",oid=sys.argv[1]).scalar_one()
process(event)
""",
        oid,
    )
    assert lab.ok(lab.request("GET", "orders/" + oid, buyer))["history"] == original["history"]


def test_ownership_role_and_gateway(buyer, stocked):
    oid = lab.ok(lab.checkout(buyer, stocked, quantity=9))["id"]
    assert lab.request("GET", "orders/" + oid, lab.customer()).status_code == 404
    assert lab.request("GET", "admin/orders", buyer).status_code == 403
    assert lab.http.get("/internal/v1/payments/" + oid).status_code == 404
    assert lab.wait(buyer, oid)["state"] == "FAILED"


def test_cancel_before_charge(buyer, stocked):
    lab.docker("stop", "worker", capture_output=True)
    try:
        oid = lab.ok(lab.checkout(buyer, stocked))["id"]
        saved = lab.inside(
            "orders",
            """import sys
from shared import db
with db.engine.connect() as c:
    print(db.run(c,"SELECT count(*) FROM outbox_events WHERE order_id=:oid AND NOT done",oid=sys.argv[1]).scalar_one())
""",
            oid,
        )
        assert saved == "1"
        assert (
            lab.ok(lab.request("POST", "orders/" + oid + "/cancel", buyer))["state"]
            == "COMPENSATION_PENDING"
        )
    finally:
        lab.docker("start", "worker", capture_output=True)
    assert lab.wait(buyer, oid)["state"] == "CANCELLED"


def test_timeout(buyer, stocked):
    result = faults.timeout(buyer, stocked)
    print(result)
    assert result["history"][-1] == "CONFIRMED"


def test_pool_pressure(buyer, stocked):
    result = faults.pool(buyer, stocked)
    print(result)
    assert result["customer_after"] == 200


def test_worker_interruption(buyer, stocked):
    result = faults.worker(buyer, stocked)
    print(result)
    assert result["successful_charges"] == 1

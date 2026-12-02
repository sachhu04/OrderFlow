from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import threading
import time
from uuid import uuid4
import pytest
from scripts import lab

pytestmark = pytest.mark.live


def test_multi_product_atomicity_and_reservation_replay(operator):
    p, q = sorted([lab.product(operator, 7), lab.product(operator, 7)])
    oid = uuid4().hex
    basket = {"items": [{"product_id": p, "quantity": 1}, {"product_id": q, "quantity": 8}]}

    def call(method, suffix="", data=None):
        return lab.internal(method, "inventory", "reservations/" + oid + suffix, data)

    assert call("PUT", data=basket)[0] == 409
    assert lab.ok(lab.request("GET", "catalog/products/" + p))["available"] == 7
    basket["items"][1]["quantity"] = 7
    assert call("PUT", data=basket) == call("PUT", data=basket) == [200, {"state": "HELD"}]
    assert call("PUT", data={"items": basket["items"][:1]})[0] == 409
    assert call("POST", "/release") == call("POST", "/release") == [200, {"state": "RELEASED"}]
    assert call("POST", "/confirm")[0] == 409
    assert lab.ok(lab.request("GET", "catalog/products/" + p))["available"] == 7


def test_payment_and_refund_idempotency():
    id = uuid4().hex
    data = {"amount": 500, "scenario": "refund_failure"}

    def pay(path, body):
        return lab.internal("PUT", "payments", path + "/" + id, body)

    assert pay("payments", data) == pay("payments", data)
    assert pay("payments", dict(data, amount=501))[0] == 409
    time.sleep(4.2)
    assert lab.internal("GET", "payments", "payments/" + id)[1]["status"] == "SUCCEEDED"
    assert pay("refunds", data)[1]["status"] == "FAILED"
    assert pay("refunds", data) == pay("refunds", data) == [200, {"status": "SUCCEEDED"}]


def test_expiry_is_idempotent(operator):
    p = lab.product(operator, 2)
    oid = uuid4().hex
    assert (
        lab.internal(
            "PUT", "inventory", "reservations/" + oid, {"items": [{"product_id": p, "quantity": 2}]}
        )[0]
        == 200
    )
    lab.inside(
        "inventory",
        """import sys
from shared import db
with db.engine.begin() as c:
    db.run(c,"UPDATE reservations SET expires_at=now()-interval '1 second' WHERE order_id=:oid",oid=sys.argv[1])
""",
        oid,
    )
    assert lab.internal("POST", "inventory", "reservations/" + oid + "/confirm")[0] == 409
    assert lab.internal("POST", "inventory", "reservations/" + oid + "/release")[1]["state"] == "EXPIRED"
    assert lab.ok(lab.request("GET", "catalog/products/" + p))["available"] == 2


def test_one_hundred_customers_five_units(operator):
    pid = lab.product(operator, 5)
    tokens = lab.fixtures(100)
    barrier = threading.Barrier(100, timeout=30)

    def buy(token):
        barrier.wait()
        key = uuid4().hex
        for _ in range(12):
            r = lab.checkout(token, pid, key=key)
            if r.status_code != 503:
                break
            time.sleep(0.25)
        oid = lab.ok(r)["id"]
        return lab.wait(token, oid, 150)["state"]

    with ThreadPoolExecutor(100) as executor:
        states = Counter(executor.map(buy, tokens))
    assert states == {"CONFIRMED": 5, "FAILED": 95}, states
    stock = lab.ok(lab.request("GET", "catalog/products/" + pid))
    assert stock["available"] == 0
    verification = lab.inside(
        "inventory",
        """import sys
from shared import db
with db.engine.connect() as c:
    row=db.one(c,"SELECT available,reserved FROM inventory WHERE product_id=:id",id=sys.argv[1])
    low=db.run(c,"SELECT min(balance) FROM (SELECT sum(available_delta) OVER (ORDER BY id) balance FROM inventory_movements WHERE product_id=:id) t",id=sys.argv[1]).scalar_one()
    print(row['available'],row['reserved'],low)
""",
        pid,
    )
    assert verification == "0 0 0", verification
    print("100 customers, 5 confirmed, 95 failed; available=0 reserved=0 minimum ledger balance=0")

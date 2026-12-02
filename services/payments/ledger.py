import os
import time
import httpx
from fastapi import APIRouter, Depends, HTTPException
from shared import db, telemetry as t
from shared.client import remote
from shared.contracts import Charge
from shared.http import Limit, Offset, check_scenario, internal

router = APIRouter(prefix="/internal/v1", dependencies=[Depends(internal)])


def record(c, oid, status):
    db.run(
        c, "INSERT INTO payment_attempts(order_id,outcome) VALUES(:oid,:status)", oid=oid, status=status
    )
    t.outcomes.labels(status).inc()
    t.log("payment.outcome", order_id=oid, outcome=status)


def settle(c, oid):
    row = db.one(
        c,
        "SELECT *,settle_at<=clock_timestamp() AS due FROM payments WHERE order_id=:oid FOR UPDATE",
        oid=oid,
    )
    if not row:
        raise HTTPException(404, "No payment recorded")
    status = row["status"]
    if status == "PENDING" and row["due"]:
        status = "DECLINED" if row["scenario"] == "decline" else "SUCCEEDED"
        db.run(c, "UPDATE payments SET status=:s WHERE order_id=:oid", s=status, oid=oid)
        record(c, oid, status)
        db.run(
            c,
            "INSERT INTO callbacks(id,order_id,target) VALUES(:id,:oid,:target)",
            id=db.uid(),
            oid=oid,
            target=2 if row["scenario"] == "duplicate_callback" else 1,
        )
    return {"order_id": oid, "amount": row["amount"], "status": status}


@router.put("/payments/{order_id}")
def charge(order_id: str, data: Charge):
    check_scenario(data.scenario)
    sig = db.fingerprint(data.model_dump())
    delay = float(os.getenv("PAYMENT_LATENCY", 4))
    with db.engine.begin() as c:
        db.serialize_key(c, order_id)
        existing = db.one(c, "SELECT fingerprint FROM payments WHERE order_id=:oid", oid=order_id)
        if existing and existing["fingerprint"] != sig:
            raise HTTPException(409, "Payment key reused with different payload")
        if not existing:
            wait = delay if data.scenario in ("timeout", "delayed", "refund_failure") else 0
            db.run(
                c,
                """INSERT INTO payments(order_id,amount,scenario,fingerprint,status,settle_at)
                       VALUES(:oid,:amount,:scenario,:sig,'PENDING',clock_timestamp()+make_interval(secs=>:wait))""",
                oid=order_id,
                amount=data.amount,
                scenario=data.scenario,
                sig=sig,
                wait=wait,
            )
            record(c, order_id, "PENDING")
        result = settle(c, order_id)
    if not existing and data.scenario in ("timeout", "lost_response"):
        time.sleep(delay)
    return result


@router.get("/payments/{order_id}")
def status(order_id: str):
    with db.engine.begin() as c:
        return settle(c, order_id)


@router.put("/refunds/{order_id}")
def refund(order_id: str, data: Charge):
    sig = db.fingerprint(data.model_dump())
    with db.engine.begin() as c:
        payment = db.one(c, "SELECT * FROM payments WHERE order_id=:oid FOR UPDATE", oid=order_id)
        if (
            not payment
            or payment["status"] not in ("SUCCEEDED", "REFUNDED")
            or payment["fingerprint"] != sig
        ):
            raise HTTPException(409, "Refund does not match a settled payment")
        previous = db.one(c, "SELECT * FROM refunds WHERE order_id=:oid", oid=order_id)
        if previous and previous["status"] == "SUCCEEDED":
            return {"status": "SUCCEEDED"}
        outcome = "FAILED" if not previous and payment["scenario"] == "refund_failure" else "SUCCEEDED"
        db.run(
            c,
            """INSERT INTO refunds(order_id,fingerprint,status) VALUES(:oid,:sig,:outcome)
                   ON CONFLICT(order_id) DO UPDATE SET status=excluded.status,attempts=refunds.attempts+1""",
            oid=order_id,
            sig=sig,
            outcome=outcome,
        )
        record(c, order_id, "REFUND_" + outcome)
        if outcome == "SUCCEEDED":
            db.run(c, "UPDATE payments SET status='REFUNDED' WHERE order_id=:oid", oid=order_id)
    return {"status": outcome}


@router.post("/callbacks/dispatch")
def dispatch():
    for _ in range(20):
        with db.engine.begin() as c:
            cb = db.one(
                c,
                """SELECT * FROM callbacks WHERE deliveries<target AND failures<10 AND next_at<=now()
                           ORDER BY next_at LIMIT 1 FOR UPDATE SKIP LOCKED""",
            )
            if not cb:
                break
            try:
                remote(
                    "orders",
                    "POST",
                    "/internal/v1/payment-callback",
                    body={"id": cb["id"], "order_id": cb["order_id"]},
                )
            except httpx.HTTPError:
                db.run(
                    c,
                    "UPDATE callbacks SET failures=failures+1,next_at=now()+make_interval(secs=>:delay) WHERE id=:id",
                    id=cb["id"],
                    delay=min(120, 2 ** cb["failures"]),
                )
                t.log("callback.retry", "WARNING", order_id=cb["order_id"], attempt=cb["failures"] + 1)
            else:
                db.run(c, "UPDATE callbacks SET deliveries=deliveries+1 WHERE id=:id", id=cb["id"])
    return {"status": "dispatched"}


@router.get("/payments")
def payments(limit: Limit = 50, offset: Offset = 0):
    with db.engine.connect() as c:
        return db.rows(
            c,
            """SELECT p.order_id,p.amount,p.status,p.created_at,r.status AS refund_status, cb.failures AS callback_failures
                           FROM payments p LEFT JOIN refunds r USING(order_id) LEFT JOIN callbacks cb USING(order_id) ORDER BY p.created_at DESC LIMIT :lim OFFSET :off""",
            lim=limit,
            off=offset,
        )

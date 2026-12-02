import os
from fastapi import APIRouter, Depends, HTTPException
from shared import db, telemetry
from shared.contracts import Basket
from shared.http import Limit, Offset, internal, check_scenario
from services.inventory.catalogue import movement

router = APIRouter(prefix="/internal/v1", dependencies=[Depends(internal)])


class ReservationRequest(Basket):
    short_hold: bool = False


@router.put("/reservations/{order_id}")
def reserve(order_id: str, basket: ReservationRequest):
    if basket.short_hold:
        check_scenario("refund_failure")
    signature = db.fingerprint(basket.model_dump(exclude_defaults=True))
    with db.engine.begin() as c:
        db.serialize_key(c, order_id)
        existing = db.one(c, "SELECT * FROM reservations WHERE order_id=:oid", oid=order_id)
        if existing:
            if existing["fingerprint"] != signature or existing["state"] not in ("HELD", "SOLD"):
                raise HTTPException(409, "Reservation is closed or payload differs")
            return {"state": existing["state"]}
        db.run(
            c,
            """INSERT INTO reservations VALUES(:oid,:sig,'HELD',now()+make_interval(secs=>:ttl))""",
            oid=order_id,
            sig=signature,
            ttl=1 if basket.short_hold else int(os.getenv("RESERVATION_TTL", 300)),
        )
        for item in basket.items:
            args = dict(pid=item.product_id, n=item.quantity, oid=order_id)
            changed = db.run(
                c,
                """UPDATE inventory i SET available=available-:n,reserved=reserved+:n
                               FROM products p WHERE i.product_id=p.id AND p.id=:pid AND p.active AND available>=:n""",
                **args,
            )
            if not changed.rowcount:
                telemetry.failures.inc()
                raise HTTPException(409, "Insufficient available stock")
            db.run(c, "INSERT INTO reservation_items VALUES(:oid,:pid,:n)", **args)
            movement(
                c, item.product_id, order_id, "saga", "HOLD", -item.quantity, item.quantity, "Checkout"
            )
    return {"state": "HELD"}


def finalize(c, order_id, target):
    # Serialize even an absent reservation. A release tombstone fences a late reserve.
    db.serialize_key(c, order_id)
    row = db.one(
        c,
        "SELECT *,expires_at<=clock_timestamp() AS overdue FROM reservations WHERE order_id=:oid FOR UPDATE",
        oid=order_id,
    )
    if not row:
        if target != "RELEASED":
            raise HTTPException(404, "Reservation missing")
        db.run(c, "INSERT INTO reservations VALUES(:oid,'','RELEASED',now())", oid=order_id)
        return "RELEASED"
    if row["state"] != "HELD":
        return row["state"]
    if row["overdue"]:
        target = "EXPIRED"
    for item in db.rows(
        c, "SELECT * FROM reservation_items WHERE order_id=:oid ORDER BY product_id", oid=order_id
    ):
        n = item["quantity"]
        available = 0 if target == "SOLD" else n
        db.run(
            c,
            "UPDATE inventory SET available=available+:av,reserved=reserved-:n WHERE product_id=:pid",
            av=available,
            n=n,
            pid=item["product_id"],
        )
        movement(c, item["product_id"], order_id, "saga", target, available, -n, "Reservation finalized")
    db.run(c, "UPDATE reservations SET state=:target WHERE order_id=:oid", target=target, oid=order_id)
    return target


@router.post("/reservations/{order_id}/confirm")
def confirm(order_id: str):
    with db.engine.begin() as c:
        state = finalize(c, order_id, "SOLD")
    if state != "SOLD":
        raise HTTPException(409, "Reservation closed before confirmation")
    return {"state": state}


@router.post("/reservations/{order_id}/release")
def release(order_id: str):
    with db.engine.begin() as c:
        state = finalize(c, order_id, "RELEASED")
    if state == "SOLD":
        raise HTTPException(409, "Sold inventory cannot be released")
    return {"state": state}


@router.post("/expiry")
def expire():
    with db.engine.connect() as c:
        ids = (
            db.run(
                c,
                "SELECT order_id FROM reservations WHERE state='HELD' AND expires_at<=now() ORDER BY expires_at LIMIT 50",
            )
            .scalars()
            .all()
        )
    for oid in ids:
        with db.engine.begin() as c:
            finalize(c, oid, "EXPIRED")
    return {"examined": len(ids)}


@router.get("/reservations")
def reservations(limit: Limit = 50, offset: Offset = 0):
    with db.engine.connect() as c:
        return db.rows(
            c,
            "SELECT * FROM reservations ORDER BY expires_at DESC LIMIT :lim OFFSET :off",
            lim=limit,
            off=offset,
        )

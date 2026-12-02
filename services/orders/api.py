from typing import Annotated
from fastapi import APIRouter, Depends, Header, HTTPException, Query
from fastapi.openapi.docs import get_swagger_ui_html
from pydantic import Field
from shared import db
from shared.client import proxy
from shared.contracts import Checkout, Input
from shared.http import Limit, Offset, check_scenario, faults_enabled, internal
from .auth import User, throttle
from .domain import total
from .workflow import enqueue, history, transition

router = APIRouter()


@router.get("/api/v1/config")
def config():
    return {"currency": "USD", "simulation_controls": faults_enabled}


@router.post("/api/v1/orders", status_code=202, tags=["Orders"])
def checkout(
    data: Checkout, user: User, idempotency_key: Annotated[str, Header(min_length=8, max_length=100)]
):
    check_scenario(data.scenario)
    throttle("checkout:" + user["id"], 120)
    signature = db.fingerprint(data.model_dump())
    with db.engine.begin() as c:
        db.serialize_key(c, user["id"] + ":" + idempotency_key)
        existing = db.one(
            c,
            "SELECT * FROM idempotency_records WHERE user_id=:uid AND key=:key",
            uid=user["id"],
            key=idempotency_key,
        )
        if existing:
            if signature != existing["fingerprint"]:
                raise HTTPException(409, "Idempotency key is already bound to another checkout")
            return {"id": existing["order_id"], "state": "PENDING"}
        items = proxy("inventory", "POST", "/internal/v1/quote", body=data.model_dump(include={"items"}))
        oid = db.uid()
        db.run(
            c,
            "INSERT INTO orders(id,user_id,state,total,scenario) VALUES(:oid,:uid,'PENDING',:total,:scenario)",
            oid=oid,
            uid=user["id"],
            total=total(items),
            scenario=data.scenario,
        )
        for item in items:
            db.run(
                c,
                "INSERT INTO order_items VALUES(:oid,:product_id,:name,:price,:quantity)",
                oid=oid,
                **item,
            )
        db.run(
            c,
            "INSERT INTO idempotency_records VALUES(:uid,:key,:sig,:oid)",
            uid=user["id"],
            key=idempotency_key,
            sig=signature,
            oid=oid,
        )
        db.run(c, "INSERT INTO saga_instances(order_id) VALUES(:oid)", oid=oid)
        history(c, oid, "PENDING", "Order submitted")
        enqueue(c, oid)
        return {"id": oid, "state": "PENDING"}


@router.get("/api/v1/orders", tags=["Orders"])
def orders(user: User, limit: Limit = 30, offset: Offset = 0):
    with db.engine.connect() as c:
        return db.rows(
            c,
            "SELECT * FROM orders WHERE user_id=:uid ORDER BY created_at DESC LIMIT :lim OFFSET :off",
            uid=user["id"],
            lim=limit,
            off=offset,
        )


@router.get("/api/v1/orders/{order_id}", tags=["Orders"])
def order_detail(order_id: str, user: User):
    with db.engine.connect() as c:
        row = db.one(
            c,
            "SELECT * FROM orders WHERE id=:id AND (user_id=:uid OR :admin)",
            id=order_id,
            uid=user["id"],
            admin=user["role"] == "admin",
        )
        if not row:
            raise HTTPException(404, "Order unavailable")
        return dict(
            row,
            items=db.rows(c, "SELECT * FROM order_items WHERE order_id=:id ORDER BY name", id=order_id),
            history=db.rows(
                c,
                "SELECT state,reason,created_at FROM order_history WHERE order_id=:id ORDER BY id",
                id=order_id,
            ),
        )


@router.post("/api/v1/orders/{order_id}/cancel", tags=["Orders"])
def cancel(order_id: str, user: User):
    with db.engine.begin() as c:
        order = db.one(
            c,
            "SELECT * FROM orders WHERE id=:id AND user_id=:uid FOR UPDATE",
            id=order_id,
            uid=user["id"],
        )
        if not order:
            raise HTTPException(404, "Order unavailable")
        if order["state"] not in ("PENDING", "INVENTORY_RESERVED"):
            raise HTTPException(409, "Cancellation is available before payment begins")
        db.run(c, "UPDATE saga_instances SET cancel_requested=true WHERE order_id=:id", id=order_id)
        transition(c, order, "COMPENSATION_PENDING", "Customer requested cancellation")
        return {"state": "COMPENSATION_PENDING"}


class Callback(Input):
    id: Annotated[str, Field(min_length=1, max_length=100)]
    order_id: Annotated[str, Field(min_length=1, max_length=80)]


@router.post("/internal/v1/payment-callback", dependencies=[Depends(internal)])
def callback(data: Callback):
    key = "callback:" + data.id
    with db.engine.begin() as c:
        db.serialize_key(c, key)
        existing = db.one(c, "SELECT order_id FROM processed_events WHERE id=:key", key=key)
        if existing and existing["order_id"] != data.order_id:
            raise HTTPException(409, "Callback identity mismatch")
        if not existing:
            if not db.one(c, "SELECT id FROM orders WHERE id=:id", id=data.order_id):
                raise HTTPException(404, "Order unavailable")
            db.run(
                c,
                "INSERT INTO processed_events(id,order_id) VALUES(:id,:oid)",
                id=key,
                oid=data.order_id,
            )
            # Only accelerate an outstanding poll. The ledger remains authoritative.
            db.run(
                c,
                """UPDATE outbox_events SET due_at=least(due_at,now()) WHERE order_id=:oid AND NOT done
                       AND deliveries=0""",
                oid=data.order_id,
            )
        return {"received": True}


@router.get("/api/v1/docs", include_in_schema=False)
def docs(service: Annotated[str, Query(pattern="^(orders|inventory|payments)$")] = "orders"):
    return get_swagger_ui_html(openapi_url=f"/api/v1/schema/{service}", title="OrderFlow API")

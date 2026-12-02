from typing import Annotated
import httpx
from fastapi import APIRouter, HTTPException, Query
from shared import db
from shared.client import proxy, remote
from shared.http import Limit, Offset
from shared.product_contracts import Product, Adjustment
from .auth import Admin
from .workflow import enqueue

router = APIRouter(prefix="/api/v1/admin", tags=["Operations"])


@router.get("/stats")
def stats(user: Admin):
    with db.engine.connect() as c:
        return dict(
            db.one(
                c,
                """SELECT count(*) AS orders,count(*) FILTER(WHERE state='CONFIRMED') AS confirmed,
                               count(*) FILTER(WHERE state='FAILED') AS failed,coalesce(sum(total) FILTER(WHERE state='CONFIRMED'),0) AS revenue,
                               (SELECT count(*) FROM saga_instances WHERE parked) AS parked FROM orders""",
            )
        )


@router.get("/health")
def health(user: Admin):
    result = {}
    for service in ("inventory", "payments"):
        try:
            result[service] = remote(service, "GET", "/ready")["status"]
        except httpx.HTTPError:
            result[service] = "unavailable"
    from shared.http import cache
    from redis.exceptions import RedisError

    try:
        cache.ping()
        result["orders"] = "up"
    except RedisError:
        result["orders"] = "degraded"
    return result


@router.get("/orders")
def orders(
    user: Admin, state: Annotated[str, Query(max_length=32)] = "", limit: Limit = 50, offset: Offset = 0
):
    with db.engine.connect() as c:
        return db.rows(
            c,
            """SELECT o.*,s.parked,s.attempts,s.last_error,u.email FROM orders o JOIN saga_instances s
                           ON s.order_id=o.id JOIN users u ON u.id=o.user_id WHERE (:state='' OR o.state=:state)
                           ORDER BY o.created_at DESC LIMIT :lim OFFSET :off""",
            state=state,
            lim=limit,
            off=offset,
        )


@router.get("/events")
def events(user: Admin, limit: Limit = 50, offset: Offset = 0):
    with db.engine.connect() as c:
        return db.rows(
            c,
            """SELECT e.id,e.order_id,e.deliveries,e.done,e.due_at,s.parked,s.last_error
                           FROM outbox_events e JOIN saga_instances s USING(order_id) WHERE NOT e.done OR s.parked
                           ORDER BY e.due_at DESC LIMIT :lim OFFSET :off""",
            lim=limit,
            off=offset,
        )


@router.post("/orders/{order_id}/retry")
def retry(order_id: str, user: Admin):
    with db.engine.begin() as c:
        db.run(c, "SELECT id FROM orders WHERE id=:id FOR UPDATE", id=order_id)
        if not db.run(
            c,
            "UPDATE saga_instances SET parked=false,attempts=0 WHERE order_id=:id AND parked",
            id=order_id,
        ).rowcount:
            raise HTTPException(409, "Workflow is not parked")
        enqueue(c, order_id)
        db.run(
            c,
            "INSERT INTO audit_logs(actor,action,resource) VALUES(:actor,'RETRY',:id)",
            actor=user["id"],
            id=order_id,
        )
        return {"queued": True}


@router.get("/audit")
def audit(user: Admin, limit: Limit = 50, offset: Offset = 0):
    with db.engine.connect() as c:
        return db.rows(
            c, "SELECT * FROM audit_logs ORDER BY id DESC LIMIT :lim OFFSET :off", lim=limit, off=offset
        )


@router.post("/products", status_code=201)
def create_product(data: Product, user: Admin):
    return proxy("inventory", "POST", "/internal/v1/products", body=data.model_dump(), actor=user["id"])


@router.put("/products/{product_id}")
def edit(product_id: str, data: Product, user: Admin):
    return proxy(
        "inventory",
        "PUT",
        f"/internal/v1/products/{product_id}",
        body=data.model_dump(),
        actor=user["id"],
    )


@router.post("/products/{product_id}/adjust")
def adjust(product_id: str, data: Adjustment, user: Admin):
    return proxy(
        "inventory",
        "POST",
        f"/internal/v1/products/{product_id}/adjust",
        body=data.model_dump(),
        actor=user["id"],
    )


@router.get("/products")
def products(user: Admin, limit: Limit = 50, offset: Offset = 0):
    return proxy("inventory", "GET", "/internal/v1/products", params={"limit": limit, "offset": offset})


@router.get("/payments")
def payments(user: Admin, limit: Limit = 50, offset: Offset = 0):
    return proxy("payments", "GET", "/internal/v1/payments", params={"limit": limit, "offset": offset})


@router.get("/reservations")
def reservations(user: Admin, limit: Limit = 50, offset: Offset = 0):
    return proxy(
        "inventory", "GET", "/internal/v1/reservations", params={"limit": limit, "offset": offset}
    )


@router.get("/movements")
def movements(user: Admin, limit: Limit = 50, offset: Offset = 0):
    return proxy("inventory", "GET", "/internal/v1/movements", params={"limit": limit, "offset": offset})

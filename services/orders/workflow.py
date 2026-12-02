import json
from datetime import UTC, datetime
from opentelemetry import propagate
import httpx
from shared import db, telemetry as t
from shared.client import remote
from .domain import TERMINAL, validate_transition


def enqueue(c, oid, delay=0):
    carrier = {"correlation_id": t.correlation_id.get()}
    propagate.inject(carrier)
    db.run(
        c,
        """INSERT INTO outbox_events(id,order_id,carrier,due_at)
               VALUES(:id,:oid,CAST(:carrier AS jsonb),clock_timestamp()+make_interval(secs=>:delay))""",
        id=db.uid(),
        oid=oid,
        carrier=json.dumps(carrier),
        delay=delay,
    )


def history(c, oid, state, reason):
    db.run(
        c,
        "INSERT INTO order_history(order_id,state,reason) VALUES(:oid,:state,:reason)",
        oid=oid,
        state=state,
        reason=reason,
    )
    t.log("order.transition", order_id=oid, state=state, reason=reason)


def transition(c, order, target, reason):
    validate_transition(order["state"], target)
    db.run(
        c,
        "UPDATE orders SET state=:state,updated_at=clock_timestamp() WHERE id=:oid",
        state=target,
        oid=order["id"],
    )
    db.run(
        c, "UPDATE saga_instances SET attempts=0,last_error=NULL WHERE order_id=:oid", oid=order["id"]
    )
    history(c, order["id"], target, reason)
    if target in TERMINAL:
        t.duration.labels(target).observe((datetime.now(UTC) - order["created_at"]).total_seconds())
    else:
        enqueue(c, order["id"])


def advance(c, order):
    oid = order["id"]
    state = order["state"]
    charge = {"amount": order["total"], "scenario": order["scenario"]}
    reservation = f"/internal/v1/reservations/{oid}"
    payment = f"/internal/v1/payments/{oid}"
    if state in TERMINAL:
        return
    if state == "PENDING":
        items = db.rows(
            c,
            "SELECT product_id,quantity FROM order_items WHERE order_id=:oid ORDER BY product_id",
            oid=oid,
        )
        try:
            remote(
                "inventory",
                "PUT",
                reservation,
                body={"items": items, "short_hold": order["scenario"] == "refund_failure"},
            )
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code != 409:
                raise
            transition(c, order, "FAILED", "Inventory unavailable")
        else:
            transition(c, order, "INVENTORY_RESERVED", "Stock held")
    elif state == "INVENTORY_RESERVED":
        transition(c, order, "PAYMENT_PENDING", "Payment requested")
    elif state in ("PAYMENT_PENDING", "PAYMENT_UNCERTAIN"):
        # After an ambiguous call, read the ledger before choosing the next action.
        try:
            result = (
                remote("payments", "GET", payment)
                if state == "PAYMENT_UNCERTAIN"
                else remote("payments", "PUT", payment, body=charge)
            )
        except (httpx.RequestError, httpx.HTTPStatusError) as exc:
            if state == "PAYMENT_UNCERTAIN":
                if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code == 404:
                    transition(
                        c, order, "PAYMENT_PENDING", "Ledger has no charge; retry same payment key"
                    )
                    return
                raise
            transition(c, order, "PAYMENT_UNCERTAIN", "Payment response unavailable; checking ledger")
            return
        if result["status"] == "DECLINED":
            transition(c, order, "COMPENSATION_PENDING", "Payment declined")
        elif result["status"] == "SUCCEEDED":
            transition(c, order, "FINALIZING", "Payment settled")
        elif state == "PAYMENT_PENDING":
            transition(c, order, "PAYMENT_UNCERTAIN", "Payment is processing")
        else:
            raise Pending("Payment still processing")
    elif state == "FINALIZING":
        try:
            remote("inventory", "POST", reservation + "/confirm")
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code not in (404, 409):
                raise
            transition(c, order, "REFUND_PENDING", "Paid order lost its reservation")
        else:
            transition(c, order, "CONFIRMED", "Stock finalized")
    elif state == "COMPENSATION_PENDING":
        remote("inventory", "POST", reservation + "/release")
        transition(c, order, "CANCELLED" if order["cancel_requested"] else "FAILED", "Stock released")
    elif state == "REFUND_PENDING":
        result = remote("payments", "PUT", f"/internal/v1/refunds/{oid}", body=charge)
        if result["status"] != "SUCCEEDED":
            raise Pending("Refund attempt declined")
        transition(c, order, "REFUNDED", "Payment refunded after reservation closed")


class Pending(Exception):
    pass


def process(event_id):
    with db.engine.begin() as c:
        event = db.one(c, "SELECT * FROM outbox_events WHERE id=:id FOR UPDATE", id=event_id)
        if not event or event["done"]:
            return
        oid = event["order_id"]
        # All writers acquire the order row before touching the saga.
        order = db.one(
            c,
            """SELECT o.*,s.cancel_requested,s.parked,s.attempts FROM orders o JOIN saga_instances s
                         ON s.order_id=o.id WHERE o.id=:oid FOR UPDATE OF o,s""",
            oid=oid,
        )
        carrier = event["carrier"]
        t.correlation_id.set(carrier.get("correlation_id", ""))
        t.request_id.set(event_id)
        with t.tracer.start_as_current_span(
            "saga." + order["state"].lower(), context=propagate.extract(carrier)
        ) as span:
            span.set_attribute("order.id", oid)
            if not order["parked"]:
                try:
                    advance(c, order)
                except (httpx.HTTPError, Pending) as exc:
                    attempts = order["attempts"] + 1
                    error = str(exc) if isinstance(exc, Pending) else type(exc).__name__
                    db.run(
                        c,
                        "UPDATE saga_instances SET attempts=:n,last_error=:err,parked=:park WHERE order_id=:oid",
                        n=attempts,
                        err=error,
                        park=attempts >= 10,
                        oid=oid,
                    )
                    t.task_errors.labels("saga").inc()
                    t.log("saga.retry", "WARNING", order_id=oid, error=error, attempt=attempts)
                    if attempts < 10:
                        enqueue(c, oid, min(60, 2 ** (attempts - 1)))
            db.run(c, "INSERT INTO processed_events(id,order_id) VALUES(:id,:oid)", id=event_id, oid=oid)
            db.run(c, "UPDATE outbox_events SET done=true WHERE id=:id", id=event_id)

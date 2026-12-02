import os
from celery import Celery
from celery.signals import task_failure, task_prerun, worker_ready
from prometheus_client import start_http_server
from shared import db, telemetry as t
from shared.client import remote
from shared.http import cache
from .workflow import process

app = Celery("orders", broker=os.environ["REDIS_URL"])
app.conf.update(
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    task_ignore_result=True,
    broker_connection_retry_on_startup=True,
    broker_transport_options={
        "visibility_timeout": 60,
        "socket_timeout": 3,
        "socket_connect_timeout": 2,
    },
    beat_schedule={
        "dispatch": {"task": "orders.dispatch", "schedule": 0.5},
        "expire": {"task": "inventory.expire", "schedule": 5.0},
        "callbacks": {"task": "payments.callbacks", "schedule": 3.0},
    },
)


@app.task(name="orders.step")
def step(event_id):
    process(event_id)


@app.task(name="orders.dispatch")
def dispatch():
    with db.engine.begin() as c:
        events = db.rows(
            c,
            """SELECT id FROM outbox_events WHERE NOT done AND due_at<=now()
                           ORDER BY due_at LIMIT 32 FOR UPDATE SKIP LOCKED""",
        )
        for event in events:
            step.apply_async(args=[event["id"]], retry=False)
            db.run(
                c,
                "UPDATE outbox_events SET deliveries=deliveries+1,due_at=now()+interval '12 seconds' WHERE id=:id",
                id=event["id"],
            )
    t.queue_depth.set(cache.llen("celery"))
    t.pool.set(db.engine.pool.checkedout())


@app.task(name="inventory.expire")
def expire():
    remote("inventory", "POST", "/internal/v1/expiry")


@app.task(name="payments.callbacks")
def callbacks():
    remote("payments", "POST", "/internal/v1/callbacks/dispatch")


@worker_ready.connect
def worker_metrics(**kwargs):
    start_http_server(int(os.getenv("WORKER_METRICS_PORT", 9100)))


@task_failure.connect
def failed(sender=None, exception=None, **kwargs):
    name = sender.name if sender else "unknown"
    t.task_errors.labels(name).inc()
    t.log("task.failed", "ERROR", task=name, error=type(exception).__name__)


@task_prerun.connect
def task_context(task_id=None, **kwargs):
    # A worker thread can be reused for unrelated orders and maintenance jobs.
    t.request_id.set(task_id or "")
    t.correlation_id.set(task_id or "")

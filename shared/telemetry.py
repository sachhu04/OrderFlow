import contextvars
import json
import logging
import os
from datetime import UTC, datetime
from pathlib import Path

from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from prometheus_client import Counter, Gauge, Histogram

request_id = contextvars.ContextVar("request_id", default="")
correlation_id = contextvars.ContextVar("correlation_id", default="")
service = os.getenv("SERVICE_NAME", "orderflow")
version = os.getenv("DEPLOYMENT_VERSION", "local")
provider = TracerProvider(
    resource=Resource.create({"service.name": service, "service.version": version})
)
if os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT"):
    provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
trace.set_tracer_provider(provider)
HTTPXClientInstrumentor().instrument()
tracer = trace.get_tracer("orderflow")
requests = Counter("orderflow_http_requests", "Completed requests", ["route", "method", "status"])
latency = Histogram("orderflow_http_seconds", "Request latency", ["route"])
duration = Histogram(
    "orderflow_order_seconds",
    "Time to terminal state",
    ["state"],
    buckets=(1, 3, 5, 10, 20, 30, 60, 120, 300, 900),
)
outcomes = Counter("orderflow_payment_outcomes", "Persisted payment outcomes", ["outcome"])
failures = Counter("orderflow_inventory_failures", "Rejected reservations")
task_errors = Counter("orderflow_task_failures", "Failed task operations", ["operation"])
pool = Gauge("orderflow_pool_checked_out", "Connections checked out")
queue_depth = Gauge("orderflow_queue_depth", "Ready Celery messages")

logger = logging.getLogger("orderflow")
logger.setLevel(logging.INFO)
logger.propagate = False
logger.addHandler(logging.StreamHandler())
if directory := os.getenv("LOG_DIRECTORY"):
    Path(directory).mkdir(parents=True, exist_ok=True)
    from logging.handlers import RotatingFileHandler

    logger.addHandler(
        RotatingFileHandler(Path(directory) / f"{service}.log", maxBytes=5_000_000, backupCount=2)
    )


def log(event, severity="INFO", **fields):
    record = {
        "timestamp": datetime.now(UTC).isoformat(),
        "service": service,
        "version": version,
        "severity": severity,
        "event": event,
        "request_id": request_id.get(),
        "correlation_id": correlation_id.get(),
        "trace_id": format(trace.get_current_span().get_span_context().trace_id, "032x"),
        **fields,
    }
    logger.log(getattr(logging, severity), json.dumps(record, default=str))

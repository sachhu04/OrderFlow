import hmac
import os
import re
import time
from typing import Annotated

import redis
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException as StarletteHTTPException

from shared import db, telemetry as t

cache = redis.Redis.from_url(
    os.environ["REDIS_URL"], decode_responses=True, socket_connect_timeout=1, socket_timeout=1
)
secret = os.environ["INTERNAL_TOKEN"]
if len(secret) < 32:
    raise RuntimeError("Internal token needs at least 32 characters")
faults_enabled = os.getenv("APP_ENV") == "development" and os.getenv("ENABLE_FAULTS") == "1"


def internal(x_internal_token: Annotated[str, Header()] = ""):
    if not hmac.compare_digest(x_internal_token, secret):
        raise HTTPException(403, "Service authentication required")


def check_scenario(name):
    if name != "success" and not faults_enabled:
        raise HTTPException(403, "Simulation controls are disabled")


Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0, le=100000)]


def safe_id(value):
    return value if value and re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", value) else db.uid()


def create_app(title):
    app = FastAPI(title=f"OrderFlow · {title}", version="1.0.0")
    if origin := os.getenv("CORS_ORIGIN"):
        app.add_middleware(
            CORSMiddleware,
            allow_origins=[origin],
            allow_methods=["GET", "POST", "PUT", "PATCH"],
            allow_headers=["Authorization", "Content-Type", "Idempotency-Key"],
        )

    @app.middleware("http")
    async def observe(request: Request, call_next):
        start = time.monotonic()
        rid = safe_id(request.headers.get("x-request-id"))
        cid = safe_id(request.headers.get("x-correlation-id") or rid)
        t.request_id.set(rid)
        t.correlation_id.set(cid)
        response = await call_next(request)
        route = getattr(request.scope.get("route"), "path", "unmatched")
        response.headers.update({"X-Request-ID": rid, "X-Correlation-ID": cid})
        if route not in ("/metrics", "/health", "/ready"):
            t.requests.labels(route, request.method, str(response.status_code)).inc()
            t.latency.labels(route).observe(time.monotonic() - start)
            t.log(
                "http.request",
                route=route,
                status=response.status_code,
                order_id=request.path_params.get("order_id"),
            )
        return response

    def error(status, message):
        return JSONResponse(
            {"error": {"message": message, "request_id": t.request_id.get()}}, status_code=status
        )

    @app.exception_handler(StarletteHTTPException)
    async def known(request, exc):
        return error(exc.status_code, exc.detail)

    @app.exception_handler(RequestValidationError)
    async def invalid(request, exc):
        return error(
            422, "Invalid request: " + ", ".join(".".join(map(str, e["loc"])) for e in exc.errors())
        )

    @app.exception_handler(SQLAlchemyError)
    async def database_error(request, exc):
        t.log("database.unavailable", "ERROR", error=type(exc).__name__)
        return error(503, "Database temporarily unavailable")

    @app.get("/health")
    def health():
        return {
            "service": title,
            "status": "up",
            "version": t.version,
            "commit": os.getenv("GIT_SHA", "local"),
        }

    @app.get("/ready")
    def ready():
        with db.engine.connect() as conn:
            db.run(conn, "SELECT version_num FROM alembic_version").scalar_one()
        try:
            cache.ping()
        except redis.RedisError:
            raise HTTPException(503, "Redis unavailable")
        return health()

    @app.get("/metrics", include_in_schema=False)
    def metrics():
        t.pool.set(db.engine.pool.checkedout())
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

    if faults_enabled:

        @app.post("/internal/v1/faults/hold", dependencies=[Depends(internal)])
        def hold(seconds: Annotated[int, Query(ge=1, le=8)] = 4):
            with db.engine.begin() as conn:
                db.run(conn, "SELECT pg_sleep(:seconds)", seconds=seconds)
            return {"held_seconds": seconds}

    FastAPIInstrumentor.instrument_app(app, excluded_urls="health,ready,metrics")
    return app

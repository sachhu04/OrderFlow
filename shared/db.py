import hashlib
import json
import os
from uuid import uuid4

from sqlalchemy import create_engine, text

engine = create_engine(
    os.environ["DATABASE_URL"],
    pool_pre_ping=True,
    pool_size=int(os.getenv("POOL_SIZE", 8)),
    max_overflow=0,
    pool_timeout=float(os.getenv("POOL_TIMEOUT", 2)),
    connect_args={"connect_timeout": 4, "options": "-c statement_timeout=15000"},
)


def uid():
    return str(uuid4())


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def run(conn, sql, **params):
    return conn.execute(text(sql), params)


def one(conn, sql, **params):
    return run(conn, sql, **params).mappings().first()


def rows(conn, sql, **params):
    return [dict(row) for row in run(conn, sql, **params).mappings()]


def serialize_key(conn, value):
    run(conn, "SELECT pg_advisory_xact_lock(hashtextextended(:value,0))", value=value)

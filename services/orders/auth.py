import hashlib
import os
from datetime import UTC, datetime, timedelta
from typing import Annotated
import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import Field, field_validator
from redis.exceptions import RedisError
from shared import db
from shared.contracts import Input
from shared.http import cache

router = APIRouter(prefix="/api/v1/auth", tags=["Identity"])
hasher = PasswordHasher(time_cost=2, memory_cost=32768, parallelism=2)
dummy = hasher.hash(os.urandom(32))
secret = os.environ["JWT_SECRET"]
if len(secret) < 32:
    raise RuntimeError("JWT signing secret needs at least 32 characters")


class Credentials(Input):
    email: Annotated[str, Field(pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$", max_length=254)]
    password: Annotated[str, Field(min_length=10, max_length=128)]

    @field_validator("email")
    @classmethod
    def normalize(cls, value):
        return value.lower()


def throttle(bucket, limit, window=60):
    key = "rate:" + hashlib.sha256(bucket.encode()).hexdigest()
    try:
        count = cache.eval(
            "local n=redis.call('INCR',KEYS[1]); if n==1 then redis.call('EXPIRE',KEYS[1],ARGV[1]) end; return n",
            1,
            key,
            window,
        )
    except RedisError:
        raise HTTPException(503, "Authentication and checkout temporarily unavailable") from None
    if count > limit:
        raise HTTPException(429, "Too many requests. Please try again later.")


def session(user):
    now = datetime.now(UTC)
    token = jwt.encode(
        {
            "sub": user["id"],
            "iss": "orderflow",
            "aud": "orderflow-web",
            "iat": now,
            "exp": now + timedelta(hours=4),
        },
        secret,
        algorithm="HS256",
    )
    return {"token": token, "user": {"id": user["id"], "email": user["email"], "role": user["role"]}}


@router.post("/register", status_code=201)
def register(data: Credentials, request: Request):
    throttle("register:" + request.headers.get("x-real-ip", request.client.host), 30)
    with db.engine.begin() as c:
        user = db.one(
            c,
            """INSERT INTO users(id,email,password_hash,role) VALUES(:id,:email,:pw,'customer')
                      ON CONFLICT(email) DO NOTHING RETURNING *""",
            id=db.uid(),
            email=data.email,
            pw=hasher.hash(data.password),
        )
        if not user:
            raise HTTPException(409, "Account already exists")
        return session(user)


@router.post("/login")
def login(data: Credentials, request: Request):
    throttle("login:" + request.headers.get("x-real-ip", request.client.host), 60)
    throttle("account:" + data.email, 15)
    with db.engine.connect() as c:
        user = db.one(c, "SELECT * FROM users WHERE email=:email", email=data.email)
    try:
        hasher.verify(user["password_hash"] if user else dummy, data.password)
    except VerificationError:
        raise HTTPException(401, "Invalid email or password") from None
    if not user:
        raise HTTPException(401, "Invalid email or password")
    return session(user)


def identity(
    creds: Annotated[HTTPAuthorizationCredentials | None, Depends(HTTPBearer(auto_error=False))],
):
    try:
        claims = jwt.decode(
            creds.credentials if creds else "",
            secret,
            algorithms=["HS256"],
            audience="orderflow-web",
            issuer="orderflow",
            options={"require": ["exp", "iat", "sub"]},
        )
    except jwt.InvalidTokenError:
        raise HTTPException(401, "Please sign in") from None
    with db.engine.connect() as c:
        user = db.one(c, "SELECT id,email,role FROM users WHERE id=:id", id=claims["sub"])
    if not user:
        raise HTTPException(401, "Account unavailable")
    return dict(user)


User = Annotated[dict, Depends(identity)]


def admin(user: User):
    if user["role"] != "admin":
        raise HTTPException(403, "Administrator access required")
    return user


Admin = Annotated[dict, Depends(admin)]

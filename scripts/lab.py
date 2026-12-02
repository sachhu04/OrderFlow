"""Test driver restricted to the separate loopback lab and its Compose project."""

import json
import secrets
import subprocess
import time
from uuid import uuid4

import httpx
from scripts.stack import ROOT, settings

BASE = "http://127.0.0.1:18080"
http = httpx.Client(
    base_url=BASE,
    timeout=15,
    trust_env=False,
    limits=httpx.Limits(max_connections=150, max_keepalive_connections=100),
)
FINAL = {"CONFIRMED", "FAILED", "CANCELLED", "REFUNDED"}


def docker(*args, **kwargs):
    return subprocess.run(
        ["docker", "compose", "-p", "orderflow-lab", *args], cwd=ROOT, check=True, text=True, **kwargs
    )


def inside(service, source, *args):
    return docker(
        "exec", "-T", service, "python", "-", *args, input=source, capture_output=True
    ).stdout.strip()


def request(method, path, token=None, body=None, key=None):
    headers = {}
    if token:
        headers["Authorization"] = "Bearer " + token
    if key:
        headers["Idempotency-Key"] = key
    return http.request(method, "/api/v1/" + path, headers=headers, json=body)


def ok(response):
    assert response.is_success, (response.status_code, response.text[:300])
    return response.json()


def customer():
    data = {"email": f"lab-{uuid4().hex}@example.test", "password": secrets.token_urlsafe(18)}
    return ok(request("POST", "auth/register", body=data))["token"]


def admin():
    env = settings()
    return ok(
        request(
            "POST", "auth/login", body={"email": env["ADMIN_EMAIL"], "password": env["ADMIN_PASSWORD"]}
        )
    )["token"]


def product(operator, units=8):
    product = ok(
        request(
            "POST",
            "admin/products",
            operator,
            {
                "sku": "LAB-" + uuid4().hex[:12].upper(),
                "name": "Lab test product",
                "description": "Isolated verification fixture",
                "category": "Test fixtures",
                "price": 375,
            },
        )
    )
    if units:
        ok(
            request(
                "POST",
                f"admin/products/{product['id']}/adjust",
                operator,
                {"delta": units, "reason": "Test opening stock"},
            )
        )
    return product["id"]


def checkout(token, pid, scenario="success", quantity=1, key=None):
    return request(
        "POST",
        "orders",
        token,
        {"items": [{"product_id": pid, "quantity": quantity}], "scenario": scenario},
        key or uuid4().hex,
    )


def wait(token, oid, timeout=90):
    deadline = time.monotonic() + timeout
    latest = {}
    while time.monotonic() < deadline:
        latest = ok(request("GET", "orders/" + oid, token))
        if latest["state"] in FINAL:
            return latest
        time.sleep(0.25)
    raise AssertionError(f"{oid} did not finish, last state {latest.get('state')}")


def internal(method, service, path, body=None):
    # Keep the service credential inside its container.
    data = inside(
        service,
        """import httpx,os,sys,json
r=httpx.request(sys.argv[1],'http://localhost:8000/internal/v1/'+sys.argv[2],json=json.loads(sys.argv[3]),headers={'X-Internal-Token':os.environ['INTERNAL_TOKEN']},timeout=12)
print(json.dumps([r.status_code,r.json()]))
""",
        method,
        path,
        json.dumps(body),
    )
    return json.loads(data)


def fixtures(count):
    # Provision genuine independent accounts in the isolated order DB without
    # turning a checkout load test into a registration rate-limit benchmark.
    result = inside(
        "orders",
        """import json,sys,secrets
from services.orders.auth import hasher,session
from shared import db
password=hasher.hash(secrets.token_urlsafe(24))
tokens=[]
with db.engine.begin() as c:
    for i in range(int(sys.argv[1])):
        u=db.one(c,"INSERT INTO users(id,email,password_hash,role) VALUES(:id,:email,:pw,'customer') RETURNING *",id=db.uid(),email=db.uid()+'@load.test',pw=password)
        tokens.append(session(u)['token'])
print(json.dumps(tokens))
""",
        str(count),
    )
    return json.loads(result)


def require_lab():
    if not ok(request("GET", "config"))["simulation_controls"]:
        raise RuntimeError("Run make lab before using the isolated test driver")

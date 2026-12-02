"""Trace a real one-unit order through the default full local deployment."""

import json
import secrets
import time
from uuid import uuid4

import httpx


def main():
    client = httpx.Client(timeout=10, trust_env=False)
    api = "http://127.0.0.1:8080/api/v1/"

    def get(url, **kwargs):
        r = client.get(url, **kwargs)
        r.raise_for_status()
        return r.json()

    email = "telemetry-" + uuid4().hex + "@example.test"
    register = client.post(
        api + "auth/register", json={"email": email, "password": secrets.token_urlsafe(24)}
    )
    register.raise_for_status()
    auth = {"Authorization": "Bearer " + register.json()["token"]}
    trace_id = secrets.token_hex(16)
    r = client.post(
        api + "orders",
        headers={
            **auth,
            "Idempotency-Key": uuid4().hex,
            "traceparent": f"00-{trace_id}-{secrets.token_hex(8)}-01",
        },
        json={"items": [{"product_id": "notebook", "quantity": 1}]},
    )
    r.raise_for_status()
    oid = r.json()["id"]
    deadline = time.monotonic() + 90
    state = None
    while time.monotonic() < deadline:
        state = get(api + "orders/" + oid, headers=auth)["state"]
        if state == "CONFIRMED":
            break
        time.sleep(0.4)
    assert state == "CONFIRMED", state
    while time.monotonic() < deadline:
        trace = client.get("http://127.0.0.1:16686/api/traces/" + trace_id)
        data = trace.json().get("data") if trace.is_success else None
        services = set(p["serviceName"] for p in data[0]["processes"].values()) if data else set()
        streams = get(
            "http://127.0.0.1:3100/loki/api/v1/query_range",
            params={"query": '{job="orderflow"} |= "' + oid + '"', "limit": 100},
        )["data"]["result"]
        logs = sum(len(s["values"]) for s in streams)
        targets = get("http://127.0.0.1:9090/api/v1/query", params={"query": "up"})["data"]["result"]
        up = [t["metric"]["job"] for t in targets if t["value"][1] == "1"]
        if services >= {"orders", "inventory", "payments", "worker"} and logs and len(up) >= 4:
            break
        time.sleep(2)
    assert services >= {"orders", "inventory", "payments", "worker"} and logs and len(up) >= 4, (
        services,
        logs,
        up,
    )
    print(
        json.dumps(
            {
                "order_id": oid,
                "trace_id": trace_id,
                "state": state,
                "trace_services": sorted(services),
                "spans": len(data[0]["spans"]),
                "matching_loki_entries": logs,
                "prometheus_targets_up": sorted(up),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()

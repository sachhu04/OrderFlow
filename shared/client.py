import os
import httpx
from fastapi import HTTPException
from shared import telemetry as t

client = httpx.Client(
    timeout=httpx.Timeout(float(os.getenv("SERVICE_TIMEOUT", 2)), connect=1), trust_env=False
)


def remote(service, method, path, *, body=None, params=None, actor=None):
    headers = {
        "X-Internal-Token": os.environ["INTERNAL_TOKEN"],
        "X-Correlation-ID": t.correlation_id.get(),
    }
    if actor:
        headers["X-Actor"] = actor
    response = client.request(
        method, os.environ[service.upper() + "_URL"] + path, headers=headers, json=body, params=params
    )
    response.raise_for_status()
    return response.json()


def proxy(*args, **kwargs):
    try:
        return remote(*args, **kwargs)
    except httpx.HTTPStatusError as exc:
        if exc.response.status_code < 500:
            raise HTTPException(
                exc.response.status_code, exc.response.json()["error"]["message"]
            ) from None
    except httpx.RequestError:
        pass
    raise HTTPException(503, "A dependent service is temporarily unavailable")

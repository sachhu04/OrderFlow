from typing import Literal
from shared.http import create_app
from shared.client import proxy
from . import auth, api, admin

app = create_app("orders")
for router in (auth.router, api.router, admin.router):
    app.include_router(router)


@app.get("/api/v1/schema/{service}", include_in_schema=False)
def schema(service: Literal["orders", "inventory", "payments"]):
    return app.openapi() if service == "orders" else proxy(service, "GET", "/openapi.json")

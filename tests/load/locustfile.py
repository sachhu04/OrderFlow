"""Run through scripts.load, which provisions isolated identities and stock."""

import json
import os
from pathlib import Path
from uuid import uuid4
from locust import HttpUser, between, task, events

config = json.loads(Path(os.environ["ORDERFLOW_LOAD_FIXTURES"]).read_text())
tokens = iter(config["tokens"])


class Buyer(HttpUser):
    wait_time = between(0.15, 0.45)

    def on_start(self):
        self.token = next(tokens)

    @task(5)
    def catalogue(self):
        self.client.get("/api/v1/catalog/products?q=Field", name="catalogue search")

    def buy(self, product, name):
        key = uuid4().hex
        response = self.client.post(
            "/api/v1/orders",
            name=name,
            headers={"Authorization": "Bearer " + self.token, "Idempotency-Key": key},
            json={"items": [{"product_id": product, "quantity": 1}]},
        )
        if response.status_code == 202:
            with open(config["receipts"], "a") as f:
                f.write(json.dumps({"id": response.json()["id"], "product": product}) + "\n")

    @task(2)
    def checkout(self):
        self.buy(config["regular"], "checkout accepted")

    @task
    def contention(self):
        self.buy(config["limited"], "contended checkout accepted")


@events.quitting.add_listener
def final_stats(environment, **kwargs):
    # The periodic CSV writer may have sampled before the last requests completed.
    def summary(entry):
        return {
            "requests": entry.num_requests,
            "failures": entry.num_failures,
            "requests_per_second": round(entry.total_rps, 2),
            "p50_ms": entry.get_response_time_percentile(0.50),
            "p95_ms": entry.get_response_time_percentile(0.95),
            "p99_ms": entry.get_response_time_percentile(0.99),
        }

    rows = {entry.name: summary(entry) for entry in environment.stats.entries.values()}
    rows["aggregate"] = summary(environment.stats.total)
    Path(config["final_stats"]).write_text(json.dumps(rows))

# Local failure drills

Run `make deps` once. Each driver provisions a new customer and a test product in the separate `orderflow-lab` project. The normal project remains available on port 8080. To collect traces and aggregate logs from the lab, use the following commands in sequence.

```sh
make observe-lab
.venv/bin/python -m scripts.faults timeout
.venv/bin/python -m scripts.faults pool
.venv/bin/python -m scripts.faults worker
```

For lightweight drills use `make fault-timeout`, `make fault-pool` or `make fault-worker`. These commands launch the core lab. The direct drivers preserve an already enabled lab telemetry profile. Find lab dashboards on port 13001, Prometheus on 19090, Loki on 13100 and Jaeger on 26686. Compare actual samples and trace IDs in [PROGRESS.md](../../PROGRESS.md).

## A · Lost certainty about a payment

The timeout driver requests the local `timeout` scenario. Payments commits a pending ledger row and a settlement time four seconds ahead, then holds the HTTP response for four seconds. The order worker's two-second read timeout expires. The customer receives a pending receipt and later sees **Payment uncertain**. Subsequent GET requests to the payment ledger observe pending status until settlement, followed by a single confirmed order.

Find the worker's `order.transition` and `saga.retry` entries for that order. The payment call's client span ends before the server response completes. Inspect the timeline's `PAYMENT_UNCERTAIN` span and payment outcome counters. The driver requires the uncertain and confirmed states. Recovery is automatic while the ledger remains reachable. If a downstream outage lasts through the retry budget, inspect the ledger and dependencies and use the operator's **Retry workflow** action. Preserve the original identity when retrying.

The `lost_response` scenario differs at the commit boundary. It records success before delaying its response. The `duplicate_callback` scenario schedules two deliveries with the same ID. The `refund_failure` scenario uses a one-second hold and delayed settlement. The paid order loses its hold and the first refund attempt fails. A later attempt reuses the refund identity and succeeds.

## B · Database pool pressure

The pool driver issues twelve internal requests that hold actual order-service database connections in `pg_sleep(6)`. The service owns eight connections with zero overflow and a two-second pool timeout. A separate authenticated customer's order-list read runs during the hold. The driver checks that some holds succeed, others time out, the read returns 503 and a fresh read returns 200 after pressure subsides.

Inspect `database.unavailable` with error class `TimeoutError`, HTTP 503 counts, the request-duration histogram and the order-service pool gauge. Locate the failing request by response request ID. The trace shows time in the order API without a corresponding payment or stock mutation. The run ends when the transactions release their connections. For persistent pressure inspect long transactions, concurrent callers and pool budgets. Increasing pool size also increases pressure on PostgreSQL's total connection budget.

## C · Worker death after a committed charge

The worker driver places a lost-response order and waits until the payment API lists a successful charge. It confirms the order is still `PAYMENT_PENDING`, sends SIGKILL to the isolated worker, then starts that same container. The customer sees a processing delay. The interrupted order database transaction rolls back, while the payment side effect survives. A stale outbox lease or late delivery lets another worker resume using the same participant key.

Observe the gap between the initial payment record and the next order transition. A span buffered inside the killed process may be missing. The preserved outbox carrier reconnects the recovery attempt to the original trace. Compare the worker scrape target, outbox deliveries and payment logs. The script asserts one successful charge, one hold, one sale and a confirmed order. If the worker stays down, run `docker compose -p orderflow-lab start worker`. Check Beat and Redis before retrying a parked order.

## Reset and inspect

Each individual simulated charge and hold is scoped to its request. The worker driver starts the worker in a finally block. `make reset-faults` restores the lab services with simulation controls disabled. `make lab` or `make observe-lab` enables them for a new exercise. Historical orders, movements, faults and traces remain available until their storage or retention expires. Stop the entire lab while keeping its database with `docker compose -p orderflow-lab -f docker-compose.yml -f compose.observability.yml down`.

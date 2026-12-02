# OrderFlow

What should a checkout do if the payment service records a charge and the order worker dies before it gets the response? Charging again could bill the customer twice. Releasing the stock could leave a paid customer with nothing to ship.

OrderFlow is a small commerce application built around that problem. Customers order workspace supplies and follow their order history. Operators manage stock and investigate failed purchases. Orders, inventory and simulated payments each have their own database, so a crash can leave one service a step ahead of another. You can reproduce that exact failure, restart the worker, and count the charges and stock movements afterward.

## Run it locally

You need Docker with Compose v2 or newer, Python 3, and Make. The first build downloads images and dependencies.

```sh
git clone https://github.com/sachhu04/OrderFlow.git
cd OrderFlow
make up
```

Open the [catalogue](http://localhost:8080), choose **Sign in → Create an account**, and add a Field Notes Journal to your cart. Placing the order opens a timeline. Refresh the page or come back through **My orders** to see the same purchase. All payments are simulated.

For the operator view, sign in with `operator@orderflow.local` and the generated `ADMIN_PASSWORD` in your local `.env`. Open **Inventory**, adjust the journal's stock with a reason, then find the adjustment in **Operations ledger → Movements**. Startup applies the migrations and seeds six products. Running the seed again preserves stock changes. Use `make down` to stop the main stack and keep its data.

## What happens after “Place order”

1. **Accept the order.** The order API asks inventory for current prices and calculates the total in integer cents. One PostgreSQL transaction writes the order, its price snapshots, the customer's idempotency key and an outbox entry. A `202 Accepted` response means the customer has a durable order ID. Repeating the same submission returns that ID.
2. **Reserve the whole basket.** Inventory visits products in a consistent order. Each update requires enough available stock. If the last item is short, the transaction rolls back the earlier holds as well. Catalogue caching can speed up browsing, but PostgreSQL decides whether a reservation succeeds.
3. **Settle the payment.** The worker submits a simulated charge under the order ID. A decline sends it down the stock-release path. A timeout leaves the outcome open. The worker records `PAYMENT_UNCERTAIN` and reads the payment ledger before deciding what to do next.
4. **Finish or compensate.** A settled payment and a valid reservation become a confirmed order. If the hold expired before confirmation, the system refunds the charge. Each transition records a reason that the customer or operator can read later.

This timeline came from the payment-timeout drill. The customer bought one item for $3.75. Between “Payment pending” and “Confirmed,” you can see the point where checkout lost the response and had to check the ledger.

![OrderFlow order timeline showing a $3.75 purchase passing through Payment Uncertain, Finalizing and Confirmed](docs/images/payment-recovery.png)

### Service boundaries

```mermaid
flowchart LR
    Browser --> Gateway[Nginx]
    Gateway --> UI[React frontend]
    Gateway --> Orders[Order API]
    Gateway -->|catalogue| Inventory[Inventory API]
    Orders -->|quote and admin requests| Inventory
    Orders -->|admin requests| Payments[Payment API]
    Orders --> OrderDB[(Orders DB)]
    Beat[Celery Beat] --> Redis[(Redis)]
    Redis --> Worker[Celery worker]
    Worker -->|claim outbox events and record progress| OrderDB
    Worker -->|reserve, confirm, release| Inventory
    Worker -->|charge, reconcile, refund| Payments
    Payments -->|callback| Orders
    Inventory --> StockDB[(Inventory DB)]
    Payments --> Ledger[(Payments DB)]
```

One PostgreSQL container hosts three logical databases with separate credentials. Each FastAPI service writes its own data. The order worker coordinates the steps, a pattern called an *orchestrated Saga*. Redis carries Celery messages and supports caching and rate limiting. PostgreSQL keeps the record of work still owed.

A dispatcher publishes due outbox events and gives each delivery a lease. If the worker dies, the unfinished event becomes eligible again. That means a participant can receive the same request twice. Reserving stock, charging, confirming and refunding all use stable identities so replaying a step is safe. The trade-off is that a worker holds an order row and a database connection during a bounded call to another service. [Transaction boundaries and sequence diagram](docs/design.md) · [Delivery and locking decision](docs/adr/0002-delivery-and-locking.md)

## Three failures you can reproduce

Install Python 3.12 and Node.js 22+ for the development tools, then run `make deps` once. Each command below brings up the isolated lab on port 18080. The lab has its own stock, users, worker and database volume.

| Command | What the driver does | What the driver checks |
| --- | --- | --- |
| `make fault-worker` | Kills the worker after the simulated charge commits, while the order still says payment is pending. Restarts that worker. | The order confirms. Exactly one charge succeeds, with one hold and one sale in the inventory journal. |
| `make fault-timeout` | Delays the payment response beyond the worker's HTTP timeout. | The history contains an uncertain payment followed by confirmation after reconciliation. |
| `make fault-pool` | Sends twelve requests that hold real connections against an eight-connection pool. A customer reads their orders during the drill. | The customer receives a 503 during pressure and a 200 after the connections return to the pool. |

For traces during a drill, run `make observe-lab`, then run a driver directly, for example `.venv/bin/python -m scripts.faults worker`. To disable the lab's simulation controls, run `make reset-faults`. [Failure runbook](docs/runbooks/failures.md)

## What testing turned up

**Five units, 100 customers.** The contention test starts 100 independent customers against the same product and waits for every order to finish. Five confirmed and 95 failed for lack of stock. The product ended with zero units available and zero reserved. The lowest running balance in the movement journal was also zero. [PostgreSQL integration tests](tests/integration/test_transactions.py)

**Restarting a container exposed a routing bug.** Early recovery tests started returning 404s on routes that had worked before the interruption. Recreating services had changed their addresses while Nginx still held its old upstream addresses. The gateway now re-resolves service names through Docker DNS. The interruption driver stops and starts the same worker, which lets the test isolate the crash it intends to exercise. [Gateway configuration](infrastructure/nginx/default.conf) · [Fault drivers](scripts/faults.py)

**A fast checkout receipt can hide a long wait.** In a local Locust run with 12 users, an eight-thread worker and telemetry enabled, all 306 accepted checkouts eventually reached a terminal state. Ordinary checkout submissions had a P95 of **27 ms**. For those same 215 orders, the P95 from creation to terminal state was **123.81 seconds**. Worker throughput under a burst is the clearest remaining performance limitation. The benchmark driver therefore records both HTTP statistics and final business outcomes. [Measurements and test environment](PROGRESS.md) · [Load driver](scripts/load.py)

The recorded local verification run passed **45 tests** across unit checks, PostgreSQL integration, end-to-end checkout and browser journeys. To reproduce the checks, run the lab suites sequentially so a worker-interruption drill cannot interfere with a browser checkout.

| Command | Coverage |
| --- | --- |
| `make lint test` | Ruff, TypeScript, Vite production build and 17 unit tests |
| `make integration` | 16 database and checkout tests, including duplicate delivery, contention, refunds and worker recovery |
| `make browser` | 12 desktop and mobile checks across Chromium, Firefox and WebKit |
| `make load` | Locust traffic followed by reconciliation of accepted receipts and remaining stock |
| `make audit` | npm and Python dependency advisories. The Python check requires `uvx`. |

## Observability and IncidentPilot

OrderFlow is the reference application for **IncidentPilot**, a separate incident-investigation project. The lab gives an investigator a known failure to diagnose. For example, a customer reports a 503 during pool exhaustion. The response carries a request ID, Loki can find the corresponding database timeout, and Jaeger shows which service handled the request. The operator can compare the diagnosis with the fault they actually triggered.

Run `make observe` for the main monitoring stack. With the development dependencies installed, `.venv/bin/python -m scripts.verify_observability` buys one journal and checks for a trace through orders, inventory, payments and the worker, matching logs, and healthy scrape targets.

| Local interface | Where to open it |
| --- | --- |
| Application and API | [Catalogue](http://localhost:8080) · [Operator dashboard](http://localhost:8080/#admin/overview) · [Swagger UI](http://localhost:8080/api/v1/docs) |
| Metrics and dashboards | [Prometheus](http://localhost:9090) · [Grafana operations dashboard](http://localhost:3001/d/orderflow) |
| Traces and logs | [Jaeger](http://localhost:16686) · [Loki readiness](http://localhost:3100/ready) |

Grafana uses `admin` and the generated `GRAFANA_PASSWORD` in `.env`. The monitoring guide lists the lab ports, PromQL and LogQL queries, trace retrieval endpoints, and alert feed available to IncidentPilot. [Monitoring integration contract](docs/incidentpilot.md)

## Where to read the code

| Start here | What to look for |
| --- | --- |
| [Checkout API](services/orders/api.py) | The transaction that turns a cart submission into an order and its first outbox event |
| [Workflow](services/orders/workflow.py) and [worker jobs](services/orders/jobs.py) | State transitions, retries and the boundary where a worker can die after a remote commit |
| [Inventory reservations](services/inventory/reservations.py) | Conditional stock updates, multi-item rollback and expiry |
| [Payment ledger](services/payments/ledger.py) | Authoritative payment status, duplicate callbacks and refund attempts |
| [Frontend](frontend/src) | Customer checkout, order tracking, inventory management and operator ledgers |

The MVP covers one stock location, USD and full-order payments on a single Docker host. A deployment handling real customers would need a payment-provider integration, TLS, rotating service credentials, tested backups and a telemetry retention policy. The learning guide walks through one order in detail and includes exercises for exploring those design decisions. [Learning guide](LEARN.md) · [API contracts](docs/api.md) · [Security model](docs/security.md) · [Deployment runbook](docs/runbooks/deployment.md)

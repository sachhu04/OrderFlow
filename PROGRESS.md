# OrderFlow implementation and verification

The starting directory was empty. Deliver the local application in this order.

1. Define service ownership, migrations and local runtime.
2. Implement inventory and payment contracts, then the durable checkout workflow.
3. Connect customer and operator interfaces to the gateway.
4. Provision telemetry, fault scenarios, tests and engineering documentation.
5. Launch the stack, exercise success and failure paths, and record measured results here.

## Implementation checkpoint

All three services, migrations, customer and administrator screens, Compose deployment and telemetry stack are running locally. The six-product catalogue and administrator seed are repeatable. Unit checks passed and a PostgreSQL test with 100 distinct customers confirmed exactly five orders from five units. A seeded, successful request reached all four traced processes and produced searchable Loki events.

Worker recovery testing exposed stale Nginx upstream addresses after service recreation. The gateway now uses Docker DNS re-resolution, and the interruption harness restarts only the worker it stops. The dependency checks also found advisories in the original pins. Updated backend and frontend dependency sets passed their respective audits. Full verification and performance results follow below.

## Deployment and measurements · 3 December 2026, India time

Both Compose projects launched on an arm64 Mac with Docker Engine 29.6.2. Docker reported eight CPUs and 8,321,798,144 bytes of memory. The main deployment uses its full observability stack. The separate lab enables controlled faults. No cloud deployment was performed.

### Measured database plans

On the lab PostgreSQL server, EXPLAIN (ANALYZE, BUFFERS) for a dispatcher claim with an empty due queue used the partial outbox_due index, returned zero rows, hit one shared buffer and executed in 0.065 ms. A history lookup for one stored order used a bitmap scan on history_by_order and a 25 kB quicksort, returned five rows, hit eight shared buffers including the order lookup and executed in 0.173 ms. These are warm local samples on a small dataset. Neither query establishes an improvement over an earlier design.

### Main-stack telemetry

The verifier purchased one notebook in order b61e573f-d594-4a25-8a08-8d15fbebb4eb and observed CONFIRMED. Trace c2f1a19c295c2d1791df24d9a933f762 had 26 exported spans at the time of query, spanning orders, inventory, payments and worker. Loki returned 16 matching entries. Prometheus returned four healthy application scrape targets. The verifier polls for evidence, so additional buffered spans can arrive later.

### Local load sample

Locust 2.42.3 ran with 12 independent user accounts, a requested duration of 20 seconds, 0.15–0.45 second think time, one eight-thread worker, and telemetry enabled. The regular SKU began with 10,000 units and the contention SKU with five. The shutdown hook took the final HTTP statistics after the request phase. The driver waits for terminal outcomes separately.

| Operation | Requests | HTTP errors | Requests/s | P50 ms | P95 ms | P99 ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Catalogue search | 467 | 0 | 23.76 | 4 | 18 | 36 |
| Regular checkout submission | 215 | 0 | 10.94 | 9 | 27 | 65 |
| Contended checkout submission | 91 | 0 | 4.63 | 9 | 62 | 70 |
| Aggregate | 773 | 0 | 39.33 | 6 | 23 | 62 |

These latencies cover HTTP responses, including checkout acceptance. PostgreSQL records actual workflow completion later. This short local sample does not establish sustained production capacity.

The final Locust report reconciled all 306 accepted checkouts. The regular product had 215 confirmations. The limited product had five confirmations, 86 stock failures and zero units remaining. Terminal times from order creation to the last state update were substantially longer than HTTP acceptance. Regular orders had P50 115.35 s and P95 123.81 s. The contended cohort, which includes stock failures, had P50 27.03 s and P95 46.01 s. The last regular order finished about 138 seconds after the first was submitted. This is a demonstrated worker-throughput limitation. A simultaneous browser test also exceeded its 45-second confirmation deadline during the burst.

### Failure evidence

All three cases ran against the isolated, telemetry-enabled lab. The following trace links point to its in-memory Jaeger and remain available only within its retention window.

| Drill | Customer outcome and persisted result | Retrieved telemetry |
| --- | --- | --- |
| Payment timeout | Order 3c94f235-b2e7-4e93-a642-8df55641cf2a passed through PAYMENT_UNCERTAIN, FINALIZING and CONFIRMED. | [50 spans across four services](http://localhost:26686/trace/5c36f25e813d997e24143feed33db69c). Loki returned 51 matching records, including the pending-ledger retry. |
| Pool exhaustion | Eight holds succeeded, four timed out. A customer read returned 503 and the subsequent read returned 200. Request fcee7135-5e7f-4a49-ac68-eac0b7585681 identified the failed read. | [Four spans in orders](http://localhost:26686/trace/0ba9be70d26ee6402d3ab76e2e650b82). Loki returned the HTTP record and database TimeoutError. |
| Worker interruption | Order b5997719-c07d-4f02-acb6-d0073cbac13d was PAYMENT_PENDING after the charge committed. Following SIGKILL and restart, it reached CONFIRMED with one successful charge, one hold and one sale. | [34 spans across four services](http://localhost:26686/trace/4f2df045b91862b5250d6a132a2f6731). Loki returned 57 records matching the order ID. |

### Verification commands

- `make lint test` passed Ruff, TypeScript, the Vite production build and 17 unit tests, including the production fault gate.
- `ORDERFLOW_LIVE=1 .venv/bin/pytest -q -s tests/integration tests/e2e/test_checkout.py` passed all 16 real-database and checkout tests in 99.87 seconds. The run checked refund recovery, duplicate callbacks delivered twice but consumed once, replay of a consumed event, an outbox row persisted while the worker was stopped, and the 100-customer race.
- npm audit and pip-audit of the resolved runtime requirements each reported zero known vulnerabilities after updating the affected pins. The GitHub Actions workflow was supplied for subsequent remote execution.
- HTTP checks reached the main catalogue, health, Swagger UI and schema. Authenticated retrieval verified eight provisioned Grafana panels. Prometheus exposed the two configured alert rules.
- `python3.12 -m scripts.browser_matrix` passed all 12 browser tests in 33.70 seconds on the idle lab. Each of Chromium, Firefox and WebKit exercised mobile and desktop catalogue states, cart edits, an empty search, a rendered API error, customer registration and confirmation, and administrator inventory and ledger navigation. The pinned Linux runtime provided the cross-browser matrix after native macOS Firefox failed to launch. The final matrix also verifies checkout key generation on the private HTTP gateway hostname.
- In total, 45 automated tests passed across the three suites. The two local deployments are running. Running the fault, load and browser suites sequentially gives each suite control of the lab worker and separates baseline behavior from deliberate pressure.

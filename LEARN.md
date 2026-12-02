# Learn OrderFlow by following one order

Start the stack with `make up`. Buy one notebook, open the timeline, and keep its order ID. Use that same example while reading these files.

## Source reading order

1. **Boundaries.** Read `docker-compose.yml`, `infrastructure/nginx/default.conf` and `infrastructure/postgres/01-databases.sql`. Draw the three service logins and their HTTP connections. Only the gateway publishes an application port.
2. **Input and invariants.** Read `shared/contracts.py`, `shared/product_contracts.py` and `services/orders/domain.py`. Notice strict integer quantities, canonical basket ordering and the permitted transition graph.
3. **Commit point.** Read `services/orders/auth.py` and `api.checkout` in `services/orders/api.py`. Follow the key lock, quote, immutable receipt and transaction scope. Look up the matching unique constraints in `migrations/versions/orders_0001.sql`.
4. **Delivery.** Read `services/orders/workflow.py` in the order `enqueue`, `transition`, `process`, `advance`. Read `services/orders/jobs.py` to see who invokes each step and when a missing message becomes eligible again.
5. **Participants.** Read `services/inventory/reservations.py` and `services/payments/ledger.py` alongside their migration SQL. Trace one hold and sale, then one decline and release.
6. **Browser.** Read `frontend/src/api.ts`, `catalogue.tsx`, `customer.tsx` and `admin.tsx`. Follow the stable checkout key and polling timeline into the actual gateway APIs.
7. **Evidence.** Run `make integration`, then read `tests/integration/test_transactions.py`, `scripts/faults.py` and `scripts/verify_observability.py`. Compare database invariants with logs and traces for the same business action.

## Walk the transactions

The browser keeps the cart locally and the bearer session in sessionStorage. On submission, the API validates the JWT and loads the user. It hashes a canonical version of the request, acquires a per-user/key transaction lock and looks for a previous receipt. A repeat ends here. A new request calls inventory for current prices. It commits snapshots, total, initial state, history, Saga, request mapping and the first outbox row in the orders database. A rollback removes the entire pending order and its work.

Celery Beat publishes a periodic dispatch task through Redis. Dispatch takes a small batch of due rows, publishes each event ID and renews its lease. Each workflow task reads durable state. The worker locks an event and the order before calling a participant. Because only one writer holds the order lock, cancellation and the transition into payment have a defined ordering. A later cancellation can be refused even if the button was visible moments earlier.

The reserve call commits in a different database. Rows are updated in product-ID order and each update has a stock predicate. A basket can fail on its last item and still leave every balance unchanged. The payment call commits on its own database. A timeout gives the caller no evidence about settlement. The Saga reads the ledger by order ID, uses the same key for a safe replay if absent and reconciles pending results. After successful payment it confirms the hold. Expired inventory requires a refund. Definitive decline requires a release. Each step appends history and schedules its successor in one order transaction.

After interruption, some effects can exist without a corresponding local transition. A duplicate reservation sees its fingerprint and held state. A duplicate charge sees its original payment. A repeated confirmation sees sold inventory. Once a consumer commits, its event completion bit and processed marker suppress repeated execution. Redis can lose a message without destroying the state required to regenerate it.

## Observe and reason

Start `make observe` and run `.venv/bin/python -m scripts.verify_observability`. Search the emitted trace ID in Jaeger and the order ID in Loki. The request span carries across the quote HTTP call, into the outbox carrier and into later worker spans. Metrics aggregate by route template, outcome and state. Inspect times and order identifiers in logs or traces when debugging an individual customer.

The application trusts its internal network and a shared service token. The gateway removes caller-supplied internal identity headers. Every authenticated request reloads role and ownership from PostgreSQL. Main and lab deployments use different databases. Review [the security model](docs/security.md) before adapting this design to an external network.

The primary scaling constraints are hot inventory rows, worker concurrency, finite DB pools, polling cadence and growing journal tables. Reads from the catalogue cache still fetch balances from PostgreSQL. The short HTTP deadline limits time holding the order lock. Compare these trade-offs with deployment alternatives in [the design guide](docs/design.md).

## Interview questions and answers

| # | Question | Answer grounded in this implementation |
| --- | --- | --- |
| 1 | What does a 202 receipt guarantee? | The orders transaction committed the request identity, snapshots, initial history, Saga and first event. Settlement can still fail. |
| 2 | Why store a product name and price on each line? | A later catalogue edit must preserve the customer's original receipt. |
| 3 | Where is the total calculated? | The order API multiplies inventory-quoted unit cents by validated quantities using `domain.total`. |
| 4 | Can two customers use the same checkout key? | Yes. The primary key combines user ID with the supplied key. |
| 5 | What if one key is reused with a different quantity? | The API compares the canonical request fingerprint and returns 409. |
| 6 | Why sort basket lines? | Sorting gives equivalent payloads the same fingerprint and gives overlapping reservations a consistent row-lock order. |
| 7 | What prevents a negative available balance? | A conditional update requires sufficient stock and the inventory table also has a non-negative check constraint. |
| 8 | How is a partial basket rolled back? | The hold row, item updates and movement records execute within one inventory transaction. |
| 9 | How does a reserve retry avoid a second deduction? | A per-order lock serializes reservation creation. The existing fingerprint and state determine the replay result. |
| 10 | Why can a release write an empty reservation? | A release tombstone fences a delayed reserve request for the same order. |
| 11 | What prevents double release? | Only a HELD row executes the release deltas. Later calls read its final state. |
| 12 | What if the expiry sweep runs late? | Confirm checks the wall clock while finalizing the reservation and expires an overdue hold itself. |
| 13 | Who owns payment truth? | The payments database records pending, settled, declined and refunded states plus a separate attempt journal. |
| 14 | Why is PAYMENT_UNCERTAIN a distinct state? | A failed response can hide a committed charge. The next action must consult the ledger. |
| 15 | What if GET payment returns 404 during recovery? | The Saga re-enters payment submission and reuses the same order key and amount. |
| 16 | What prevents an unsafe refund after a confirmation timeout? | Transient confirmation failures retry the idempotent participant call. Only a definitive missing or closed reservation takes the refund path. |
| 17 | Can a customer cancel after payment starts? | The cancellation endpoint locks the order and accepts only pending or inventory-reserved orders. |
| 18 | Where does orchestration resume after a crash? | The unfinished outbox event remains eligible, and the next worker reads the committed order and Saga state. |
| 19 | What if Redis loses the published event? | The outbox lease expires and dispatch publishes its ID again. |
| 20 | What if two dispatchers race? | Each locks a bounded due batch with SKIP LOCKED so another dispatcher can select other work. |
| 21 | What if a task completes but its acknowledgement is lost? | The next consumer sees the completed event and returns. |
| 22 | Why is the callback only a hint? | Callbacks can be duplicated or late. A receipt can accelerate polling while the ledger determines the business outcome. |
| 23 | When does a workflow park? | Ten consecutive handled HTTP or pending-result failures reach the cap. A successful transition resets the count. |
| 24 | How does an operator resume a parked order? | The retry endpoint locks the order, resets the Saga counters, writes an audit row and enqueues new work. |
| 25 | Why are cache keys versioned? | A committed catalogue edit increments the database generation. Old metadata naturally expires and cannot shadow the new generation. |
| 26 | How can stock stay fresh on cache hits? | The catalogue merges cached product metadata with a fresh query of the page's current balances. |
| 27 | Which access check protects another customer's order? | The detail query includes the authenticated owner ID, with an explicit administrator exception. |
| 28 | Why avoid order IDs in metric labels? | Every new order would create another time series. Trace attributes and structured log fields support that lookup. |
| 29 | How does tracing survive queue boundaries? | The order transaction stores a W3C carrier with the event. The consumer extracts it before starting the next span. |
| 30 | What does the 100-customer test actually verify? | Independent accounts submit checkouts for five units. The test waits for 100 terminal states and checks the movement ledger's minimum running balance. |
| 31 | Why can the API show 503 during pool pressure? | Synchronous transactions occupy a finite pool. An unrelated request that cannot check out a connection within two seconds receives a structured dependency error. |
| 32 | Can HTTP throughput alone prove successful sales? | A fast 202 can end in a stock failure. The load driver reconciles accepted receipts against terminal outcomes and residual stock. |

## Coding exercises

Work in the isolated lab. For each exercise, record the observed behavior before changing code, add a focused assertion and repeat the same workflow.

1. Use the catalogue API to find one SKU by substring and compare its available balance with the product detail response.
2. Add a quantity validation case to `tests/unit/test_domain.py` and explain the expected 422.
3. Reorder a two-product basket and prove its checkout key returns the same receipt.
4. Edit an existing product's price and verify that an old order retains its original total.
5. Extend the cart with a per-line subtotal derived from quantity and unit cents. Compare it with the submitted order.
6. Add a category filter test that verifies inactive products disappear after changing the catalogue generation.
7. Test mixed baskets with a missing final product. Inspect every affected inventory movement after rollback.
8. Race two stock adjustments against one remaining unit. Assert one succeeds and the other returns 409.
9. Replay a consumed outbox event directly through the worker. Count terminal history entries and sale movements.
10. Introduce a short delay in a lab-only inventory confirmation call. Measure the time spent holding the order row.
11. Deliver a callback twice, then reuse its ID with a different order. Verify one receipt and a conflict.
12. Exhaust a Saga's retry budget in the lab, restore the participant, and test the audited administrator retry.
13. Add keyset pagination to one order-list endpoint while preserving stable ordering when timestamps tie.
14. Measure two different worker concurrency settings with identical Locust fixtures. Report HTTP acceptance and business completion separately.
15. Design an outbox retention policy. Show with a test how your retention horizon interacts with delayed duplicate events.
16. Add a deployment upgrade that splits reading from the order history into a read replica. Define required consistency for tracking and test a lagging replica before exposing it to customers.

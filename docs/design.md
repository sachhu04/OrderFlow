# System and transaction design

## Request boundaries

The order API is the customer identity authority. A checkout accepts product IDs, quantities, a simulation mode and an idempotency key. A synchronous inventory quote supplies names and integer USD cents. The order database commits the header, price snapshots, Saga row, first history record, idempotency mapping and outbox event together. Checkout returns HTTP 202. Inventory or payment unavailability after that commit leaves an inspectable order.

The worker locks the outbox event and order row for one step, makes a bounded internal HTTP call, writes the transition and inserts the successor event in the same transaction. Each service commits its own side effect independently. Replaying the worker after a crash can repeat the HTTP call. The participant returns a result tied to the existing order identity. This design deliberately holds an order-database connection during an internal call and makes pool size a practical throughput constraint.

```mermaid
sequenceDiagram
  participant B as Browser
  participant O as Order API
  participant W as Worker
  participant I as Inventory
  participant P as Payments
  B->>O: Basket and idempotency key
  O->>I: Quote active product prices
  O->>O: Commit order, snapshots and outbox
  O-->>B: 202 with order ID
  W->>I: Reserve basket by order ID
  I-->>W: HELD
  W->>P: PUT charge with order ID and amount
  alt Settled payment
    P-->>W: SUCCEEDED
    W->>I: Confirm hold
    alt Hold available or already sold
      W->>W: CONFIRMED
    else Expired or closed hold
      W->>P: Refund original charge
      W->>W: REFUNDED
    end
  else Definitive decline
    W->>I: Release hold
    W->>W: FAILED
  else Missing or delayed response
    W->>W: PAYMENT_UNCERTAIN
    W->>P: Read ledger
    P-->>W: Pending, settled, declined or absent
  end
```

The transition graph lives in `services/orders/domain.py`. Every normal transition goes through `workflow.transition`. Payment uncertainty can return to payment submission only after a status lookup reports that the charge is absent. The retry uses the original key and fingerprint. An expired reservation after a settled payment takes the refund branch. A confirmed sale is terminal. A cancellation before payment starts writes compensation intent under the same order lock as the worker.

## Data ownership

```mermaid
erDiagram
  USERS ||--o{ ORDERS : places
  USERS ||--o{ IDEMPOTENCY_RECORDS : scopes
  ORDERS ||--|| IDEMPOTENCY_RECORDS : replays
  ORDERS ||--|{ ORDER_ITEMS : snapshots
  ORDERS ||--|{ ORDER_HISTORY : transitions
  ORDERS ||--|| SAGA_INSTANCES : coordinates
  ORDERS ||--o{ OUTBOX_EVENTS : schedules
  ORDERS ||--o{ PROCESSED_EVENTS : consumes
  CATEGORIES ||--o{ PRODUCTS : groups
  PRODUCTS ||--|| INVENTORY : stocks
  PRODUCTS ||--o{ INVENTORY_MOVEMENTS : journals
  RESERVATIONS ||--o{ RESERVATION_ITEMS : holds
  PRODUCTS ||--o{ RESERVATION_ITEMS : allocates
  PAYMENTS ||--|{ PAYMENT_ATTEMPTS : records
  PAYMENTS ||--o| REFUNDS : refunds
  PAYMENTS ||--o{ CALLBACKS : notifies
```

The three groups in the diagram are three databases. Cross-service identifiers are opaque text. An inventory movement records actor, order, signed deltas and reason. Product edits also produce journal entries. Operator recovery writes to the order database's `audit_logs`. The catalogue generation counter is a singleton in inventory. Owner-local foreign keys, uniqueness, non-negative stock checks and positive amount checks are in `migrations/versions/*_0001.sql`. History and journals use server timestamps with time zones.

## Inventory invariant

For a quantity q, a hold subtracts q from available and adds q to reserved. A sale subtracts q from reserved. Release or expiry restores q to available and subtracts q from reserved. Each mutation and its journal record share a transaction. An adjustment may touch only available stock.

A transaction-scoped advisory lock serializes competing commands for the same order, even when its reservation row does not yet exist. The basket validator sorts distinct product IDs. Each conditional SQL update locks its inventory row and requires sufficient available stock and an active product. PostgreSQL rechecks the row predicate after concurrent modification. Failure anywhere rolls back every previous line. Confirmation checks the expiry time while holding the lock. A release of an absent reservation records a tombstone so a delayed reservation cannot allocate stock later. Product metadata is cached under a committed database generation. Live balances and quote/hold decisions come from PostgreSQL.

## Delivery, retries and recovery

Beat schedules a dispatcher every half-second. The dispatcher selects due rows with `FOR UPDATE SKIP LOCKED`, publishes their IDs to Redis, increments delivery counts and moves their due time forward 12 seconds. A worker acknowledges tasks late. An outbox row stays eligible for redispatch until consumption commits. If publishing succeeds and the dispatcher rolls back, the message can be delivered twice. If Redis loses a message after publication, the lease expires and another dispatch can recover it.

The consumer locks each event, ignores completed events and commits the processed marker, completion bit and next business action together. Trace context is stored with each event. Polling, callbacks and expiry are periodic. A payment callback deduplicates its immutable event ID and order pair, then accelerates an outstanding poll. Callbacks cannot declare a payment successful. Failed callback deliveries back off and stop after ten failures. The payment ledger exposes the count for inspection.

HTTP errors and pending payments retry with backoff capped at 60 seconds. Ten consecutive unsuccessful steps park the Saga. An administrator can retry a parked workflow after checking dependencies. An unexpected exception rolls back the step, emits a task failure and leaves the original event recoverable. The lease permits additional attempts while the fault persists. Operators should inspect recurring task failures and repair their cause.

## Capacity and deployment

The local worker runs eight threads. The API and worker each have independent SQLAlchemy pools of eight with zero overflow. Rate limiting, worker concurrency and connection counts should be budgeted against PostgreSQL's connection limit before scaling. Lock order eliminates a common multi-item deadlock cycle. Long transactions and hot SKUs still serialize work. The partial due-event index and owner/time order index support scheduling and history paging. SQL plans measured on the lab are in [verification results](../PROGRESS.md).

For deployment, migrate each database once per release before adding replicas. Increase workers while measuring queue depth, lock wait and pool utilization. Split heavy administrative reads from checkout traffic when measurements justify it. The local Beat process should have one active scheduler. Additional dispatchers can share outbox rows. A multi-host installation needs managed state, authenticated transport, secret rotation, log shipping and backups tested by restoration. Add retention and archival policies for the outbox, processed events, payment attempts and audit history before a long-lived installation.

PostgreSQL documents the locking clauses used by the dispatcher. Celery documents late acknowledgements and their failure windows. [PostgreSQL SELECT](https://www.postgresql.org/docs/17/sql-select.html) · [Celery task guide](https://docs.celeryq.dev/en/stable/userguide/tasks.html).

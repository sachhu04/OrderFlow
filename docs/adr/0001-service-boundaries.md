# ADR 1 · Service ownership and storage

**Decision.** Run three independent FastAPI processes and give each its own PostgreSQL database and credentials. Authentication and orchestration live with orders. Stock allocation lives with inventory. Settlement and refunds live with payments.

**Reason.** The demonstration requires independently committed state and a failure between two commits. A shared table transaction would remove that failure window. Separate PostgreSQL containers would increase local memory usage while adding little to the data-ownership demonstration. The bootstrap SQL revokes default database connectivity. Service API clients carry business requests across boundaries.

**Cost.** The local database server remains a shared failure domain. Cross-service admin views call participant APIs. Cross-database joins and foreign keys are unavailable.

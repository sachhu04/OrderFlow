# ADR 2 · Durable orchestration and contention

**Decision.** PostgreSQL owns workflow progress. A transactional outbox feeds Celery over Redis. Conditional stock updates in a canonical product order enforce multi-item allocation. Each order has a participant idempotency identity.

**Reason.** A publish immediately before or after the order commit can lose work or expose uncommitted state. A due-event row and repeatable consumer close that gap. The dispatcher can share work through skipped locked rows. The payment step checks its ledger after an ambiguous response. Only a definitive decline or a known closed hold can initiate financial compensation.

**Cost.** Polling introduces delay. Lease expiry allows duplicate delivery. Order rows and worker connections are held during short participant calls. Global two-phase commit would couple availability across services. A separate streaming platform would add infrastructure without improving the five-unit stock invariant.

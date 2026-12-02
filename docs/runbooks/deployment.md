# Local deployment and recovery

From the repository root run `make up` for the core stack. `scripts/configure.py` generates secrets once. Keep the generated configuration with the data volume. PostgreSQL initializes roles and logical databases only on the first boot of an empty data directory. Changing database passwords in the environment alone will break existing service logins.

`make observe` adds Prometheus, Loki, Alloy, the OTLP collector, Jaeger and Grafana and enables trace export in the API and worker processes. `make lab` starts an independent fault-enabled core stack on port 18080. `make observe-lab` gives that lab separate telemetry endpoints and data volumes. Only one local scheduler should run per project. Docker checks PostgreSQL, Redis and API readiness before starting dependent services.

## Routine operations

| Action | Command |
| --- | --- |
| Inspect service status | `docker compose ps` |
| Check main liveness | `curl http://localhost:8080/health` |
| Check participant readiness | `docker compose exec -T inventory python -c "import httpx; print(httpx.get('http://localhost:8000/ready').json())"` |
| Apply current revisions | `make migrate` |
| Seed missing demo products and operator | `make seed` |
| Follow service logs | `make logs` |
| Inspect background failures | `docker compose logs --tail 100 worker` |
| Restore a stopped worker | `docker compose start worker` |
| Stop main services and retain data | `make down` |

API containers migrate only their own database at startup. The same Alembic revision chain selects owner-specific operations. `0001` is the baseline. `0002` adds callback failure tracking in payments. A future release should add a revision rather than changing previously applied SQL. Test upgrades with an existing data volume. Run production migrations once per service ahead of replicas.

## Investigate a stalled order

1. Inspect the order timeline and last error in the admin order monitor. Check the payment and reservation ledgers for the same order ID.
2. Check PostgreSQL, Redis, Beat and worker health. For an unavailable participant, restore its service and let pending work resume. Inspect the due-event table through the operations ledger.
3. If the Saga parked after its retry budget, verify the underlying dependency, then use **Retry workflow**. This schedules a fresh step against the existing order identity and records the actor.
4. If a sale or refund outcome is ambiguous, reconcile the authoritative ledger first. Replaying a single step through its existing identity preserves participant idempotency.

The local stack has one database server and persistent volumes. A named volume supports process restarts but does not replace a backup. Before using valuable data, schedule per-database backups, retain configuration securely and test a restore into separate databases and a separate Compose project.
